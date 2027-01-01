"""Durable sampled service observations; never continuous uptime or trade approval."""
import copy,datetime as dt,hashlib,math
from atlas.v61.analytics import boundary,canonical,recent,stamp
SCHEMA='ATLAS_SERVICE_OBSERVATIONS_V1'
RETENTION_DAYS=183
CHANNEL_SLA={'market':4500,'radar':1200,'broad':7200,'news':7200}
STATES=('FRESH','STALE','UNAVAILABLE','TIME_UNVERIFIED')
SCOPE='Sampled verified-payload observations at collector completion only. Gaps are unobserved, not proven downtime. Sample freshness is not continuous uptime, live-price SLA, source authenticity, trading permission or mission acceptance.'

def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def seal(value):return {**value,'sha256':digest(value)}

def analytical_clocks(snapshot,now):
    """Sample bar evidence separately from delivery age. No setup is required."""
    published=stamp(snapshot.get('generated_at'))
    result={'market':False,'radar':False}
    if not published or not recent(snapshot.get('generated_at'),now,1800):return result
    def source(name,tf):
        h=(snapshot.get('health') or {}).get(name) or {}
        at=stamp(h.get('at'))
        if (h.get('status')=='VERIFIED' and recent(h.get('at'),now,CHANNEL_SLA[name])
                and boundary(now,tf)<=at<=published):return at
    def price(x):return type(x) in (int,float) and x>0 and math.isfinite(x)
    market=source('market','1H')
    rows=snapshot.get('diagnostics')
    if market and isinstance(rows,list):
        anchors=('BTC','ETH','SOL')
        required=('unique_asset','reference_clock','daily_220','current_1h','current_4h')
        selected=[r for r in rows if isinstance(r,dict) and r.get('symbol') in anchors]
        result['market']=(len(selected)==len(anchors) and {r['symbol'] for r in selected}==set(anchors)
            and all(stamp(r.get('source_at'))==market and stamp(r.get('reference_at'))==boundary(now,'1H')
                    and price(r.get('reference_price')) and isinstance(r.get('checks'),dict)
                    and all(r['checks'].get(k) is True for k in required) for r in selected))
    radar=source('radar','15M')
    report=snapshot.get('fast_radar')
    if not radar or not isinstance(report,dict):return result
    rows=report.get('rows')
    observed,targeted=report.get('observed'),report.get('targeted')
    close=boundary(now,'15M')
    if not (report.get('execution_authorized') is False and report.get('mode')=='SHADOW_OBSERVATION_ONLY'
            and stamp(report.get('generated_at'))==radar and stamp(report.get('checked_at'))==published
            and stamp(report.get('expected_close'))==close and isinstance(rows,list)
            and type(observed) is int and type(targeted) is int and 0<len(rows)<=observed<=targeted<=10
            and report.get('status')==('CURRENT' if len(rows)==targeted else 'PARTIAL')):return result
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or stamp(row.get('closed_at'))!=close or not price(row.get('close')):return result
        key=tuple(row.get(k) for k in ('symbol','venue','contract'))
        if not all(isinstance(v,str) and 0<len(v.strip())<=60 for v in key) or key in seen:return result
        seen.add(key)
    result['radar']=True  # At least one identified, current observation, not full coverage.
    return result

def _verify_latest(point,day,at):
    duration=point.get('collector_duration_seconds')
    if duration is not None and (type(duration) not in (int,float) or not math.isfinite(duration) or duration<0):
        raise ValueError('SERVICE_DURATION')
    channels=point.get('channels')
    if not isinstance(channels,dict) or set(channels)!=set(CHANNEL_SLA):
        raise ValueError('SERVICE_LATEST_CHANNELS')
    for name,ttl in CHANNEL_SLA.items():
        row=channels[name]
        if not isinstance(row,dict) or row.get('sla_seconds')!=ttl:
            raise ValueError('SERVICE_LATEST_SLA')
        source=stamp(row.get('source_at'))
        age=(at-source).total_seconds() if source else None
        if ((row.get('source_at') is not None and not source)
                or canonical(row.get('age_seconds'))!=canonical(age)):
            raise ValueError('SERVICE_LATEST_AGE')
        expected='TIME_UNVERIFIED' if age is None or age<0 else 'FRESH' if age<=ttl else 'STALE'
        status=row.get('status')
        # An unavailable channel can retain a previous clock. Never promote it from age alone.
        if status not in ('UNAVAILABLE',expected) or day['channels'][name][status]<1:
            raise ValueError('SERVICE_LATEST_STATUS')

