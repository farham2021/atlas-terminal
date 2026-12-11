"""Strict read-only alternative to paid aggregate derivatives. No aggregation or extrapolation."""
import datetime as dt, hashlib, json, math
UTC=dt.timezone.utc
def parse(t):
    try:
        x=dt.datetime.fromisoformat(t.replace("Z","+00:00"))
        return x.astimezone(UTC) if x.tzinfo else None
    except (TypeError,ValueError,AttributeError):return None
def fresh(t,now,limit):
    p=parse(t)
    return p is not None and -60<=(now-p).total_seconds()<=limit
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def derive(raw,now):
    e=json.loads(raw);payload=e["payload"]
    if e.get("schema")!="ATLAS_JEV_V3" or hashlib.sha256(payload.encode()).hexdigest()!=e.get("sha256"):raise ValueError("JEV_HASH")
    p=json.loads(payload)
    if p.get("schema")!="ATLAS_JEV_V3" or p.get("status") not in ("OK","PARTIAL") or not fresh(p.get("ts_utc"),now,4500):raise ValueError("JEV_STALE")
    d=p.get("derivatives") or {};out={}
    for symbol,x in d.get("symbols",{}).items():
        if not isinstance(x,dict) or x.get("source")!="OKX_SWAP" or x.get("instrument")!=symbol+"-USDT-SWAP":continue
        o=x.get("open_interest_usd");f=x.get("funding_rate_pct")
        # Original observation timestamps, not collection time. Never call exchange OI global OI.
        oi=finite(o) and o>0 and fresh(x.get("oi_at"),now,4500)
        fund=finite(f) and abs(f)<=10 and fresh(x.get("funding_observed_at"),now,4500)
        if not (oi or fund):continue
        interval=x.get("funding_interval_hours")
        out[symbol]={"source":"OKX_SWAP","instrument":x["instrument"],"status":"OK" if oi and fund else "PARTIAL","open_interest_usd":o if oi else None,"oi_at":x.get("oi_at") if oi else None,"funding_rate_pct":f if fund else None,"funding_observed_at":x.get("funding_observed_at") if fund else None,"funding_interval_hours":interval if fund and finite(interval) and 0<interval<=24 else None}
    return {"scope":"EXCHANGE_ONLY","source":"OKX_SWAP","status":"OK" if out and len(out)==len(d.get("symbols",{})) and all(x["status"]=="OK" for x in out.values()) else "PARTIAL" if out else "UNAVAILABLE","snapshot_at":p["ts_utc"],"input_sha256":e["sha256"],"symbols":out,"global_oi":None,"global_funding":None}
def needs_refresh(raw,now):
    e=json.loads(raw);s=e["payload"]
    if e.get("schema")!="ATLAS_JEV_V3" or hashlib.sha256(s.encode()).hexdigest()!=e.get("sha256"):return True
    p=json.loads(s)
    if p.get("schema")!="ATLAS_JEV_V3" or p.get("status") not in ("OK","PARTIAL") or not fresh(p.get("ts_utc"),now,4500):return True
    hour=int(now.timestamp())//3600*3600;four=int(now.timestamp())//14400*14400
    for symbol in ("BTC","ETH","SOL"):
        rows=[a for a in p.get("assets",[]) if a.get("symbol")==symbol]
        if len(rows)!=1:return True
        a=rows[0];q=(a.get("timeframes") or {}).get("1h") or {};t=parse(q.get("closed_at"));b=parse(a.get("candle_closed_at"))
        if not t or not b or t.timestamp()!=hour or b.timestamp()!=four or q.get("status")!="OK" or q.get("source")!=a.get("source") or not finite(q.get("price")) or q["price"]<=0:return True
    return False
