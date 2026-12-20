"""Frozen same-contract OHLC inputs for read-only canonical JEV research.

No strategy copy, orders, notification, journal, parameter or independent-lab writes.
Historical reconstructed decisions must remain BACKTEST evidence, never live feeds.
"""
import bisect,copy,datetime as dt,hashlib,json,math,re,time,threading,urllib.request,urllib.parse
from pathlib import Path
from atlas.v61.analytics import canonical,stamp
UTC=dt.timezone.utc
URL='https://www.okx.com/api/v5/market/history-candles'
STEPS={'1H':3600000,'4H':14400000,'1Dutc':86400000}
SCHEMA='ATLAS_JEV_HISTORY_SERIES_V1'

def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()

def page_rows(response,instrument,tf,cursor):
    if not isinstance(response,dict) or response.get('code')!='0' or not isinstance(response.get('data'),list) or not 0<len(response['data'])<=300:raise ValueError('HISTORY_PROVIDER_RESPONSE')
    out=[];previous=cursor;step=STEPS[tf]
    for row in response['data']:
        if not isinstance(row,list) or len(row)!=9 or not all(isinstance(v,str) for v in row):raise ValueError('HISTORY_ROW_SCHEMA')
        t=int(row[0]);values=[float(v) for v in row[1:8]]
        if t<=0 or t%step or t>=previous or not all(math.isfinite(x) for x in values) or row[8]!='1':raise ValueError('HISTORY_ROW_CLOCK_OR_VALUES')
        o,h,l,c,*volumes=values
        if not 0<l<=min(o,c)<=max(o,c)<=h or min(volumes)<0 or t+step>cursor:raise ValueError('HISTORY_OHLC_OR_UNCLOSED')
        previous=t;out.append(row[:])
    return out

def fetch_series(symbol,tf,start,end,read):
    if not re.fullmatch(r'(BTC|ETH|SOL)',symbol) or tf not in STEPS:raise ValueError('HISTORY_IDENTITY')
    step=STEPS[tf]
    if type(start) is not int or type(end) is not int or start<=0 or start%step or end%step or end<=start or (end-start)//step>20000:raise ValueError('HISTORY_WINDOW')
    instrument=symbol+'-USDT-SWAP';cursor=end;pages=[]
    for _ in range(180):
        params={'instId':instrument,'bar':tf,'after':str(cursor),'limit':'300'}
        response=read(URL,params);rows=page_rows(response,instrument,tf,cursor)
        pages.append({'params':params,'response':copy.deepcopy(response),'response_sha256':digest(response)})
        oldest=int(rows[-1][0])
        if oldest<=start:break
        cursor=oldest
    else:raise ValueError('HISTORY_PAGE_BUDGET')
    value={'schema':SCHEMA,'source':URL,'venue':'OKX_SWAP','instrument':instrument,'timeframe':tf,'start_ms':start,'end_ms':end,'pages':pages}
    rows=validate_series(value);value['rows_sha256']=digest(rows)
    return value

def validate_series(value):
    if value.get('schema')!=SCHEMA or value.get('source')!=URL or value.get('venue')!='OKX_SWAP' or not re.fullmatch(r'(BTC|ETH|SOL)-USDT-SWAP',str(value.get('instrument',''))):raise ValueError('HISTORY_SOURCE_IDENTITY')
    tf=value.get('timeframe');step=STEPS.get(tf);start=value.get('start_ms');end=value.get('end_ms')
    if not step or type(start) is not int or type(end) is not int or start<=0 or start%step or end%step or not 0<(end-start)//step<=20000:raise ValueError('HISTORY_WINDOW')
    pages=value.get('pages')
    if not isinstance(pages,list) or not 0<len(pages)<=180:raise ValueError('HISTORY_PAGE_BUDGET')
    rows={};cursor=end
    for p in pages:
        expected={'instId':value['instrument'],'bar':tf,'after':str(cursor),'limit':'300'}
        if p.get('params')!=expected or digest(p.get('response'))!=p.get('response_sha256'):raise ValueError('HISTORY_PAGE_PROVENANCE')
        raw=page_rows(p['response'],value['instrument'],tf,cursor)
        for r in raw:
            t=int(r[0])
            if start<=t<end:
                if t in rows:raise ValueError('HISTORY_DUPLICATE')
                rows[t]=r
        cursor=int(raw[-1][0])
    expected=list(range(start,end,step))
    if sorted(rows)!=expected:raise ValueError('HISTORY_GAP_OR_CUTOFF')
    result=[rows[t] for t in expected]
    if value.get('rows_sha256') is not None and value['rows_sha256']!=digest(result):raise ValueError('HISTORY_ROWS_HASH')
    return result

class FrozenReader:
    """Only expose bars closed by the supplied decision clock to existing JEV code."""
    def __init__(self,series,as_of):
        if not isinstance(as_of,dt.datetime) or as_of.tzinfo is None:raise ValueError('HISTORY_ASOF')
        self.as_of=as_of;self.series={};self.times={}
        for value in series:
            key=(value['instrument'],value['timeframe'])
            if key in self.series:raise ValueError('HISTORY_DUPLICATE_SERIES')
            rows=validate_series(value);self.series[key]=rows;self.times[key]=[int(r[0]) for r in rows]
    def __call__(self,url,params,headers=None):
        if url not in ('https://www.okx.com/api/v5/market/candles',URL):raise ValueError('HISTORY_EXTERNAL_IO_FORBIDDEN')
        key=(params.get('instId'),params.get('bar'))
        if key not in self.series:raise ValueError('HISTORY_SERIES_UNAVAILABLE')
        step=STEPS[key[1]];cutoff=int(self.as_of.timestamp()*1000)//step*step
        limit=int(params.get('limit',100))
        if not 1<=limit<=300 or set(params)-{'instId','bar','limit','after'}:raise ValueError('HISTORY_QUERY')
        after=int(params['after']) if 'after' in params else cutoff
        cutoff=min(cutoff,after);idx=bisect.bisect_left(self.times[key],cutoff)
        return {'code':'0','msg':'FROZEN_READ_ONLY_NOT_LIVE','data':copy.deepcopy(list(reversed(self.series[key][max(0,idx-limit):idx])))}