def verify(value):
    if not isinstance(value,dict) or value.get('schema')!=SCHEMA or value.get('status')!='RECORDING':raise ValueError('SERVICE_HISTORY_SCHEMA')
    body={k:v for k,v in value.items() if k!='sha256'}
    if digest(body)!=value.get('sha256'):raise ValueError('SERVICE_HISTORY_HASH')
    parent=value.get('parent_state_sha256')
    if parent is not None and (not isinstance(parent,str) or len(parent)!=64 or any(c not in '0123456789abcdef' for c in parent)):
        raise ValueError('SERVICE_PARENT_HASH')
    if value.get('execution_authorized') is not False or value.get('full_mission_approved') is not False:
        raise ValueError('SERVICE_SCOPE')
    start=stamp(value.get('started_at'));last=stamp(value.get('last_observed_at'))
    if start is None or last is None or start>last or value.get('retention_days')!=RETENTION_DAYS:raise ValueError('SERVICE_HISTORY_CLOCK')
    days=value.get('days')
    if not isinstance(days,list) or not 1<=len(days)<=RETENTION_DAYS:raise ValueError('SERVICE_HISTORY_LIMIT')
    dates=[]
    for day in days:
        try:date=dt.date.fromisoformat(day['day_utc'])
        except (KeyError,TypeError,ValueError):raise ValueError('SERVICE_DAY_CLOCK')
        if not start.date()<=date<=last.date():raise ValueError('SERVICE_DAY_CLOCK')
        dates.append(date)
        if type(day.get('cycles')) is not int or day['cycles']<=0 or day['cycles']>86400:raise ValueError('SERVICE_DAY_COUNT')
        if set(day.get('channels',{}))!=set(CHANNEL_SLA):raise ValueError('SERVICE_CHANNELS')
        if 'analytical_clocks' in day:
            counts=day['analytical_clocks']
            if not (isinstance(counts,dict) and set(counts)=={'samples','market','radar'}
                    and all(type(v) is int for v in counts.values()) and 0<counts['samples']<=day['cycles']
                    and all(0<=counts[k]<=min(counts['samples'],day['channels'][k]['FRESH']) for k in ('market','radar'))):
                raise ValueError('SERVICE_CLOCK_COUNTS')
        for stats in day['channels'].values():
            if set(stats)!=set(STATES) or any(type(v) is not int or v<0 for v in stats.values()) or sum(stats.values())!=day['cycles']:raise ValueError('SERVICE_STATE_COUNTS')
        if type(day.get('gap_events')) is not int or not 0<=day['gap_events']<=day['cycles'] or not isinstance(day.get('max_gap_seconds'),(int,float)) or isinstance(day['max_gap_seconds'],bool) or not math.isfinite(day['max_gap_seconds']) or day['max_gap_seconds']<0:raise ValueError('SERVICE_GAP_COUNT')
        if (day['gap_events']>0)!=(day['max_gap_seconds']>1800):
            raise ValueError('SERVICE_GAP_CLOCK')
    if dates!=sorted(set(dates)):raise ValueError('SERVICE_DAY_ORDER')
    if dates[-1]!=last.date() or dates[0]<last.date()-dt.timedelta(days=RETENTION_DAYS-1):raise ValueError('SERVICE_RETENTION')
    latest=value.get('latest') or {}
    if stamp(latest.get('observed_at'))!=last or digest({k:v for k,v in latest.items() if k!='observation_sha256'})!=latest.get('observation_sha256'):raise ValueError('SERVICE_LATEST_HASH')
    _verify_latest(latest,days[-1],last)
    if 'analytical_clocks' in latest:
        flags=latest['analytical_clocks']
        counts=days[-1].get('analytical_clocks')
        if not (counts and isinstance(flags,dict) and set(flags)=={'market','radar'}
                and all(type(v) is bool and 0<=counts[k]-int(v)<counts['samples']
                        and (not v or latest['channels'][k]['status']=='FRESH') for k,v in flags.items())):
            raise ValueError('SERVICE_CLOCK_LATEST')
    if value.get('summary')!=_summary(days):raise ValueError('SERVICE_SUMMARY_MISMATCH')
    return body

def observe(snapshot,now):
    if not isinstance(now,dt.datetime) or now.tzinfo is None:raise ValueError('SERVICE_OBSERVATION_CLOCK')
    now=now.astimezone(dt.timezone.utc)
    generated=stamp(snapshot.get('generated_at'))
    if generated!=now:raise ValueError('SERVICE_PUBLICATION_CLOCK')
    observations={}
    for name,ttl in CHANNEL_SLA.items():
        h=(snapshot.get('health') or {}).get(name) or {};at=stamp(h.get('at'));age=(now-at).total_seconds() if at else None
        status='UNAVAILABLE'
        if h.get('status')=='VERIFIED':status='TIME_UNVERIFIED' if age is None or age<0 else 'FRESH' if age<=ttl else 'STALE'
        observations[name]={'status':status,'source_at':at.isoformat() if at else None,'age_seconds':age,'sla_seconds':ttl}
    # Only bounded diagnostic facts, never raw private records or provider bodies.
    point={'observed_at':now.isoformat(),'channels':observations,'collector_duration_seconds':max(0,(now-stamp(snapshot['collection_started_at'])).total_seconds()) if stamp(snapshot.get('collection_started_at')) and stamp(snapshot['collection_started_at'])<=now else None}
    if snapshot.get('schema')=='ATLAS_V61_V1':
        point['analytical_clocks']=analytical_clocks(snapshot,now)
    point['observation_sha256']=digest(point)
    return point

