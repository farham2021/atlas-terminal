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
    quotes = iran.get("fx")
    observed, derived = set(), set()
    if isinstance(quotes, list) and not expired:
        for quote in quotes:
            if not isinstance(quote, dict):
                continue
            symbol, price = quote.get("symbol"), quote.get("price_toman")
            if not isinstance(symbol, str) or not isinstance(price, (int, float)) or isinstance(price, bool) or not math.isfinite(price) or price <= 0:
                continue
            source = quote.get("source")
            captured = quote.get("captured_at")
            if not isinstance(source, str) or not source.strip() or not isinstance(captured, str):
                continue
            try:
                stamp = datetime.fromisoformat(captured.replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    continue
            except ValueError:
                continue
            if quote.get("derived") is True or symbol.endswith(("_FAIR", "_PROXY")):
                derived.add(symbol)
            elif symbol in FX and quote.get("derived") is not True:
                observed.add(symbol)
    coverage = len(observed) if isinstance(quotes, list) and not expired else None
    out["v6_governance"] = {"policy_applied": True, "stale": bool(expired), "blocked_symbols": blocked, "reported_fx_coverage": coverage, "observed_fx_symbols": sorted(observed), "derived_fx_symbols": sorted(derived), "missing_observed_fx_symbols": sorted(FX - observed), "evaluated_at_utc": datetime.now(timezone.utc).isoformat()}
    if expired:
        out["status"] = "STALE"
        out["observations"] = {"status":"STALE","alerts":[],"candidates":[],"watch":[]}
    return out
