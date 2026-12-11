"""V6 shadow-only risk normalization. No network, orders, or delivery side effects."""
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from atlas_reliability_policy import budget_state
from atlas.market_sessions import context as session_context

SCHEMA = "ATLAS_V6_SHADOW_REGISTRY_V1"
SEVERITY = {"routine": 1, "watch": 2, "high": 3, "critical": 4}
CHANNELS = ("telegram", "ntfy", "dashboard")

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)

def stamp(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t if t.tzinfo is not None else None
    except (ValueError, AttributeError, TypeError):
        return None

def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value)

def identity(event):
    return hashlib.sha256(canonical([event[k] for k in ("symbol","source","timeframe","observed_at","trigger","direction")]).encode()).hexdigest()

def read_previous_registry(path):
    if not path:
        return None
    env = json.loads(Path(path).read_bytes())
    raw = env.get("payload")
    if env.get("schema") != "ATLAS_JEV_V3" or not isinstance(raw,str) or len(raw.encode())>1_000_000 or hashlib.sha256(raw.encode()).hexdigest()!=env.get("sha256"):
        raise ValueError("previous registry envelope integrity")
    payload=json.loads(raw)
    if payload.get("schema")!="ATLAS_JEV_V3":
        raise ValueError("previous registry schema")
    return payload.get("v6_early_warning")

def evaluate(payload, previous=None, *, now=None):
    now=now or datetime.now(timezone.utc)
    if payload.get("schema")!="ATLAS_JEV_V3":
        raise ValueError("JEV schema")
    ts=stamp(payload.get("ts_utc"))
    if ts is None or not -300 <= (now-ts).total_seconds() <= 18000 or payload.get("status")=="STALE":
        return {"schema":SCHEMA,"status":"STALE","active":[],"new_events":[],"records":(previous or {}).get("records",[])}
    old={}
    if previous is not None:
        if previous.get("schema")!=SCHEMA or not isinstance(previous.get("records"),list):
            raise ValueError("registry schema")
        for event in previous["records"]:
            t=stamp(event.get("observed_at"))
            if t is None or t>now or event.get("id")!=identity(event) or event.get("id") in old or event.get("urgency") not in SEVERITY:
                raise ValueError("registry identity or timestamp")
            if (now-t).total_seconds()<=172800:
                old[event["id"]]=event
    active={}
    new=[]
    def add(symbol,source,tf,observed,direction,trigger,urgency,action,evidence,existing=None):
        if not all(isinstance(x,str) and x.strip() for x in (symbol,source,tf,trigger,action)) or direction not in ("UPSIDE_RISK","DOWNSIDE_RISK") or urgency not in SEVERITY:
            return
        t=stamp(observed)
        if t is None or t>now:
            return
        if tf in ("1h","4h"):
            period=3600 if tf=="1h" else 14400
            if t.timestamp()!=int(now.timestamp())//period*period or (now-t).total_seconds()>period:
                return
        elif tf!="funding" or (now-t).total_seconds()>7200:
            return
        event={"symbol":symbol,"source":source,"timeframe":tf,"observed_at":t.astimezone(timezone.utc).isoformat(),"direction":direction,"trigger":trigger,"urgency":urgency,"action":action,"evidence":evidence,"mode":"SHADOW_ONLY","channels":{c:"NOT_ENABLED_SHADOW" for c in CHANNELS},"existing_telegram_delivery":existing}
        event["market_session"]=session_context(t)
        key=identity(event)
        prior=old.get(key)
        if prior and SEVERITY[prior["urgency"]]>=SEVERITY[urgency]:
            active[key]={**prior,"market_session":event["market_session"]}
            return
        event.update(id=key,revision=prior["revision"]+1 if prior else 1,first_seen=prior["first_seen"] if prior else now.isoformat(),last_update=now.isoformat())
        old[key]=event
        active[key]=event
        new.append(key)
    for row in (payload.get("liquidity") or {}).get("items",[]):
        if row.get("alert") is not True or row.get("direction") not in ("LONG","SHORT"):
            continue
        d=row.get("details") or {}
        evidence={k:d[k] for k in ("trigger_level","invalidation") if valid_number(d.get(k))}
        if valid_number((d.get("vwap") or {}).get("value")):
            evidence["vwap"] = d["vwap"]["value"]
        if valid_number(row.get("quant_score")):
            evidence["source_quant_score"]=row["quant_score"]
        if not evidence:
            continue
        add(row.get("symbol"),row.get("venue"),row.get("timeframe"),row.get("candle_close"),"UPSIDE_RISK" if row["direction"]=="LONG" else "DOWNSIDE_RISK",d.get("event"),d.get("urgency"),d.get("action"),evidence,(row.get("delivery") or {}).get("status"))
    for row in payload.get("assets",[]):
        crowd=row.get("crowding")
        if crowd not in ("CROWDED_LONG","CROWDED_SHORT") or row.get("derivatives_status")!="OK" or not valid_number(row.get("fr_pct")):
            continue
        add(row.get("symbol"),row.get("derivatives_source"),"funding",row.get("funding_observed_at"),"DOWNSIDE_RISK" if crowd=="CROWDED_LONG" else "UPSIDE_RISK",crowd,"watch","review_crowding_risk_not_trade",{"funding_pct":row["fr_pct"]})
    if len(old)>500:
        raise ValueError("shadow registry capacity; no silent eviction")
    return {"schema":SCHEMA,"status":"SHADOW_ONLY","active":list(active.values()),"new_events":new,"records":list(old.values()),"retention_hours":48,"oos_approved":False}

def resource_policy(verified_usage=None):
    # Actual billing counters must be supplied by an independently verified meter.
    # Missing meters never authorize additional API or delivery operations.
    state="UNKNOWN"
    if isinstance(verified_usage,dict) and verified_usage.get("verified") is True:
        state=budget_state(verified_usage.get("used"),verified_usage.get("limit"))
    return {"state":state,"optional_external_allowed":state=="NORMAL","paid_services_allowed":False,"shadow_local_allowed":True}
