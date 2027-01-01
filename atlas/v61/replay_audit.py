"""Read-only OHLC range audit of recorded reference-paper trades, never fills."""
import copy,datetime as dt,hashlib,re,math
from atlas.v61.analytics import canonical,number,positive,stamp

HOUR=3600000
VERSION='OHLC_RANGE_AUDIT_V2'
LEGACY_VERSION='OHLC_RANGE_AUDIT_V1'
URL='https://www.okx.com/api/v5/market/history-candles'
RECORD_FIELDS=('id','kind','symbol','venue','signal_id','snapshot_at','entered_at','closed_at','status','entry','initial_sl','tp1','tp2','side','fills','qty','cost_model')

def record_fingerprint(record):
    return hashlib.sha256(canonical({k:record.get(k) for k in RECORD_FIELDS}).encode()).hexdigest()

SCOPE='Observed closed-hour ranges only. A level inside a range does not prove a fill or touch order. No PnL or production parameters are changed.'

def identity(record,legacy):
    item=record.get('entry_evidence')
    if not item and legacy.get('schema')=='ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1':item=(legacy.get('records') or {}).get(record.get('id'))
    if not isinstance(item,dict):raise ValueError('ENTRY_IDENTITY_UNAVAILABLE')
    if any(item.get(k)!=record.get(r) for k,r in [('symbol','symbol'),('venue','venue'),('signal_id','signal_id'),('snapshot_at','snapshot_at')]):raise ValueError('ENTRY_IDENTITY_MISMATCH')
    if any(item.get(k)!=record.get(r) for k,r in [('entry_reference','entry'),('initial_sl','initial_sl'),('tp1','tp1'),('tp2','tp2'),('side','side')]):raise ValueError('ENTRY_LEVEL_PROVENANCE_MISMATCH')
    if item['venue']!='OKX_SWAP':raise ValueError('UNSUPPORTED_AUDIT_VENUE')
    instrument=item.get('instrument')
    if not isinstance(instrument,str) or not re.fullmatch(r'[A-Z0-9]{2,20}-USDT-SWAP',instrument) or instrument!=record['symbol']+'-USDT-SWAP':raise ValueError('INSTRUMENT_IDENTITY')
    if not any(re.fullmatch(r'[a-f0-9]{64}',str(item.get(k,''))) for k in ('source_sha256','source_payload_canonical_sha256')):raise ValueError('ENTRY_HASH_UNAVAILABLE')
    if item.get('source_commit') and not re.fullmatch(r'[a-f0-9]{40}',item['source_commit']):raise ValueError('SOURCE_COMMIT')
    return copy.deepcopy(item)

def window(record,now):
    entered=stamp(record.get('entered_at'));closed=stamp(record.get('closed_at')) if record.get('status')=='CLOSED' else None
    if record.get('kind')!='FORWARD_PAPER':raise ValueError('EVIDENCE_PLANE_MISMATCH')
    if entered is None or entered>now or record.get('status')=='CLOSED' and (closed is None or closed<=entered or closed>now):raise ValueError('RECORD_CLOCK')
    end=int(closed.timestamp()*1000) if closed else int(now.timestamp()*1000)//HOUR*HOUR
    if end%HOUR:raise ValueError('NON_HOURLY_REFERENCE_EXIT')
    start=int(entered.timestamp()*1000)//HOUR*HOUR
    return start,end,entered

def digest(evidence):
    return hashlib.sha256(canonical({k:evidence.get(k) for k in ('venue','instrument','bars')}).encode()).hexdigest()

def normalize(rows,now):
    if len(rows)>300:raise ValueError('EXPOSURE_EXCEEDS_BOUNDED_HISTORY_WINDOW')
    out=[];previous=None
    for row in rows:
        if not isinstance(row,list) or len(row)!=5 or type(row[0]) is not int or row[0]%HOUR:raise ValueError('BAR_SCHEMA')
        t,o,h,l,c=row
        if any(not positive(x) for x in (o,h,l,c)) or l>min(o,c) or h<max(o,c):raise ValueError('INVALID_OHLC')
        if t+HOUR>int(now.timestamp()*1000):raise ValueError('UNCLOSED_OR_FUTURE_BAR')
        if previous is not None and t!=previous+HOUR:raise ValueError('GAP_DUPLICATE_OR_REVERSED_BARS')
        previous=t;out.append(row[:])
    return out

