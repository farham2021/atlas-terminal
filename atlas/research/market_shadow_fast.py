"""Five-minute-target, independent research radar. Public endpoints only."""
import argparse
import concurrent.futures
import hashlib
import json
import math
from pathlib import Path
from atlas_core import utc_now,iso
from atlas.research.market_shadow_v2 import metrics, deep_select
from atlas.research.market_shadow_ext import catalog_all, bars15, micro

SCHEMA="ATLAS_FAST_RADAR_V1"
def read_broad(raw,now):
    p=json.loads(raw)
    if p.get("schema")!="ATLAS_SHADOW_V2" or hashlib.sha256(p["payload"].encode()).hexdigest()!=p.get("sha256"):raise ValueError("broad integrity")
    d=json.loads(p["payload"])
    from datetime import datetime
    age=(now-datetime.fromisoformat(d["generated_at"].replace("Z","+00:00"))).total_seconds()
    if d.get("mode")!="SHADOW" or d.get("status") not in ("OK","PARTIAL") or not -300<=age<=3600:raise ValueError("broad stale")
    return d
def candidate(bars,microstructure,m):
    book=microstructure.get("book",{});flow=microstructure.get("trade_flow",{})
    out={"status":"INSUFFICIENT_EVIDENCE","direction":None,"trigger":None}
    if book.get("status")!="OK" or flow.get("status")!="OK" or m["rvol_quote"] is None:return out
    last=bars[-1];previous=bars[-21:-1];upper=max(r[2] for r in previous);lower=min(r[3] for r in previous)
    x=flow["delta_fraction"];y=book["imbalance"]
    if m["rvol_quote"]>=1.2 and last[4]>upper and x>=.15 and y>=.1:return {"status":"SHADOW_FAST_CANDIDATE","direction":"LONG","trigger":"15M_BREAKOUT_FLOW_DEPTH","trigger_level":upper}
    if m["rvol_quote"]>=1.2 and last[4]<lower and x<=-.15 and y<=-.1:return {"status":"SHADOW_FAST_CANDIDATE","direction":"SHORT","trigger":"15M_BREAKDOWN_FLOW_DEPTH","trigger_level":lower}
    return {"status":"WATCH","direction":None,"trigger":None}
def build(broad,now):
    catalogs,errors=catalog_all()
    targets=deep_select(broad["rows"])[:10]
    def one(r):
        out={k:r[k] for k in ("id","symbol","venue","contract")}
        try:
            if r["contract"] not in catalogs.get(r["venue"],{}):raise ValueError("catalog mismatch")
            bars=bars15(r["contract"].removesuffix("USDT"),r["venue"],now)
            m=metrics(bars,900000,now);x=micro(r,catalogs[r["venue"]])
            return dict(out,status="OBSERVED",technical=m,microstructure=x,candidate=candidate(bars,x,m))
        except Exception as e:return dict(out,status="UNAVAILABLE",reason=type(e).__name__)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(one,targets))
    return {"schema":SCHEMA,"mode":"SHADOW","generated_at":iso(now),"completed_at":iso(utc_now()),"broad_generated_at":broad["generated_at"],"status":"PARTIAL" if any(r["status"]=="OBSERVED" for r in rows) else "UNAVAILABLE","rows":rows,"catalog_errors":errors,"coverage":{"targeted":len(targets),"observed":sum(r["status"]=="OBSERVED" for r in rows),"trade_samples":sum(r.get("microstructure",{}).get("trade_flow",{}).get("status")=="OK" for r in rows),"book_snapshots":sum(r.get("microstructure",{}).get("book",{}).get("status")=="OK" for r in rows),"candidates":sum(r.get("candidate",{}).get("status")=="SHADOW_FAST_CANDIDATE" for r in rows)}}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--broad",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    now=utc_now();state=build(read_broad(a.broad.read_bytes(),now),now)
    payload=json.dumps(state,sort_keys=True,separators=(",",":"),allow_nan=False)
    a.output.write_text(json.dumps({"schema":SCHEMA,"sha256":hashlib.sha256(payload.encode()).hexdigest(),"payload":payload},separators=(",",":")))
    print("FAST_RADAR_COVERAGE:",json.dumps(state["coverage"]))
    if state["status"]=="UNAVAILABLE":raise SystemExit(2)
