"""Read-only actual settlement rates for reference-paper windows; never funding cash."""
import copy,datetime as dt,hashlib,math,re
from atlas.v61.analytics import canonical,number,stamp
from atlas.v61.replay_audit import identity
URL='https://www.okx.com/api/v5/public/funding-rate-history'
VERSION='ATLAS_OBSERVED_FUNDING_V1'
HOUR=3600000
REFERENCE_FIELDS=('id','kind','symbol','venue','signal_id','snapshot_at','entry','initial_sl','tp1','tp2','side','entered_at','closed_at','status')

def actual_rate(row):
    value=number(row.get('realizedRate'))
    if value is None or abs(value)>1:raise ValueError('ACTUAL_FUNDING_RATE_UNAVAILABLE')
    return value

def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()

def window(record,now):
    start=stamp(record.get('entered_at'));closed=stamp(record.get('closed_at')) if record.get('status')=='CLOSED' else None
    if record.get('kind')!='FORWARD_PAPER' or record.get('status') not in ('OPEN','CLOSED') or start is None or start>now or record.get('status')=='CLOSED' and (closed is None or closed<=start or closed>now):raise ValueError('FUNDING_RECORD_CLOCK')
    if stamp(record.get('snapshot_at')) is None or stamp(record['snapshot_at'])>start:raise ValueError('FUNDING_ENTRY_LOOKAHEAD')
    # Assessment may run shortly after the listed time; retain a two-minute
    # observation delay. No assumed fixed funding interval or inferred events.
    cutoff=(int(now.timestamp()*1000)-120000)//HOUR*HOUR
    end=min(int(closed.timestamp()*1000),cutoff) if closed else cutoff
    return int(start.timestamp()*1000)-60000,end

def validate_input(value,instrument,now):
    if value.get('schema')!='OKX_ACTUAL_FUNDING_INPUT_V1' or value.get('instrument')!=instrument or value.get('source')!=URL:raise ValueError('FUNDING_SOURCE_IDENTITY')
    received=stamp(value.get('received_at'))
    if received is None or received>now:raise ValueError('FUNDING_RECEIVE_CLOCK')
    start=value.get('start_ms');end=value.get('end_ms')
    if type(start) is not int or type(end) is not int or end<start or end>int(now.timestamp()*1000):raise ValueError('FUNDING_INPUT_WINDOW')
    rows=value.get('events')
    if not isinstance(rows,list) or len(rows)>5000:raise ValueError('FUNDING_EVENT_LIMIT')
    previous=None
    for row in rows:
        t=row.get('funding_time_ms');v=row.get('realized_rate')
        if type(t) is not int or not start<=t<=end or previous is not None and t<=previous or isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or abs(v)>1:raise ValueError('FUNDING_EVENT_INVALID')
        previous=t
    if value.get('coverage')!='PROVIDER_QUERY_PAGINATED_TO_START':raise ValueError('FUNDING_COVERAGE_UNVERIFIED')

def fetch(instrument,start,end,now,read,budget,old=None,clock=None):
    clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
    old=copy.deepcopy(old) if old else None
    lower=max(start,old['end_ms']-60000) if old else start
    cursor=end+1;observed={};pages=[];covered=False
    for _ in range(3):
        if budget['remaining']<=0:raise ValueError('FUNDING_REQUEST_BUDGET')
        budget['remaining']-=1
        raw=read(URL,{'instId':instrument,'after':str(cursor),'limit':'400'})
        if not isinstance(raw,dict) or raw.get('code')!='0' or not isinstance(raw.get('data'),list) or not raw['data']:raise ValueError('FUNDING_PROVIDER_RESPONSE_OR_LIMIT')
        rows=raw['data'];oldest=cursor;newest=None
        if len(rows)>400:raise ValueError('FUNDING_PROVIDER_PAGE_LIMIT')
        for row in rows:
            if not isinstance(row,dict) or row.get('instId')!=instrument or row.get('instType')!='SWAP':raise ValueError('FUNDING_INSTRUMENT_MISMATCH')
            t=int(row['fundingTime'])
            if not 0<t<cursor or t>int(now.timestamp()*1000)-120000:raise ValueError('FUNDING_FUTURE_OR_PAGINATION_CLOCK')
            oldest=min(oldest,t);newest=max(newest or t,t)
            if t<lower:continue
            rate=actual_rate(row)
            if row.get('method') not in ('current_period','next_period') or row.get('formulaType') not in ('noRate','withRate'):raise ValueError('FUNDING_METHOD_UNVERIFIED')
            event={'funding_time_ms':t,'realized_rate':rate,'method':row.get('method'),'formula_type':row.get('formulaType')}
            if t in observed and observed[t]!=event:raise ValueError('FUNDING_CONFLICT')
            observed[t]=event
        pages.append({'oldest_ms':oldest,'newest_ms':newest,'count':len(rows),'response_sha256':digest(raw)})
        if oldest<=lower:covered=True;break
        cursor=oldest
    if not covered:raise ValueError('FUNDING_HISTORY_COVERAGE_UNVERIFIED')
    events={r['funding_time_ms']:r for r in (old or {}).get('events',[])}
    for t,row in observed.items():
        if not lower<=t<=end:continue
        if t in events and events[t]!=row:raise ValueError('FUNDING_HISTORICAL_REVISION')
        events[t]=row
    value={'schema':'OKX_ACTUAL_FUNDING_INPUT_V1','source':URL,'instrument':instrument,'start_ms':start,'end_ms':end,'events':[events[t] for t in sorted(events) if start<=t<=end],'coverage':'PROVIDER_QUERY_PAGINATED_TO_START','received_at':max(now,clock()).isoformat(),'latest_query_pages':pages,'prior_input_sha256':digest(old) if old else None}
    validate_input(value,instrument,max(now,clock()))
    return value

