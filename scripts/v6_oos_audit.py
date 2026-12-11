"""Audit recorded locked-holdout evidence; never claim a new backtest."""
import argparse
import hashlib
import json
import math
from pathlib import Path

def summarize(path):
    raw=Path(path).read_bytes()
    p=json.loads(raw)
    if p.get("model_version")!="liquidity-quant-v1":
        raise ValueError("unexpected model")
    rows=[]
    for result in p["results"]:
        folds=result["folds"]
        locked=[x for x in folds if x["role"]=="locked_holdout"]
        if len(locked)!=1 or folds[-1]!=locked[0]:
            raise ValueError("missing final holdout")
        fold=locked[0]
        rule=fold["deployed_rule"]
        if rule["threshold"]!=60 or any(t["until_exclusive"]>rule["from"] for t in fold["training"]):
            raise ValueError("holdout selection leakage or changed deployed threshold")
        n,k,a=(rule[x] for x in ("warnings","one_atr_first","same_bar_ambiguous"))
        if not all(type(v) is int and v>=0 for v in (n,k,a)) or k+a>n:
            raise ValueError("bad warning counts")
        if not all(type(rule[x]) in (int,float) and math.isfinite(rule[x]) for x in ("net_pct","fees_spread_slippage_pct","funding_paid_pct")):
            raise ValueError("bad cost evidence")
        if k and (not isinstance(rule["mean_lead_hours"],(int,float)) or not math.isfinite(rule["mean_lead_hours"]) or rule["mean_lead_hours"]<=0):
            raise ValueError("bad lead")
        rows.append({**{x:result[x] for x in ("symbol","venue","timeframe")},**{x:rule[x] for x in ("from","until_exclusive","warnings","one_atr_first","same_bar_ambiguous","mean_lead_hours","trades","wins","net_pct","fees_spread_slippage_pct","funding_paid_pct","closed_trade_drawdown_pct")}})
    if not rows:
        raise ValueError("no holdout")
    n=sum(x["warnings"] for x in rows)
    k=sum(x["one_atr_first"] for x in rows)
    a=sum(x["same_bar_ambiguous"] for x in rows)
    lead=sum(x["one_atr_first"]*(x["mean_lead_hours"] or 0) for x in rows)
    reasons=[]
    if any(x["net_pct"]<=0 for x in rows):
        reasons.append("NONPOSITIVE_NET_HOLDOUT")
    if "GATE_USDT" not in {x["venue"] for x in rows}:
        reasons.append("NO_CURRENT_GATE_VENUE_HOLDOUT")
    reasons.append("NO_PROSPECTIVE_V6_DELIVERY_OUTCOME_EVIDENCE")
    return {"status":"NOT_APPROVED","evidence_kind":"AGGREGATION_OF_EXISTING_RECORDED_BACKTEST_NOT_RERUN","input_sha256":hashlib.sha256(raw).hexdigest(),"model_version":p["model_version"],"reasons":reasons,"warnings":n,"one_atr_first":k,"ambiguous":a,"not_confirmed":n-k,"confirmed_pct":100*k/n if n else None,"mean_lead_hours_confirmed_only":lead/k if k else None,"rows":rows}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",default="research/liquidity-oos-2026-10.json")
    parser.add_argument("--output")
    parser.add_argument("--require-pass",action="store_true")
    a=parser.parse_args()
    summary=summarize(a.input)
    data=json.dumps(summary,indent=2,allow_nan=False)
    if a.output:
        Path(a.output).write_text(data)
    print(data)
    if a.require_pass and summary["status"]!="APPROVED":
        raise SystemExit(1)
