"""Bounded snapshot failover and auditable recovery; never returns stale evidence."""
import copy
import time
from atlas.v61.analytics import unpack, stamp

# Display SLAs: these never override the canonical entry/risk gate.
COMPONENT_SLA={'price_reference':60,'funding':900,'open_interest':900,'news':7200,'iran_fx':7200,'iran_equity_quote':7200,'nav':86400}

def components(market, now, news=None):
    groups={key:[] for key in COMPONENT_SLA}
    def add(kind,ident,at,source,value):
        t=stamp(at);age=(now-t).total_seconds() if t else None
        valid=isinstance(value,(int,float)) and not isinstance(value,bool)
        import math
        valid=(isinstance(value,str) and bool(value.strip())) if kind=='news' else valid and math.isfinite(value) and (value>0 if kind not in ('funding',) else True)
        status='INVALID' if not valid or age is None or age<0 else 'FRESH' if age<=COMPONENT_SLA[kind] else 'STALE'
        groups[kind].append({'id':ident,'at':at,'age_seconds':age,'source':source,'status':status})
    for row in (market.get('top50') or {}).get('items',[]):
        add('price_reference',row.get('symbol'),row.get('price_at'),(market.get('top50') or {}).get('source','JEV_TOP50_REFERENCE'),row.get('price_usd'))
    for row in market.get('assets',[]):
        add('funding',row.get('symbol'),row.get('funding_observed_at'),row.get('derivatives_source'),row.get('fr_pct'))
        add('open_interest',row.get('symbol'),row.get('oi_at'),row.get('derivatives_source'),row.get('oi_usd'))
    for row in (market.get('iran') or {}).get('fx',[]):
        # Derived rates have their own input validation in fx_coverage.
        if not row.get('derived'):add('iran_fx',row.get('symbol'),row.get('captured_at'),row.get('source'),row.get('price_toman'))
    for row in (market.get('iran') or {}).get('funds',[]):
        add('nav',row.get('symbol'),row.get('nav_at'),row.get('source'),row.get('nav'))
    for row in (market.get('iran') or {}).get('items',[]):
        at=row.get('quote_at');verified=stamp(at) is not None and row.get('quote_status') in (None,'VERIFIED','OBSERVED','OK','FRESH','LAST_SESSION')
        add('iran_equity_quote',row.get('symbol'),at if verified else None,row.get('source'),row.get('price'))
        item=groups['iran_equity_quote'][-1];item['received_at']=row.get('retrieved_at') or row.get('captured_at')
        if not verified:item['status']='TIME_UNVERIFIED'
    for row in news or []:
        add('news',row.get('id'),row.get('published_at'),row.get('source'),row.get('title_original'))
    result={}
    for kind,rows in groups.items():
        fresh=sum(r['status']=='FRESH' for r in rows)
        result[kind]={'sla_seconds':COMPONENT_SLA[kind],'rows':rows,'fresh':fresh,'observed':len(rows),'status':'UNAVAILABLE' if not rows else 'FRESH' if fresh==len(rows) else 'TIME_UNVERIFIED' if all(r['status']=='TIME_UNVERIFIED' for r in rows) else 'PARTIAL_OR_STALE'}
    result['live_price_stream']={'status':'NOT_MEASURED_BY_SNAPSHOT_COLLECTOR','note':'In-page live quote/chart transport is independent; snapshot prices are never relabeled live.'}
    return result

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
                if prior_at and stamp(at)==prior_at and state.get('last_payload_sha256') not in (None,envelope['sha256']):
                    raise ValueError('CONFLICT')
                circuit.update(failures=0,open_until=0)
                attempts.append({'provider':provider,'status':'VERIFIED','duration_ms':round((timer()-started)*1000,1),'retry':retry})
                previous_failure=state.get('unavailable_since')
                state.update(last_success_at=now.isoformat(),last_payload_at=at,last_payload_sha256=envelope['sha256'],last_source=url,
                             successful_cycles=state['successful_cycles']+1,attempts=attempts,
                             recovery_seconds=max(0,now.timestamp()-previous_failure) if previous_failure else None,
                             unavailable_since=None)
                total=state['successful_cycles']+state['failed_cycles']
                state['success_rate']=state['successful_cycles']/total
                return value,state
            except Exception as error:
                # Never store response bodies, credential-bearing errors or URLs
                # supplied by a provider. Diagnostic codes remain bounded.
                code=str(error) if isinstance(error,ValueError) and str(error) in ('HASH','SCHEMA','STALE','ENVELOPE','ROLLBACK','CONFLICT') else type(error).__name__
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
