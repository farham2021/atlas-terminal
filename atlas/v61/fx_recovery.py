"""Independent FX evidence recovery; never changes the canonical analysis plane."""
import copy,datetime as dt,math
from atlas.v61.analytics import canonical,fx_coverage,stamp,number,FX_REQUIRED
from atlas_core import nerkhara_rows,NERKHARA_URL,iran_fx_fallback

NOBITEX='https://apiv2.nobitex.ir/v3/orderbook/USDTIRT'
WALLEX='https://api.wallex.ir/v1/markets'
REFERENCE='https://api.frankfurter.dev/v2/rates'

def combine(current,cached,reference,now):
    groups={};conflicts=[]
    for row in list(current or [])+list(cached or []):
        if not isinstance(row,dict) or not isinstance(row.get('symbol'),str):continue
        r=copy.deepcopy(row)
        value=number(r.get('price_toman'));raw_price=number(r.get('price'));unit=str(r.get('unit','')).upper()
        if 'price' in r:r['price']=raw_price
        r['unit']=unit
        if unit not in ('IRR','TOMAN','TMN','IRT') or value is None or value<=0 or 'price' in r and raw_price is None or raw_price is not None and not math.isclose(raw_price,value*(10 if unit=='IRR' else 1),rel_tol=1e-8,abs_tol=1e-8):
            r['unverified_price_toman']=value;r['price_toman']=None;r['diagnostic_code']='FX_UNIT_OR_VALUE_MISMATCH'
        else:r['price_toman']=value
        try:classified=fx_coverage([r],[],now)['rows'][0]
        except (ValueError,TypeError,KeyError,OverflowError):
            classified={**r,'data_class':'INVALID','covers':r['symbol']}
        cover=classified.get('covers');groups.setdefault(cover,[]).append(classified)
    selected=[]
    for cover,rows in groups.items():
        seen={};bad=set()
        for r in rows:
            if r['data_class'] not in ('OBSERVED','COMPUTED'):continue
            identity=(r.get('source'),r.get('symbol'),r.get('captured_at'))
            signature=canonical({k:r.get(k) for k in ('price_toman','unit','derived','inputs_at')})
            if identity in seen and seen[identity]!=signature:bad.add(identity)
            seen[identity]=signature
        good=[r for r in rows if (r.get('source'),r.get('symbol'),r.get('captured_at')) not in bad and r['data_class'] in ('OBSERVED','COMPUTED')]
        if bad:conflicts.append({'covers':cover,'code':'SAME_SOURCE_CLOCK_PRICE_CONFLICT'})
        if good:
            # Keep genuine observations ahead of computed references, and the newest
            # clock within each class. Transport reception never renews quote time.
            good.sort(key=lambda r:(r['data_class']=='OBSERVED',stamp(r['captured_at'])),reverse=True)
            selected.append(good[0])
        elif rows:
            r=max(rows,key=lambda x:stamp(x.get('captured_at')) or dt.datetime.min.replace(tzinfo=dt.timezone.utc))
            r=copy.deepcopy(r)
            if bad:r['price_toman']=None;r['data_class']='INVALID';r['diagnostic_code']='SAME_SOURCE_CLOCK_PRICE_CONFLICT'
            selected.append(r)
    # Malformed provider input dates must not break unrelated valid rows.
    output=[]
    for r in selected:
        try:output.extend(fx_coverage([r],[],now)['rows'])
        except (ValueError,TypeError,KeyError,OverflowError):output.append({**r,'data_class':'INVALID'})
    safe=[r for r in output if r.get('data_class')!='INVALID']
    result=fx_coverage(safe,reference,now)
    result['rows'].extend(r for r in output if r.get('data_class')=='INVALID')
    result['conflicts']=conflicts
    result['evidence_plane']='INDEPENDENT_FX_DISPLAY_ONLY_NOT_CANONICAL_TRADE_GATE'
    return result

def recover(current,previous,reference,now,read,telemetry=None):
    previous=previous if isinstance(previous,dict) else {};telemetry=copy.deepcopy(telemetry) if isinstance(telemetry,dict) else {}
    cached=previous.get('rows') or [];initial=combine(current,cached,reference,now)
    attempts=[];requests=0;recovered=[];reason=None
    retry_at=stamp(telemetry.get('retry_after'))
    if initial['effective']<10 and retry_at and now<retry_at:
        reason='RETRY_BACKOFF'
    elif initial['effective']<10:
        # Reuse permitted canonical parsers. At most three new HTTP requests:
        # NerkhAra and, only if USDT is missing, Nobitex then Wallex.
        try:
            requests+=1;raw=read(NERKHARA_URL,{})
            recovered=nerkhara_rows(raw,now)
            attempts.append({'source':'NERKHARA','status':'VERIFIED' if recovered else 'NO_VALID_ROWS'})
            if recovered:telemetry['last_provider_success_at']=now.isoformat()
        except Exception as error:attempts.append({'source':'NERKHARA','status':'UNAVAILABLE','code':type(error).__name__})
        merged=combine(current,list(cached)+recovered,reference,now)
        valid=[r for r in merged['rows'] if r.get('data_class') in ('OBSERVED','COMPUTED')]
        if not any(r.get('covers')=='USDT_IRR' for r in valid):
            def bounded(url,params):
                nonlocal requests
                if url==REFERENCE:return reference
                if url not in (NOBITEX,WALLEX) or requests>=3:raise ValueError('FX_RECOVERY_REQUEST_BUDGET')
                requests+=1
                return read(url,params)
            source={'fx':copy.deepcopy(valid)}
            iran_fx_fallback(source,{},now,bounded)
            fresh_usdt=[r for r in source['fx'] if r.get('symbol')=='USDT_IRR']
            recovered.extend(fresh_usdt)
            attempts.append({'source':'LOCAL_USDT_CANONICAL_FALLBACK','status':'VERIFIED' if fresh_usdt else 'UNAVAILABLE'})
            if fresh_usdt:telemetry['last_provider_success_at']=now.isoformat()
    result=combine(current,list(cached)+recovered,reference,now)
    full=result['effective']==10
    for key in ('successful_coverage_cycles','failed_coverage_cycles'):
        if type(telemetry.get(key)) is not int or telemetry[key]<0:telemetry[key]=0
    telemetry['successful_coverage_cycles' if full else 'failed_coverage_cycles']+=1
    total=telemetry['successful_coverage_cycles']+telemetry['failed_coverage_cycles']
    since=stamp(telemetry.get('unavailable_since'))
    telemetry.update(status='EFFECTIVE_COVERAGE_VERIFIED' if full else 'PARTIAL_OR_UNAVAILABLE',evaluated_at=now.isoformat(),requests_used=requests,attempts=attempts,reason=reason,
        coverage_success_rate=telemetry['successful_coverage_cycles']/total,
        recovery_seconds=max(0,(now-since).total_seconds()) if full and since else None,
        unavailable_since=None if full else (since or now).isoformat(),
        retry_after=None if full else (now+dt.timedelta(seconds=120)).isoformat() if requests else telemetry.get('retry_after'),
        retained_row_clocks='Provider captured_at and inputs_at preserved; no observation clock renewal',
        scope='Independent FX coverage only. Does not authorize trades, refresh JEV or change risk thresholds.')
    return result,telemetry