def evaluate(record,value,provenance,now,observed_at=None):
    observed_at=observed_at or now
    if observed_at<now:raise ValueError('FUNDING_OBSERVATION_CLOCK')
    validate_input(value,provenance['instrument'],observed_at)
    start,end=window(record,now)
    if (value['start_ms'],value['end_ms'])!=(start,end):raise ValueError('FUNDING_EXPOSURE_WINDOW')
    entered=stamp(record['entered_at']).timestamp()*1000;closed=stamp(record.get('closed_at'))
    events=[]
    for r in value['events']:
        t=r['funding_time_ms']
        boundary=abs(t-entered)<=60000 or closed is not None and abs(t-closed.timestamp()*1000)<=60000
        if not boundary and (t<entered or closed is not None and t>closed.timestamp()*1000):continue
        events.append({**r,'at':dt.datetime.fromtimestamp(t/1000,dt.timezone.utc).isoformat(),'exposure':'ASSESSMENT_BOUNDARY_UNKNOWN' if boundary else 'INSIDE_RECORDED_REFERENCE_WINDOW_NOT_ACTUAL_POSITION'})
    return {'status':'OBSERVED_SETTLEMENT_RATES_ONLY','events':events,'observed_events':len(events),'boundary_unknown':sum(e['exposure']=='ASSESSMENT_BOUNDARY_UNKNOWN' for e in events),'observed_through':dt.datetime.fromtimestamp(end/1000,dt.timezone.utc).isoformat(),'funding_cost_usd':None,'cost_status':'UNKNOWN_SETTLEMENT_MARK_PRICE_AND_ACTUAL_ASSESSMENT_EXPOSURE','scope':'Actual realizedRate only during the recorded hourly-reference window. Alternative OHLC exits may differ. No forecast fallback, fixed interval, funding cash, PnL rewrite, zero-cost assumption or 18-month history claim.','execution_authorized':False}

def collect(journal,previous,legacy,now,read,clock=None):
    clock=clock or (lambda:dt.datetime.now(dt.timezone.utc))
    previous=previous or {};results={};inputs={};shared={};budget={'remaining':8}
    for record in journal.get('records',[])[-20:]:
        rid=record['id'];base={'id':rid,'symbol':record.get('symbol'),'reference_record':copy.deepcopy({k:record.get(k) for k in REFERENCE_FIELDS}),'execution_authorized':False}
        try:
            p=identity(record,legacy);start,end=window(record,now)
            if end<start:
                results[rid]={**base,'status':'AWAITING_SETTLED_CUTOFF'};continue
            cached=(previous.get('results') or {}).get(rid) or {};old=(previous.get('inputs') or {}).get(cached.get('input_sha256'))
            try:
                if old and digest(old)==cached.get('input_sha256'):
                    validate_input(old,p['instrument'],now)
                    if old['start_ms']!=start or old['end_ms']>end:old=None
                else:old=None
            except (ValueError,TypeError,KeyError):old=None
            if (p['instrument'],start,end) in shared:old=shared[(p['instrument'],start,end)]
            reused=bool(old and old['end_ms']==end)
            value=old if reused else fetch(p['instrument'],start,end,now,read,budget,old,clock)
            observed=max(now,clock());result=evaluate(record,value,p,now,observed)
            h=digest(value);result.update(base,provenance=p,input_sha256=h,cache_used=reused)
            results[rid]=result;inputs[h]=value;shared[(p['instrument'],start,end)]=value
        except Exception as error:
            code=str(error) if isinstance(error,ValueError) and re.fullmatch(r'[A-Z0-9_]{1,90}',str(error)) else type(error).__name__
            results[rid]={**base,'status':'DEFERRED' if code=='FUNDING_REQUEST_BUDGET' else 'UNAVAILABLE','reason':code}
    return {'schema':VERSION,'as_of':now.isoformat(),'generated_at':max(now,clock()).isoformat(),'results':results,'inputs':inputs,'requests_used':8-budget['remaining'],'max_recent_records':20,'original_journal_mutated':False,'execution_authorized':False}

def reproduce(bundle,rid):
    if bundle.get('schema')!=VERSION:raise ValueError('FUNDING_SCHEMA')
    r=bundle['results'][rid];value=bundle['inputs'][r['input_sha256']]
    if digest(value)!=r['input_sha256']:raise ValueError('FUNDING_INPUT_HASH')
    identity(r['reference_record'],{'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{rid:r['provenance']}})
    result=evaluate(r['reference_record'],value,r['provenance'],stamp(bundle['as_of']),stamp(bundle['generated_at']))
    if any(r.get(k)!=v for k,v in result.items()):raise ValueError('FUNDING_RESULT_MISMATCH')
    return result