def audit(record,evidence,provenance,now,observed_at=None):
    start,end,entered=window(record,now)
    if (end-start)//HOUR>300:raise ValueError('EXPOSURE_EXCEEDS_BOUNDED_HISTORY_WINDOW')
    if evidence.get('venue')!=record['venue'] or evidence.get('instrument')!=provenance['instrument']:raise ValueError('CANDLE_VENUE_MISMATCH')
    observed_at=observed_at or now
    if observed_at<now or stamp(evidence.get('received_at')) is None or stamp(evidence['received_at'])>observed_at:raise ValueError('INPUT_RECEIVE_CLOCK')
    if stamp(provenance.get('snapshot_at')) is None or stamp(provenance['snapshot_at'])>entered:raise ValueError('ENTRY_SOURCE_LOOKAHEAD')
    e=number(record.get('entry'));sl=number(record.get('initial_sl'));tp1=number(record.get('tp1'));tp2=number(record.get('tp2'));side=record.get('side')
    if not all(positive(x) for x in (e,sl,tp1,tp2)) or side not in ('LONG','SHORT') or not (sl<e<tp1<tp2 if side=='LONG' else tp2<tp1<e<sl):raise ValueError('INVALID_RECORDED_BRACKETS')
    rows=normalize(evidence.get('bars') or [],now)
    expected=list(range(start,end,HOUR))
    if not expected:return {'status':'AWAITING_FIRST_CLOSE','events':[],'first_touches':{},'execution_authorized':False}
    if [r[0] for r in rows]!=expected:raise ValueError('INCOMPLETE_EXPOSURE_WINDOW')
    fills=record.get('fills') or []
    if any(stamp(f.get('at')) is None or stamp(f['at'])<entered or stamp(f['at'])>now or record.get('status')=='CLOSED' and stamp(f['at']).timestamp()*1000>end for f in fills):raise ValueError('RECORDED_FILL_CLOCK')
    events=[];first={};entry_ambiguous=False;mfe=mae=0.;full=0
    entry_ms=entered.timestamp()*1000
    for t,o,h,l,c in rows:
        partial=t<entry_ms
        # A reference TP1 can change the protective stop only after its recorded time.
        be=any(f.get('reason')=='TP1_REFERENCE' and stamp(f['at']).timestamp()*1000<=t for f in fills)
        stop=e if be else sl
        hit=[]
        if l<=stop if side=='LONG' else h>=stop:hit.append('SL')
        if h>=tp1 if side=='LONG' else l<=tp1:hit.append('TP1')
        if h>=tp2 if side=='LONG' else l<=tp2:hit.append('TP2')
        at=dt.datetime.fromtimestamp((t+HOUR)/1000,dt.timezone.utc).isoformat()
        if partial and hit:entry_ambiguous=True
        if hit:
            code='PRE_POST_ENTRY_ORDER_UNKNOWN' if partial else 'SL_TP_ORDER_UNKNOWN' if 'SL' in hit and any(x.startswith('TP') for x in hit) else 'RANGE_TOUCH_NOT_FILL'
            events.append({'bar_open_ms':t,'bar_closed_at':at,'levels':hit,'stop_reference':stop,'status':code})
            if not partial:
                for level in hit:first.setdefault(level,at)
        if not partial:
            full+=1;mfe=max(mfe,100*((h/e-1) if side=='LONG' else (1-l/e)));mae=min(mae,100*((l/e-1) if side=='LONG' else (1-h/e)))
    attainability='WITHIN_ENTRY_HOUR_RANGE_NOT_PROOF_OF_FILL' if rows[0][3]<=e<=rows[0][2] else 'REFERENCE_OUTSIDE_ENTRY_HOUR_RANGE'
    if not all(math.isfinite(x) for x in (mfe,mae)):raise ValueError('NONFINITE_REPLAY_RETURN')
    lag=(stamp(record['closed_at'])-stamp(first['SL'])).total_seconds() if record.get('status')=='CLOSED' and first.get('SL') else None
    from atlas_paper_execution_v2 import simulate_bracket_path
    try:scenario=simulate_bracket_path(record,rows,now)
    except ValueError as error:scenario={'status':'UNAVAILABLE','reason':str(error),'execution_authorized':False}
    return {'execution_scenario':scenario,'status':'ENTRY_WINDOW_AMBIGUOUS' if entry_ambiguous else 'AUDITED_RANGE_ONLY','events':events,'first_touches':first,'entry_reference_attainability':attainability,'initial_partial_hour_excluded_from_excursions':entry_ms>start,'complete_post_entry_hours':full,'observed_mfe_pct':mfe if full else None,'observed_mae_pct':mae if full else None,'excursion_basis':'Complete closed post-entry hours only; not full tick-path MFE/MAE','reference_exit_minus_first_stop_touch_seconds':lag,'evaluated_until':dt.datetime.fromtimestamp(end/1000,dt.timezone.utc).isoformat(),'input_sha256':digest(evidence),'execution_authorized':False}

