"""Pure reliability policy; no network, orders, or deployment side effects."""
import os
import math
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlencode, urlunsplit

MIN_DAILY_CANDLES = 220

def desk_url(symbol=None):
    base = (os.getenv("ATLAS_PUBLIC_URL") or "https://atlas-quant-terminal.pages.dev").strip().rstrip("/")
    u = urlsplit(base)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Invalid public URL")
    if u.path not in ("", "/desk"):
        raise ValueError("Public URL must be an origin or /desk/")
    base = urlunsplit((u.scheme, u.netloc, "", "", ""))
    return base + "/desk/" + ("?" + urlencode({"symbol": str(symbol).upper()}) + "#chart" if symbol else "")

def gate(*, price, observed_at, valid_daily_candles, max_age_seconds, now=None, upstream_valid=False):
    reasons = []
    now = now or datetime.now(timezone.utc)
    try:
        t = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        age = (now - t).total_seconds()
        if not math.isfinite(max_age_seconds) or max_age_seconds <= 0 or not 0 <= age <= max_age_seconds:
            reasons.append("STALE_OR_FUTURE")
    except (AttributeError, TypeError, ValueError, OverflowError):
        reasons.append("INVALID_TIMESTAMP")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
        reasons.append("INVALID_PRICE")
    if type(valid_daily_candles) is not int or valid_daily_candles < MIN_DAILY_CANDLES:
        reasons.append("INSUFFICIENT_HISTORY")
    if upstream_valid is not True:
        reasons.append("UNVERIFIED_UPSTREAM")
    return {"state": "WAIT" if reasons else "ELIGIBLE", "reasons": reasons}

def budget_state(used, limit):
    if type(used) not in (int, float) or type(limit) not in (int, float) or not math.isfinite(used) or not math.isfinite(limit) or used < 0 or limit <= 0:
        return "UNKNOWN"
    ratio = used / limit
    return "STOP" if ratio >= 1 else "PROTECTION" if ratio >= .85 else "CONSERVATION" if ratio >= .70 else "NORMAL"
