"""Prospective warning evidence. Evaluate only bars strictly after recorded issuance."""
import datetime as dt
import hashlib
import json
import math
import collections
from atlas_core import get, perp_bars, iso, utc_now
HORIZONS=(1,4,24,72)
SCHEMA="ATLAS_SHADOW_LEDGER_V1"
HOUR=3600000
def encode_ledger(state):
    payload=json.dumps(state,sort_keys=True,separators=(",",":"),allow_nan=False)
    return {"schema":SCHEMA,"sha256":hashlib.sha256(payload.encode()).hexdigest(),"payload":payload}
def decode_ledger(raw):
    p=json.loads(raw)
    if p.get("schema")!=SCHEMA or hashlib.sha256(p["payload"].encode()).hexdigest()!=p.get("sha256"):raise ValueError("previous ledger integrity")
    d=json.loads(p["payload"])
    if d.get("schema")!=SCHEMA or not isinstance(d.get("events"),list) or len(d["events"])>15000:raise ValueError("previous ledger schema")
    ids=[e["id"] for e in d["events"]]
    if len(set(ids))!=len(ids):raise ValueError("duplicate event")
    return d
def stamp(x):
    return int(dt.datetime.fromisoformat(x.replace("Z","+00:00")).timestamp()*1000)
def new_ledger():
    return {"schema":SCHEMA,"started_at":iso(utc_now()),"events":[]}
def add_events(ledger,state,issued):
    seen={x["id"] for x in ledger["events"]};n=0
    for r in state.get("rows",[]):
        q=r.get("quant_v2",{})
        if q.get("status")!="SHADOW_EARLY_WARNING" or q.get("direction") not in ("LONG","SHORT"):continue
        obs=next((x for x in r.get("deep",[]) if x.get("timeframe")=="1h"),{})
        try:
            close=stamp(obs["candle_close"]);issued_ms=stamp(issued)
            if not 0<=issued_ms-close<=HOUR or not r.get("contract","").endswith("USDT"):continue
            ident=q["source_event_id"]
        except (ValueError,TypeError,KeyError):continue
        if ident in seen:continue
        seen.add(ident)
        ledger["events"].append({"id":ident,"symbol":r["symbol"],"asset_id":r["id"],"contract":r["contract"],"venue":r["venue"],"side":q["direction"],"score":q["score"],"model_version":"ATLAS_SHADOW_V2","candle_close":obs["candle_close"],"issued_at":issued,"first_open_ms":(issued_ms//HOUR+1)*HOUR,"results":{}})
        n+=1
    if len(ledger["events"])>15000:raise ValueError("ledger capacity reached: archive before continuing")
    return n
def evaluate_event(e,bars,now_ms):
    opened=e["first_open_ms"]
    rows={r[0]:r for r in bars}
    for hours in HORIZONS:
        key=str(hours)
        if key in e["results"] or now_ms<opened+hours*HOUR:continue
        required=range(opened,opened+hours*HOUR,HOUR)
        if not all(t in rows for t in required):
            if now_ms-opened>7*24*HOUR:e["results"][key]={"status":"UNOBSERVABLE","reason":"missing same-venue bars"}
            continue
        first=rows[opened][1];last=rows[opened+(hours-1)*HOUR][4]
        if not all(math.isfinite(x) and x>0 for x in (first,last)):continue
        gross=(last/first-1)*(1 if e["side"]=="LONG" else -1)
        net=gross-.0014
        e["results"][key]={"status":"OBSERVED","reference_open":first,"reference_close":last,"gross_return_pct":gross*100,"net_cost_scenario_pct":net*100,"cost_bps_roundtrip":14,"direction_correct":gross>0,"evaluated_at":iso(dt.datetime.fromtimestamp(now_ms/1000,dt.timezone.utc))}
def advance(ledger,now=None,reader=perp_bars):
    now=now or utc_now();ms=int(now.timestamp()*1000);groups=collections.defaultdict(list)
    for e in ledger["events"]:
        if any(str(h) not in e["results"] and ms>=e["first_open_ms"]+h*HOUR for h in HORIZONS):groups[(e["contract"],e["venue"])].append(e)
    for (contract,venue),events in groups.items():
        try:bars=reader(contract.removesuffix("USDT"),"1H",now,get,venue,min_bars=72)
        except Exception:bars=[]
        for e in events:evaluate_event(e,bars,ms)
    return ledger
def summary(ledger):
    out={}
    for h in HORIZONS:
        results=[e["results"].get(str(h),{}) for e in ledger["events"]]
        good=[r for r in results if r.get("status")=="OBSERVED"]
        out[str(h)]={"observed":len(good),"pending":sum(not r for r in results),"unobservable":sum(r.get("status")=="UNOBSERVABLE" for r in results),"directional_hit_rate":sum(r["direction_correct"] for r in good)/len(good) if good else None,"mean_net_cost_scenario_pct":sum(r["net_cost_scenario_pct"] for r in good)/len(good) if good else None}
    return {"started_at":ledger["started_at"],"events":len(ledger["events"]),"horizons_hours":out,"method":"prospective directional outcomes from next full hourly bar, fixed 14 bps cost scenario; not fills or validated strategy"}
