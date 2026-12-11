"""Indicative FX time context; never a trade rule or live venue-status check."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

WINDOWS = (("sydney","Australia/Sydney",7,16),("tokyo","Asia/Tokyo",9,18),("london","Europe/London",8,16),("newyork","America/New_York",8,17))

def context(value):
    if isinstance(value,str):
        value=datetime.fromisoformat(value.replace("Z","+00:00"))
    if not isinstance(value,datetime) or value.tzinfo is None:
        raise ValueError("aware event timestamp required")
    utc=value.astimezone(timezone.utc)
    ny=utc.astimezone(ZoneInfo("America/New_York"))
    w=ny.weekday()
    fx_open=w<4 or w==4 and ny.hour<17 or w==6 and ny.hour>=17
    active=[]; uncertain=[]
    if fx_open:
        for name,zone,start,end in WINDOWS:
            local=utc.astimezone(ZoneInfo(zone))
            if local.weekday()<5 and start<=local.hour<end:
                if (local.month,local.day) in ((1,1),(12,25)):
                    uncertain.append(name)
                else:
                    active.append(name)
    return {"as_of":utc.isoformat(),"fx_week_open":fx_open,"active_fx_windows":active,"overlap":len(active)>1,"uncertain_fx_windows":uncertain,"mode":"CONTEXT_ONLY","crypto_schedule":"CONTINUOUS_NOMINAL"}

def label(value):
    c=context(value)
    return "+".join(c["active_fx_windows"]) or "outside_named_fx_windows"
