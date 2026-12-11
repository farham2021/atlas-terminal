"""Additive governance for already verified ATLAS_JEV_V3 payloads."""
from copy import deepcopy
from datetime import datetime, timezone
import math
from atlas_reliability_policy import MIN_DAILY_CANDLES

FX = frozenset(("USD_IRR","EUR_IRR","AED_IRR","TRY_IRR","USDT_IRR","GOLD18","COIN_EMAMI","COIN_AZADI","COIN_HALF","COIN_QUARTER"))

def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0

def _closed_at(value, period, now):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.tzinfo is not None and stamp.timestamp() == int(now.timestamp()) // period * period
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False

def apply_policy(payload, *, expired=False, now=None):
    now = now or datetime.now(timezone.utc)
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
        if not _closed_at(row.get("candle_closed_at"), 14400, now):
            reasons.append("EXPIRED_4H")
        if not _closed_at(daily.get("closed_at"), 86400, now):
            reasons.append("EXPIRED_1D")
        if not _positive(row.get("price")):
            reasons.append("INVALID_PRICE")
        side = row.get("side")
        if side not in ("LONG", "SHORT"):
            reasons.append("UPSTREAM_WAIT")
        else:
            e, sl, tp1, tp2, rr = (row.get(k) for k in ("entry", "sl", "tp1", "tp2", "rr"))
            if not all(_positive(v) for v in (e, sl, tp1, tp2, rr)) or not (sl < e < tp1 < tp2 if side == "LONG" else tp2 < tp1 < e < sl):
                reasons.append("INVALID_LEVELS")
            elif rr < 2 or abs(tp2-e)/abs(e-sl) < 2:
                reasons.append("INVALID_RR")
            if row.get("paper_only") is not True:
                reasons.append("NON_PAPER_MODE")
        if reasons:
            blocked.append(row.get("symbol"))
            row["side"] = "WAIT"
            row["mtf_aligned"] = None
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
                if stamp.tzinfo is None or not -300 <= (now-stamp).total_seconds() <= 18000:
                    continue
            except ValueError:
                continue
            if quote.get("derived") is True or symbol.endswith(("_FAIR", "_PROXY")):
                derived.add(symbol)
            elif symbol in FX and quote.get("derived") is not True:
                observed.add(symbol)
    coverage = len(observed) if isinstance(quotes, list) and not expired else None
    out["v6_governance"] = {"policy_applied": True, "stale": bool(expired), "blocked_symbols": blocked, "reported_fx_coverage": coverage, "observed_fx_symbols": sorted(observed), "derived_fx_symbols": sorted(derived), "missing_observed_fx_symbols": sorted(FX - observed), "evaluated_at_utc": now.isoformat()}
    if isinstance(out.get("observations"), dict) and isinstance(out["observations"].get("candidates"), list):
        out["observations"]["candidates"] = [x for x in out["observations"]["candidates"] if isinstance(x, dict) and x.get("symbol") not in blocked]
    if expired:
        out["status"] = "STALE"
        out["observations"] = {"status":"STALE","alerts":[],"candidates":[],"watch":[]}
    return out
