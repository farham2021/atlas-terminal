"""Bounded snapshot failover and auditable recovery; never returns stale evidence."""
import copy
import time
from atlas.v61.analytics import unpack, stamp

def acquire(branch, file, schema, ttl, now, read, previous=None, sleep=time.sleep, timer=time.monotonic):
    state=copy.deepcopy(previous or {})
    state.setdefault('providers', {})
    state.setdefault('successful_cycles', 0)
    state.setdefault('failed_cycles', 0)
    attempts=[]
    # Both transports resolve the same public branch and envelope. CDN freshness
    # is independently checked; changing transport never renews payload timestamps.
    urls=[('raw',f'https://raw.githubusercontent.com/farham2021/atlas-terminal/{branch}/{file}'),
          ('cdn',f'https://cdn.jsdelivr.net/gh/farham2021/atlas-terminal@{branch}/{file}')]
    for provider,url in urls:
        circuit=state['providers'].setdefault(provider, {'failures':0,'open_until':0})
        if circuit['open_until']>now.timestamp():
            attempts.append({'provider':provider,'status':'CIRCUIT_OPEN'})
            continue
        for retry in range(2):
            started=timer()
            try:
                envelope=read(url,{})
                value=unpack(envelope,schema,now,ttl)
                at=value.get('generated_at') or value.get('ts_utc')
                prior_at=stamp(state.get('last_payload_at'))
                if prior_at and stamp(at)<prior_at:raise ValueError('ROLLBACK')
                circuit.update(failures=0,open_until=0)
                attempts.append({'provider':provider,'status':'VERIFIED','duration_ms':round((timer()-started)*1000,1),'retry':retry})
                previous_failure=state.get('unavailable_since')
                state.update(last_success_at=now.isoformat(),last_payload_at=at,last_source=url,
                             successful_cycles=state['successful_cycles']+1,attempts=attempts,
                             recovery_seconds=max(0,now.timestamp()-previous_failure) if previous_failure else None,
                             unavailable_since=None)
                total=state['successful_cycles']+state['failed_cycles']
                state['success_rate']=state['successful_cycles']/total
                return value,state
            except Exception as error:
                # Never store response bodies, credential-bearing errors or URLs
                # supplied by a provider. Diagnostic codes remain bounded.
                code=str(error) if isinstance(error,ValueError) and str(error) in ('HASH','SCHEMA','STALE','ENVELOPE','ROLLBACK') else type(error).__name__
                attempts.append({'provider':provider,'status':'REJECTED','code':code,'duration_ms':round((timer()-started)*1000,1),'retry':retry})
                circuit['failures']+=1
                if circuit['failures']>=3:circuit['open_until']=now.timestamp()+120
                if retry==0:sleep(.25)
    state.update(attempts=attempts,failed_cycles=state['failed_cycles']+1,
                 unavailable_since=state.get('unavailable_since') or now.timestamp())
    state['success_rate']=state['successful_cycles']/(state['successful_cycles']+state['failed_cycles'])
    return None,state

def source_health(payload, telemetry, now, ttl):
    at=(payload or {}).get('generated_at') or (payload or {}).get('ts_utc')
    t=stamp(at)
    age=(now-t).total_seconds() if t else None
    valid=age is not None and 0<=age<=ttl
    return {'status':'VERIFIED' if valid else 'UNAVAILABLE',
            'at':at,'age_seconds':age,'sla_seconds':ttl,
            'last_success_at':telemetry.get('last_success_at'),
            'source':telemetry.get('last_source'),
            'success_rate':telemetry.get('success_rate'),
            'recovery_seconds':telemetry.get('recovery_seconds'),
            'reason':None if valid else 'NO_CURRENT_VERIFIED_PAYLOAD'}
