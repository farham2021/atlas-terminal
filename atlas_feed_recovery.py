"""Read-only recovery health: transport age cannot replace closed-candle currency."""
import datetime as dt,hashlib,json,math
from atlas_derivatives_fallback import needs_refresh
# Operational refresh lead time only: health WARN remains at 60m; trading rules unchanged.
JEV_PROACTIVE_REFRESH_SECONDS=1500
SCHEMAS={'atlas-jev-feed':'ATLAS_JEV_V3','atlas-news-feed':'ATLAS_NEWS_INTELLIGENCE_V1','atlas-market-shadow':'ATLAS_SHADOW_V2','atlas-market-radar':'ATLAS_FAST_RADAR_V1'}

def assess(envelope,branch,maximum,now):
    result={'current':False,'reason':'INVALID_FEED','age_seconds':None,'execution_authorized':False}
    try:
        if branch not in SCHEMAS or type(maximum) not in (int,float) or not math.isfinite(maximum) or maximum<=0 or not isinstance(now,dt.datetime) or now.tzinfo is None:raise ValueError('RECOVERY_INPUT')
        if not isinstance(envelope,dict) or envelope.get('schema')!=SCHEMAS[branch] or not isinstance(envelope.get('payload'),str) or len(envelope['payload'])>15000000:raise ValueError('RECOVERY_ENVELOPE')
        raw=envelope['payload']
        if hashlib.sha256(raw.encode()).hexdigest()!=envelope.get('sha256'):raise ValueError('RECOVERY_HASH')
        def invalid(_):raise ValueError('RECOVERY_NONFINITE_JSON')
        p=json.loads(raw,parse_constant=invalid)
        if not isinstance(p,dict) or p.get('schema')!=SCHEMAS[branch]:raise ValueError('RECOVERY_SCHEMA')
        t=dt.datetime.fromisoformat((p.get('ts_utc') or p.get('generated_at')).replace('Z','+00:00'))
        if t.tzinfo is None:raise ValueError('RECOVERY_CLOCK')
        age=(now-t).total_seconds();result['age_seconds']=age
        if age<0:return {**result,'reason':'FUTURE_FEED'}
        if age>maximum:return {**result,'reason':'STALE_FEED'}
        if branch=='atlas-jev-feed':
            if needs_refresh(json.dumps(envelope),now):return {**result,'reason':'CURRENT_CLOSED_CANDLE_MISSING'}
            # Match the Watchdog's 4H status/source/close contract too.
            for symbol in ('BTC','ETH','SOL'):
                a=next(a for a in p['assets'] if a.get('symbol')==symbol)
                f=(a.get('timeframes') or {}).get('4h') or {}
                if f.get('status')!='OK' or f.get('source')!=a.get('source') or f.get('closed_at')!=a.get('candle_closed_at'):
                    return {**result,'reason':'CURRENT_CLOSED_CANDLE_MISSING'}
        return {**result,'current':True,'reason':'FRESH'}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return result

def assess_jev_preventive(envelope,now):
    """Refresh well before the unchanged health SLA; never authorize execution."""
    return assess(envelope,'atlas-jev-feed',JEV_PROACTIVE_REFRESH_SECONDS,now)