def fetch_history(instrument,start,end,now,read,budget):
    cursor=end;rows={}
    for _ in range(3):
        if budget['remaining']<=0:raise ValueError('REQUEST_BUDGET_DEFERRED')
        budget['remaining']-=1
        obj=read(URL,{'instId':instrument,'bar':'1H','after':str(cursor),'limit':'100'})
        if not isinstance(obj,dict) or obj.get('code')!='0' or not isinstance(obj.get('data'),list):raise ValueError('PROVIDER_RESPONSE')
        data=obj['data']
        if not data:break
        oldest=cursor
        for raw in data:
            if not isinstance(raw,list) or len(raw)<9 or str(raw[8])!='1':raise ValueError('UNCONFIRMED_OR_INVALID_PROVIDER_CANDLE')
            t=int(raw[0]);oldest=min(oldest,t)
            bar=[t,*[float(x) for x in raw[1:5]]]
            normalize([bar],now)
            if t in rows and rows[t]!=bar:raise ValueError('CONFLICTING_PROVIDER_CANDLES')
            rows[t]=bar
        if oldest>=cursor:raise ValueError('PAGINATION_DID_NOT_ADVANCE')
        if oldest<=start:break
        cursor=oldest
    selected=[rows[t] for t in sorted(rows) if start<=t<end]
    normalize(selected,now)
    return {'venue':'OKX_SWAP','instrument':instrument,'bars':selected,'received_at':max(now,dt.datetime.now(dt.timezone.utc)).isoformat(),'provider_url':URL,'timeframe':'1H','timestamp_basis':'UTC candle open; only provider-confirmed closed candles'}

