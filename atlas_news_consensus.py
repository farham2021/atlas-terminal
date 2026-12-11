"""Deterministic news evidence gate. No orders, paid calls or LLM."""
from datetime import datetime, timezone
from urllib.parse import urlsplit
import math
from atlas_news_sources import SOURCES

def consensus(events, symbol, market, *, now=None, max_age=3600):
    now = now or datetime.now(timezone.utc)
    accepted = {}
    for event in events:
        try:
            if symbol not in event["symbols"] or event["direction"] not in ("BULLISH","BEARISH","NEUTRAL"):
                continue
            age = (now-datetime.fromisoformat(event["published_at"].replace("Z","+00:00"))).total_seconds()
            url = urlsplit(event["url"])
            if not 0 <= age <= max_age or url.scheme != "https" or not url.hostname or url.username or url.password:
                continue
            # Independence must be assigned by a trusted source registry, not the article.
            source=event.get("source"); registered=SOURCES.get(source)
            if event.get("verified") is not True or not registered or source not in ("okx","coinbase","sec") or event.get("origin_group")!=registered[4]:
                continue
            if event.get("event") not in ("LISTING","DELISTING","TRADING_SUSPENSION"):continue
            if not (url.hostname==registered[4] or url.hostname.endswith("."+registered[4])):continue
            key = (event["origin_group"],event["direction"])
            accepted[key] = event
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    bullish = {g for g,d in accepted if d=="BULLISH"}
    bearish = {g for g,d in accepted if d=="BEARISH"}
    direction = "BULLISH" if len(bullish)>=2 and not bearish else "BEARISH" if len(bearish)>=2 and not bullish else "NEUTRAL"
    confirmed = direction!="NEUTRAL" and market.get("verified") is True and market.get("fresh") is True and market.get("direction")==direction
    return {"symbol":symbol,"direction":direction if confirmed else "NEUTRAL","status":"RESEARCH_WARNING" if confirmed else "WATCH" if accepted else "WAIT","independent_bullish":len(bullish),"independent_bearish":len(bearish),"calibrated_probability":None,"execution_authorized":False}
