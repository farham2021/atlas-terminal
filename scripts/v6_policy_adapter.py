"""Additive governance for already verified ATLAS_JEV_V3 payloads."""
from copy import deepcopy
from datetime import datetime, timezone
import math
from atlas_reliability_policy import MIN_DAILY_CANDLES

FX = frozenset(("USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"))

def apply_policy(payload, *, expired=False):
    if payload.get("schema") != "ATLAS_JEV_V3" or not isinstance(payload.get("assets"), list):
        raise ValueError("Unexpected JEV contract")
    out = deepcopy(payload)
    blocked = []
    for row in out["assets"]:
        daily = (row.get("timeframes") or {}).get("1d") or {}
        bars = daily.get("bars")
        reasons = []
        if expired:
            reasons.append("STALE")
        if type(bars) is not int or bars < MIN_DAILY_CANDLES or daily.get("status") != "OK":
            reasons.append("INSUFFICIENT_VERIFIED_HISTORY")
        if row.get("side") not in ("LONG", "SHORT"):
            reasons.append("UPSTREAM_WAIT")
        if reasons:
            blocked.append(row.get("symbol"))
            row["side"] = "WAIT"
            for key in ("entry","sl","tp1","tp2","rr"):
                row[key] = None
        row["v6_gate"] = "WAIT" if reasons else "RESEARCH_ONLY"
        row["v6_reasons"] = reasons
    iran = out.get("iran") or {}
    missing = iran.get("fx_missing_market_quotes")
    coverage = len(FX.difference(missing)) if isinstance(missing,list) and all(isinstance(x,str) and x in FX for x in missing) and not expired else None
    out["v6_governance"] = {"policy_applied": True, "stale": bool(expired), "blocked_symbols": blocked, "reported_fx_coverage": coverage, "evaluated_at_utc": datetime.now(timezone.utc).isoformat()}
    if expired:
        out["status"] = "STALE"
        out["observations"] = {"status":"STALE","alerts":[],"candidates":[],"watch":[]}
    return out