def _summary(days):
    cycles=sum(d['cycles'] for d in days);channels={}
    for name in CHANNEL_SLA:
        stats={state:sum(d['channels'][name][state] for d in days) for state in STATES}
        channels[name]={**stats,'fresh_sample_fraction':stats['FRESH']/cycles if cycles else None,'sla_seconds':CHANNEL_SLA[name]}
    return {'retained_cycles':cycles,'retained_days_with_samples':len(days),'channels':channels,'gap_events':sum(d['gap_events'] for d in days),'max_gap_seconds':max(d['max_gap_seconds'] for d in days),'basis':'Observed collector cycles only; gaps do not count as measured uptime or downtime.'}

def summarize(value):
    verify(value)
    return _summary(value['days'])

def advance(previous,snapshot,now):
    point=observe(snapshot,now);at=stamp(point['observed_at']);previous=copy.deepcopy(previous)
    if previous is not None:
        body=verify(previous);last=stamp(body['last_observed_at'])
        if at<last:raise ValueError('SERVICE_HISTORY_ROLLBACK')
        if at==last:
            # Replaying a pre-upgrade cycle must not create a new sample.
            if 'analytical_clocks' not in body['latest'] and 'analytical_clocks' in point:
                point.pop('analytical_clocks')
                point.pop('observation_sha256')
                point['observation_sha256']=digest(point)
            if body['latest']['observation_sha256']!=point['observation_sha256']:raise ValueError('SERVICE_SAME_CLOCK_CONFLICT')
            return previous
        gap=(at-last).total_seconds();started=body['started_at'];days=body['days'];parent=previous['sha256']
    else:gap=0.;started=at.isoformat();days=[];parent=None
    cutoff=at.date()-dt.timedelta(days=RETENTION_DAYS-1);days=[d for d in days if dt.date.fromisoformat(d['day_utc'])>=cutoff]
    date=at.date().isoformat()
    if not days or days[-1]['day_utc']!=date:days.append({'day_utc':date,'cycles':0,'channels':{n:{s:0 for s in STATES} for n in CHANNEL_SLA},'gap_events':0,'max_gap_seconds':0.})
    day=days[-1];day['cycles']+=1
    # Leave the V1 summary byte-compatible with the rollback collector.
    if 'analytical_clocks' in point:
        counts=day.setdefault('analytical_clocks',{'samples':0,'market':0,'radar':0})
        counts['samples']+=1
        for k,v in point['analytical_clocks'].items():counts[k]+=int(v)
    for name,row in point['channels'].items():day['channels'][name][row['status']]+=1
    # Two nominal 15m periods is an observation gap, never an inferred outage.
    day['gap_events']+=int(gap>1800);day['max_gap_seconds']=max(day['max_gap_seconds'],gap)
    result=seal({'schema':SCHEMA,'status':'RECORDING','started_at':started,'last_observed_at':at.isoformat(),'retention_days':RETENTION_DAYS,'days':days,'summary':_summary(days),'latest':point,'parent_state_sha256':parent,'scope':SCOPE,'execution_authorized':False,'full_mission_approved':False})
    verify(result)
    return result

def safe_advance(previous,snapshot,now):
    """Isolate a monitoring failure without resetting history or blocking the core."""
    if isinstance(previous,dict) and previous.get('status')=='HISTORY_REJECTED':return copy.deepcopy(previous)
    try:return advance(previous,snapshot,now)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
        code=str(e) if isinstance(e,ValueError) and str(e).startswith('SERVICE_') else type(e).__name__
        return {'schema':SCHEMA,'status':'HISTORY_REJECTED','reason':code,'previous_state_sha256':previous.get('sha256') if isinstance(previous,dict) and isinstance(previous.get('sha256'),str) and len(previous['sha256'])==64 else None,'history_reset':False,'full_mission_approved':False,'execution_authorized':False,'scope':SCOPE}

def restore(primary,sidecar,now):
    """Restore only verified observation state after an older collector omitted it."""
    if primary is None and sidecar is None:return None
    try:
        candidates=[]
        for item in (primary,sidecar):
            if item is None:continue
            body=verify(item)
            if stamp(body['last_observed_at'])>now:raise ValueError('SERVICE_RESTORE_FUTURE')
            candidates.append(item)
        candidates.sort(key=lambda x:stamp(x['last_observed_at']))
        if len(candidates)==2 and stamp(candidates[0]['last_observed_at'])==stamp(candidates[1]['last_observed_at']) and candidates[0]['sha256']!=candidates[1]['sha256']:raise ValueError('SERVICE_RESTORE_CONFLICT')
        return copy.deepcopy(candidates[-1])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError) as e:
        return {'schema':SCHEMA,'status':'HISTORY_REJECTED','reason':str(e) if isinstance(e,ValueError) and str(e).startswith('SERVICE_') else type(e).__name__,'history_reset':False,'execution_authorized':False,'full_mission_approved':False,'scope':SCOPE}