class PublicReader:
    def __init__(self):self.lock=threading.Lock();self.last=0.;self.requests=0
    def __call__(self,url,params):
        if url!=URL:raise ValueError('HISTORY_ENDPOINT')
        with self.lock:
            wait=max(0,.6-(time.monotonic()-self.last))
            if wait:time.sleep(wait)
            if self.requests>=600:raise ValueError('HISTORY_TOTAL_REQUEST_BUDGET')
            self.requests+=1;self.last=time.monotonic()
        req=urllib.request.Request(url+'?'+urllib.parse.urlencode(params),headers={'User-Agent':'ATLAS-Research/2.0'})
        with urllib.request.urlopen(req,timeout=25) as response:
            if urllib.parse.urlsplit(response.url).hostname!='www.okx.com':raise ValueError('HISTORY_RESPONSE_HOST')
            raw=response.read(2000001)
        if len(raw)>2000000:raise ValueError('HISTORY_RESPONSE_SIZE')
        return json.loads(raw)

def verify_code(protocol,root):
    if not re.fullmatch(r'[a-f0-9]{40}',str(protocol.get('code_commit',''))):raise ValueError('HISTORY_CODE_COMMIT')
    expected=protocol.get('canonical_blobs') or {}
    required={'atlas_core.py','atlas_futures_v2.py','atlas_macro_events.py','atlas_futures_costs.py','atlas/trading/futures_costs.py','atlas/v61/analytics.py'}
    if set(expected)!=required:raise ValueError('HISTORY_CODE_INVENTORY')
    for path,sha in expected.items():
        raw=(Path(root)/path).read_bytes();actual=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if actual!=sha:raise ValueError('HISTORY_CANONICAL_CODE_MISMATCH')
    if protocol.get('minimum_daily_bars')!=220 or protocol.get('minimum_rr')!=2 or protocol.get('execution_authorized') is not False:raise ValueError('HISTORY_POLICY')

def capture(protocol,root,read=None,previous=None,progress=None):
    from concurrent.futures import ThreadPoolExecutor,as_completed
    verify_code(protocol,root);read=read or PublicReader()
    start=stamp(protocol.get('research_start'));end=stamp(protocol.get('research_end'))
    if start is None or end is None or end<=start or end>dt.datetime.now(UTC) or protocol.get('symbols')!=['BTC','ETH','SOL'] or protocol.get('venue')!='OKX_SWAP':raise ValueError('HISTORY_PROTOCOL_WINDOW')
    old={}
    if previous and previous.get('schema')=='ATLAS_JEV_HISTORY_DATASET_V1' and previous.get('protocol')==protocol:
        for value in previous.get('series',[]):
            try:validate_series(value);old[(value['instrument'],value['timeframe'])]=value
            except (ValueError,TypeError,KeyError):pass
    def one(symbol,tf):
        step=STEPS[tf];lo=int(start.timestamp()*1000)//step*step-250*step;hi=int(end.timestamp()*1000)//step*step
        cached=old.get((symbol+'-USDT-SWAP',tf))
        if cached and cached['start_ms']==lo and cached['end_ms']==hi:return cached
        return fetch_series(symbol,tf,lo,hi,read)
    results=[];errors=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(one,s,tf):(s,tf) for s in protocol['symbols'] for tf in STEPS}
        for future in as_completed(futures):
            s,tf=futures[future]
            try:
                value=future.result();results.append(value)
                if progress:progress({'symbol':s,'timeframe':tf,'status':'VERIFIED_INPUT','bars':len(validate_series(value)),'pages':len(value['pages'])})
            except Exception as error:
                errors.append({'symbol':s,'timeframe':tf,'status':'UNAVAILABLE','reason':type(error).__name__})
                if progress:progress(errors[-1])
    verify_code(protocol,root)
    return {'schema':'ATLAS_JEV_HISTORY_DATASET_V1','captured_at':dt.datetime.now(UTC).isoformat(),'protocol':copy.deepcopy(protocol),'series':sorted(results,key=lambda x:(x['instrument'],x['timeframe'])),'errors':errors,'status':'COMPLETE_INPUTS_ONLY' if len(results)==9 and not errors else 'PARTIAL_INPUTS','requests_used':getattr(read,'requests',None),'execution_authorized':False,'production_parameters_changed':False,'scope':'Retrospectively retrieved same-contract raw OHLC; no historical published snapshots, executed fills, PnL, model superiority or independent unseen holdout are claimed.'}

if __name__=='__main__':
    import argparse,gzip
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--protocol',required=True);parser.add_argument('--output',required=True);parser.add_argument('--resume',action='store_true');args=parser.parse_args()
    root=Path(__file__).resolve().parents[2];protocol=json.loads(Path(args.protocol).read_text());out=Path(args.output)
    previous=json.loads(gzip.decompress(out.read_bytes())) if args.resume and out.exists() else None
    dataset=capture(protocol,root,previous=previous,progress=lambda x:print(json.dumps(x),flush=True))
    raw=canonical(dataset).encode();out.write_bytes(gzip.compress(raw,mtime=0))
    print(json.dumps({'status':dataset['status'],'series':len(dataset['series']),'errors':dataset['errors'],'requests_used':dataset['requests_used'],'gzip_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'bytes':out.stat().st_size}),flush=True)