def collect(journal,previous,legacy,now,read):
    """Fetch once, or evaluate only the supplied archive when read is None."""
    previous=previous if isinstance(previous,dict) else {};legacy=legacy if isinstance(legacy,dict) else {}
    old=previous.get('results');old=old if isinstance(old,dict) else {}
    old_inputs=previous.get('inputs');old_inputs=old_inputs if isinstance(old_inputs,dict) else {}
    results={};inputs={};budget={'remaining':8}
    for record in journal.get('records',[])[-20:]:
        rid=record['id'];reference=copy.deepcopy({k:record.get(k) for k in RECORD_FIELDS})
        base={'id':rid,'symbol':record.get('symbol'),'reference_status':record.get('status'),'reference_record':reference,'kind':'READ_ONLY_RANGE_AUDIT','version':VERSION}
        try:
            provenance=identity(record,legacy);start,end,_=window(record,now)
            fingerprint=record_fingerprint(record)
            try:
                cached=old.get(rid) or {};input_hash=cached.get('input_sha256');cached_input=old_inputs.get(input_hash)
                covered=cached_input and cached_input.get('bars') and cached_input['bars'][0][0]==start and cached_input['bars'][-1][0]+HOUR==end
                if cached.get('version') in (VERSION,LEGACY_VERSION) and covered and digest(cached_input)==input_hash:
                    # Revalidate clocks, coverage and identity even when no network is needed.
                    if read is None and not stamp(cached_input.get('received_at'))<=stamp(previous['generated_at'])<=now:
                        raise ValueError('INPUT_RECEIVE_CLOCK')
                    result=audit(record,cached_input,provenance,now,max(now,dt.datetime.now(dt.timezone.utc)))
                    result.update(base,provenance=provenance,record_sha256=fingerprint,cache_used=True)
                    results[rid]=result;inputs[input_hash]=copy.deepcopy(cached_input);continue
            except (ValueError,TypeError,KeyError,IndexError,AttributeError):pass
            if end<=int(stamp(record['entered_at']).timestamp()*1000):
                results[rid]={**base,'status':'AWAITING_FIRST_CLOSE'};continue
            if (end-start)//HOUR>300:raise ValueError('EXPOSURE_EXCEEDS_BOUNDED_HISTORY_WINDOW')
            if read is None:
                # The decision already happened. Missing bars must wait for a later collection.
                if cached.get('status')=='DEFERRED':raise ValueError('REQUEST_BUDGET_DEFERRED')
                raise ValueError('PREDECISION_CANDLES_UNAVAILABLE')
            evidence=fetch_history(provenance['instrument'],start,end,now,read,budget)
            result=audit(record,evidence,provenance,now,max(now,dt.datetime.now(dt.timezone.utc)))
            result.update(base,provenance=provenance,record_sha256=fingerprint,cache_used=False)
            results[rid]=result;inputs[result['input_sha256']]=evidence
        except Exception as error:
            reason=str(error) if isinstance(error,ValueError) and re.fullmatch(r'[A-Z0-9_]{1,80}',str(error)) else type(error).__name__
            results[rid]={**base,'status':'DEFERRED' if reason=='REQUEST_BUDGET_DEFERRED' else 'UNAVAILABLE','reason':reason}
    return {'schema':VERSION,'generated_at':max(now,dt.datetime.now(dt.timezone.utc)).isoformat(),'as_of':now.isoformat(),'journal_observed_at':journal.get('generated_at'),'scope':SCOPE,'mode':'READ_ONLY_RESEARCH','execution_authorized':False,'max_recent_records':20,'requests_used':8-budget['remaining'],'results':results,'inputs':inputs,'funding':'NOT_OBSERVED; separate scenario PnL excludes funding, original journal PnL is unchanged','original_journal_mutated':False}

def bind_journal(frozen,journal,legacy,decision):
    """Recompute a changed paper reference from pre-decision inputs without fetching again."""
    records=journal.get('records',[])[-20:]
    results=frozen['results']
    if all(r['id'] in results and record_fingerprint(r)==record_fingerprint(results[r['id']]['reference_record'])
           for r in records):
        return frozen
    result=collect(journal,frozen,legacy,decision,None)
    result['inputs_collected_at']=frozen['generated_at']
    result['requests_used']=frozen['requests_used']
    return result

def reproduce(bundle,record_id):
    """Recompute a stored observation using only its frozen inputs; no network."""
    if bundle.get('schema') not in (VERSION,LEGACY_VERSION):raise ValueError('REPLAY_SCHEMA')
    result=bundle['results'][record_id];evidence=bundle['inputs'][result['input_sha256']]
    if digest(evidence)!=result['input_sha256']:raise ValueError('REPLAY_INPUT_HASH')
    if 'inputs_collected_at' in bundle:
        if not (stamp(evidence['received_at'])<=stamp(bundle['inputs_collected_at'])
                <=stamp(bundle['as_of'])==stamp(bundle['journal_observed_at'])<=stamp(bundle['generated_at'])):
            raise ValueError('INPUT_RECEIVE_CLOCK')
    identity(result['reference_record'],{'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{record_id:result['provenance']}})
    if bundle['schema']==VERSION and record_fingerprint(result['reference_record'])!=result['record_sha256']:raise ValueError('REPLAY_RECORD_HASH')
    calculated=audit(result['reference_record'],evidence,result['provenance'],stamp(bundle['as_of']),stamp(bundle['generated_at']))
    if bundle['schema']==LEGACY_VERSION:calculated.pop('execution_scenario',None)
    if any(result.get(k)!=v for k,v in calculated.items()):raise ValueError('REPLAY_RESULT_MISMATCH')
    return calculated
