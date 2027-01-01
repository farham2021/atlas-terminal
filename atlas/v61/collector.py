"""Zero-cost public snapshot coordinator and isolated journal single writer."""
import sys
import time
import argparse,concurrent.futures,datetime as dt,hashlib,json,pathlib,re,urllib.request,urllib.parse,xml.etree.ElementTree as ET
from atlas.v61.analytics import *
from atlas.v61.forward import advance
from atlas.v61.continuity import read_parent, service_parent
from atlas.v61 import radar_refresh
from atlas.v61.market_refresh import confirm_hour_rollover, observed_derivatives
from atlas.v61 import jev_reconciliation
from atlas.v61.reference_gate import near_entries
from atlas.v61.acceptance import assess
from atlas.v61.service_observations import safe_advance as record_service_observation
from atlas.v61.eligibility import collect as collect_eligibility,valid_groups
from atlas.v61.replay_audit import collect as collect_replay_audit,bind_journal
from atlas.v61.fx_recovery import recover as recover_fx,combine as combine_fx
from atlas.v61.indicator_audit import reconcile as reconcile_indicators
from atlas.v61.funding_history import collect as collect_funding
from atlas.v61.reliability import acquire, source_health, components
from atlas_core import cg_market_rows,get
SCHEMA='ATLAS_V61_V1'
FEEDS={'market':('atlas-jev-feed','atlas_state.jev.json','ATLAS_JEV_V3',4500),'broad':('atlas-market-shadow','latest.json','ATLAS_SHADOW_V2',7200),'radar':('atlas-market-radar','latest.json','ATLAS_FAST_RADAR_V1',1200),'news':('atlas-news-feed','latest.json','ATLAS_NEWS_INTELLIGENCE_V1',7200)}
BASE='https://raw.githubusercontent.com/farham2021/atlas-terminal/'
def load_feed(name,now):
    branch,file,schema,ttl=FEEDS[name]
    return unpack(get(BASE+branch+'/'+file,{}),schema,now,ttl)

def fetch_bars(symbol,tf,market,venue,now):
    if not re.fullmatch(r'[A-Z0-9]{2,20}',symbol) or tf not in TF or market not in ('SPOT','PERPETUAL'):raise ValueError('INPUT')
    if venue=='OKX':
        inst=symbol+'-USDT'+('-SWAP' if market=='PERPETUAL' else '');bar={'15M':'15m','1H':'1H','4H':'4H','1D':'1Dutc','1W':'1Wutc','1M':'1Mutc'}[tf]
        j=get('https://www.okx.com/api/v5/market/candles',{'instId':inst,'bar':bar,'limit':300})
        if j.get('code')!='0':raise ValueError('PROVIDER')
        raw=[[int(r[0]),*[float(x) for x in r[1:6]]] for r in j.get('data',[]) if len(r)>=9 and str(r[8])=='1']
        # OKX volume is base for spot; swap volCcy is base currency volume (index 6).
        if market=='PERPETUAL':raw=[[int(r[0]),*[float(x) for x in r[1:5]],float(r[6])] for r in j.get('data',[]) if len(r)>=9 and str(r[8])=='1']
    else:
        if tf=='1M':raise ValueError('CALENDAR_MONTH_UNSUPPORTED_BY_GATE_ADAPTER')
        inst=symbol+'_USDT';interval={'15M':'15m','1H':'1h','4H':'4h','1D':'1d','1W':'7d'}[tf]
        if market=='PERPETUAL':
            meta=get('https://api.gateio.ws/api/v4/futures/usdt/contracts/'+inst,{})
            if meta.get('name')!=inst or meta.get('type')!='direct' or meta.get('in_delisting') is not False:raise ValueError('INSTRUMENT')
            rows=get('https://api.gateio.ws/api/v4/futures/usdt/candlesticks',{'contract':inst,'interval':interval,'limit':260})
            mult=number(meta.get('quanto_multiplier'))
            if not positive(mult):raise ValueError('MULTIPLIER')
            raw=[[int(r['t'])*1000,float(r['o']),float(r['h']),float(r['l']),float(r['c']),float(r['v'])*mult] for r in rows]
        else:
            rows=get('https://api.gateio.ws/api/v4/spot/candlesticks',{'currency_pair':inst,'interval':interval,'limit':260})
            raw=[[int(r[0])*1000,float(r[5]),float(r[3]),float(r[4]),float(r[2]),float(r[6])] for r in rows if len(r)>=8 and str(r[7]).lower()=='true']
    result=technical(raw,tf,now,venue+'_'+market,inst)
    audit=reconcile_indicators(raw,tf,now,result,freeze=symbol=='BTC' and market=='PERPETUAL' and tf in ('1H','4H','1D'))
    result['indicator_audit']=audit
    if market == 'PERPETUAL' and tf in jev_reconciliation.INTERVALS:
        result['_jev_anchor'] = jev_reconciliation.anchor(raw,result,tf,now)
    if audit['status']!='PASS':result.update(status='INDICATOR_RECONCILIATION_FAILED',reason='Independent numeric comparison failed; no replacement indicator values')
    return result

def mtf_one(symbol,market,now):
    out={}
    for tf in TF:
        attempts={};result=None
        for venue in ('OKX','GATE'):
            try:result=fetch_bars(symbol,tf,market,venue,now);break
            except Exception as e:attempts[venue]=type(e).__name__+':'+str(e)[:100]
        out[tf]=dict(result,attempts=attempts) if result else {'status':'UNAVAILABLE','timeframe':tf,'attempts':attempts,'reason':'No verified current contiguous closed history; no fallback to another timeframe'}
    return {'symbol':symbol,'market':market,'timeframes':out}

def meme_radar(broad,dex):
    rows=[];benchmark=next((r.get('technical',{}).get('change_pct') for r in broad.get('rows',[]) if r.get('symbol')=='BTC'),None)
    for r in broad.get('rows',[]):
        if r.get('status')!='OBSERVED':continue
        t=r.get('technical') or {};micro=r.get('microstructure') or {};vol=t.get('rvol_quote');change=t.get('change_pct');flow=micro.get('trade_flow') or {};book=micro.get('book') or {}
        signals=[]
        if number(vol) is not None and vol>=2:signals.append('UNUSUAL_VOLUME')
        if number(change) is not None and change<=-3:signals.append('OBSERVED_DOWNSIDE_MOVE')
        if number(change) is not None and change>=3:signals.append('OBSERVED_UPSIDE_MOVE')
        rows.append({'symbol':r['symbol'],'asset_id':r.get('id'),'venue':r.get('venue'),'relative_volume':vol,'relative_strength_vs_btc_1h':change-benchmark if number(change) is not None and number(benchmark) is not None else None,'signals':signals,'liquidity':book if book.get('status')=='OK' else None,'whale_flow':flow if flow.get('status')=='OK' else None,'holder_concentration':None,'manipulation_risk':'UNRESOLVED_WITHOUT_HOLDER_AND_LP_LOCK_EVIDENCE','meme_classification':'UNVERIFIED','news_linkage':'REQUIRES_CONTRACT_IDENTITY','action':'WATCH','execution_authorized':False})
    # DEX pool identity is chain + address, never ticker matching.
    pools=[]
    for x in dex.get('data',[])[:20]:
        a=x.get('attributes') or {};pools.append({'pool_id':x.get('id'),'address':a.get('address'),'name':a.get('name'),'liquidity_usd':number(a.get('reserve_in_usd')),'volume_24h_usd':number((a.get('volume_usd') or {}).get('h24')),'change_24h_pct':number((a.get('price_change_percentage') or {}).get('h24')),'holder_concentration':None,'whale_flow':None,'lp_lock':None,'risk':'UNVERIFIED_HOLDER_AND_CONTRACT_RISK','action':'WATCH_ONLY'})
    return {'assets':rows,'dex_pools':pools,'scope':'Altcoin observations plus separately identified DEX pools; not all tokens are verified meme coins','execution_authorized':False}

def economic_events(market,now):
    # Kalshi resolution is a contract expiry, not a confirmed economic release time.
    out=[]
    for e in market.get('macro',{}).get('events',[]):
        hours=number(e.get('hours_to_close'))
        if hours is None or hours<0:continue
        out.append({'title':e.get('title'),'event_at':(now+dt.timedelta(hours=hours)).isoformat(),'kind':'PREDICTION_CONTRACT_EXPIRY_NOT_ECONOMIC_RELEASE','source':'Kalshi','scheduled':True})
    try:
        req=urllib.request.Request('https://www.bls.gov/schedule/news_release/current_month.ics',headers={'User-Agent':'ATLAS public research calendar/1.0'})
        with urllib.request.urlopen(req,timeout=10) as r:raw=r.read(500000).decode()
        from zoneinfo import ZoneInfo
        for block in raw.split('BEGIN:VEVENT')[1:]:
            title=re.search(r'(?:^|\n)SUMMARY:(.+)',block);start=re.search(r'(?:^|\n)DTSTART(?:;TZID=([^:\r\n]+))?:(\d{8}T\d{6}Z?)',block)
            if not title or not start:continue
            v=start[2];t=dt.datetime.strptime(v.rstrip('Z'),'%Y%m%dT%H%M%S').replace(tzinfo=UTC if v.endswith('Z') else ZoneInfo(start[1] or 'America/New_York')).astimezone(UTC)
            if now<=t<=now+dt.timedelta(days=45):out.append({'title':title[1].strip(),'event_at':t.isoformat(),'kind':'OFFICIAL_ECONOMIC_RELEASE','source':'BLS','source_url':'https://www.bls.gov/schedule/','scheduled':True})
    except Exception:pass
    return {'events':sorted(out,key=lambda r:r['event_at']),'missing_calendars':['FED meeting schedule not parsed','ECB calendar not parsed','Iran releases not verified'],'note':'No guessed high-impact timestamps; contract expiry kept distinct from release.'}

def run(now,prior=None,selection=None):
    prior=prior or {};feeds={};health={};transport={}
    previous_transport=prior.get("transport",{})
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        futures={pool.submit(acquire,*FEEDS[k],now,get,previous_transport.get(k)):k for k in FEEDS}
        for f in concurrent.futures.as_completed(futures):
            k=futures[f]
            try:
                payload,transport[k]=f.result();feeds[k]=payload or {};health[k]=source_health(payload,transport[k],now,FEEDS[k][3])
            except Exception as e:feeds[k]={};health[k]={'status':'UNAVAILABLE','reason':str(e)[:100]}
    # Preserve all 25 existing agents; collect permitted sources with source-specific failure states.
    try:
        from atlas_news_agent import run as collect_news
        feeds['news']=collect_news(now);health['news']={'status':'VERIFIED','at':feeds['news']['generated_at']}
    except Exception as e:health['news_collection']={'status':'UNAVAILABLE','reason':type(e).__name__}
    market=feeds['market'];rank_rows=[];spot={};perps={};references=[];dex={}
    def collect(name,fn):
        try:return name,fn(),None
        except Exception as e:return name,None,type(e).__name__+':'+str(e)[:100]
    calls={'eligibility':lambda:collect_eligibility(prior.get('category_evidence'),now,cg_market_rows),'ranking':lambda:cg_market_rows({'vs_currency':'usd','order':'market_cap_desc','per_page':250,'page':1,'sparkline':'false','price_change_percentage':'24h'}),'spot_catalog':lambda:get('https://api.gateio.ws/api/v4/spot/currency_pairs',{}),'perp_catalog':lambda:get('https://api.gateio.ws/api/v4/futures/usdt/contracts',{}),'fx_reference':lambda:get('https://api.frankfurter.dev/v2/rates',{'base':'USD','quotes':'EUR,AED,TRY','expand':'providers'}),'dex':lambda:get('https://api.geckoterminal.com/api/v2/networks/trending_pools',{})}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results=list(pool.map(lambda kv:collect(*kv),calls.items()))
    data={}
    for name,value,error in results:
        data[name]=value;health[name]={'status':'AVAILABLE' if error is None else 'UNAVAILABLE','reason':error}
    rank_rows=data.get('ranking') or [];spot={r['id']:r for r in data.get('spot_catalog') or []};perps={r['name']:r for r in data.get('perp_catalog') or []};references=data.get('fx_reference') or [];dex=data.get('dex') or {}
    if not rank_rows:
        # Preserve identities/ranks with original clocks; do not renew stale quote timestamps.
        rank_rows=[{'id':r['id'],'symbol':r['symbol'],'name':r['name'],'market_cap_rank':r['global_rank'],'current_price':r.get('last_price_usd'),'last_updated':r.get('price_at')} for r in prior.get('universe',{}).get('global_top50',[])]
    category_evidence=data.get('eligibility') or {}
    health['eligibility']={'status':category_evidence.get('status','UNAVAILABLE'),'reason':category_evidence.get('errors')}
    selected=selection or ['BTC','ETH','SOL','DOGE','XRP','BNB']
    selected=list(dict.fromkeys(s for s in selected if re.fullmatch(r'[A-Z0-9]{2,20}',s)))[:12]
    # Bounded collection; all requested TF are reported, even when unavailable.
    with concurrent.futures.ThreadPoolExecutor(4) as pool:mtf=list(pool.map(lambda item:mtf_one(*item,now),[(s,m) for s in selected for m in ('SPOT','PERPETUAL')]))
    corr=correlations({r['symbol']:r['timeframes']['1H'] for r in mtf if r['market']=='PERPETUAL'})
    try:replay_provenance=json.loads((pathlib.Path(__file__).resolve().parents[2]/'ops/v7-replay-provenance.json').read_text())
    except (OSError,ValueError):replay_provenance={}
    replay_audit=collect_replay_audit(prior.get('forward') or {},prior.get('replay_audit'),replay_provenance,dt.datetime.now(UTC),get)
    recovered_fx,fx_recovery=recover_fx((market.get('iran') or {}).get('fx',[]),prior.get('fx'),references,dt.datetime.now(UTC),get,prior.get('fx_recovery'))
    decision_now=dt.datetime.now(UTC)
    try:
        market,transport['market']=acquire(*FEEDS['market'],decision_now,get,transport.get('market'))
        market=market or {}
    except Exception:market={}
    market,transport['market']=confirm_hour_rollover(market,transport.get('market') or previous_transport.get('market'),dt.datetime.now(UTC))
    decision_now=dt.datetime.now(UTC)
    feeds['market']=market
    jev_audit=jev_reconciliation.assess_inputs(market,mtf,decision_now)
    diagnostics=jev_reconciliation.checked_decisions(market,jev_audit,decision_now)
    journal=advance(prior.get('forward'),market,diagnostics,decision_now)
    replay_audit=bind_journal(replay_audit,journal,replay_provenance,decision_now)
    # Funding is read-only and uses the frozen decision cutoff, including any exit this cycle.
    funding_history=collect_funding(journal,prior.get('funding_history'),replay_provenance,decision_now,get)
    from atlas.v61.news import translate_events
    translated,translation_cache=translate_events(feeds['news'].get('events',[]),prior.get('translation_cache'),now)
    iran=market.get('iran') or {};scores=[iran_score(x,now) for x in iran.get('items',[])]
    learning=walk_forward([])  # Actual samples enter only after closed, costed, chronologically labeled evidence exists.
    samples=[]
    for r in journal['records']:
        if r['status']=='CLOSED':
            risk=r['qty']*abs(r['entry']-r['initial_sl'])
            if risk>0:samples.append({'id':r['id'],'decision_at':r['entered_at'],'label_end':r['closed_at'],'net_r':r['realized_pnl']/risk,'cost_r':r['costs']/risk,'kind':'FORWARD_PAPER'})
    learning=walk_forward(samples,as_of=decision_now)
    # Finish the blocking calendar request before rechecking radar and sealing UTC clocks.
    calendar_events=economic_events(market,now)
    feeds['radar'],transport['radar']=radar_refresh.recheck(feeds.get('radar'),transport.get('radar'),dt.datetime.now(UTC))
    completed=dt.datetime.now(UTC)
    category_evidence['status']='VERIFIED' if valid_groups(category_evidence,completed) else 'UNAVAILABLE'
    health['eligibility']['status']=category_evidence['status']
    jev_audit=jev_reconciliation.assess_inputs(market,mtf,completed)
    diagnostics=jev_reconciliation.checked_decisions(market,jev_audit,completed)
    u=universe(rank_rows,spot,perps,diagnostics,completed,category_evidence)
    fx=combine_fx(iran.get('fx',[]),recovered_fx['rows'],references,completed)
    fx_recovery['publication_effective']=fx['effective'];fx_recovery['publication_evaluated_at']=completed.isoformat()
    valid_fx=[r for r in fx['rows'] if r.get('covers') in FX_REQUIRED and r.get('data_class') in ('OBSERVED','COMPUTED')]
    health['fx_recovery']={'status':'VERIFIED' if fx['effective']==10 else 'UNAVAILABLE','at':min((r['captured_at'] for r in valid_fx),key=stamp,default=None),'sla_seconds':7200,'source':'Independent permitted FX evidence; original row clocks','last_success_at':fx_recovery.get('last_provider_success_at'),'recovery_seconds':fx_recovery.get('recovery_seconds'),'reason':None if fx['effective']==10 else 'EFFECTIVE_FX_INCOMPLETE'}
    scores=[iran_score(x,completed) for x in iran.get('items',[])]
    ranked=[{'market':'CRYPTO_PERPETUAL','symbol':d['symbol'],'state':d['state'],'score':d['readiness_score'],'score_type':d['score_type'],'reasons':d['reasons']} for d in diagnostics]+[{'market':'IRAN','symbol':r['symbol'],'state':r['state'],'score':r['score'],'score_type':r['score_type'],'reasons':r['missing']} for r in scores]
    ranked.sort(key=lambda r:-(r['score'] if r['score'] is not None else -1))
    for key in FEEDS:
        if key in transport:health[key]=source_health(feeds.get(key),transport[key],completed,FEEDS[key][3])
    if feeds.get('news',{}).get('generated_at')!=transport.get('news',{}).get('last_payload_at'):
        health['news']=source_health(feeds.get('news'),{'last_success_at':feeds.get('news',{}).get('generated_at'),'last_source':'EXISTING_PUBLIC_NEWS_AGENTS'},completed,FEEDS['news'][3])
    result={'component_health':components(market,completed,translated),'reliability_version':'v7-transport-1','transport':transport,'schema':SCHEMA,'generated_at':completed.isoformat(),'collection_started_at':now.isoformat(),'version':'6.1','mode':'RESEARCH_AND_FORWARD_PAPER_ONLY','execution_authorized':False,'policy':POLICY,'health':health,'universe':u,'fx':fx,'diagnostics':diagnostics,'mtf':mtf,'correlation':corr,'regime':feeds['broad'].get('regime') or {'label':'UNAVAILABLE'},'meme_alt_radar':meme_radar(feeds['broad'],dex),'iran_scores':scores,'opportunity_ranking':ranked[:50],'news':translated,'news_source_health':feeds['news'].get('health') or {},'x':'DEFERRED','translation_cache':translation_cache,'forward':journal,'evidence_planes':{'forward':{'mode':'FORWARD_PAPER','started_at':journal['started_at'],'records':len(journal['records'])},'backtest':market.get('oos_baseline') or {'status':'UNAVAILABLE'},'shadow':{'branch':'atlas-market-shadow','mode':'READ_ONLY','evaluation':feeds['broad'].get('evaluation'),'generated_at':feeds['broad'].get('generated_at')},'independent_labs':{'mode':'READ_ONLY','imported':[],'reason':'No unverified provenance imported; independent repositories are never mutated.'}},'learning':learning,'competition_lab':{'environment':'ISOLATED_RESEARCH','production_parameters_changed':False,'strategies':[{'name':'EMA trend + RSI pullback','status':'CANONICAL_OBSERVED','evidence':'JEV'},{'name':'Breakout + flow + depth','status':'SHADOW_ONLY','evidence':'atlas-market-radar'},{'name':'Adaptive risk weights','status':learning['status'],'evidence':learning['parameter_version']}],'ranking_basis':'No cross-plane performance aggregation; insufficient OOS remains unranked'},'economic_calendar':calendar_events,'wait_root_causes':{'confirmed_signal_contract':'Legacy signal list requires CONFIRMED lifecycle and calibrated confidence; JEV emits RESEARCH_ONLY and confidence=null. This intentionally cannot produce confirmed production signals.','venue_safety':'Gate-only fallback may be OBSERVATION_ONLY until venue-specific setup and OOS evidence are established.','daily_history':'220 contiguous daily bars required unchanged.','closed_bar_clock':'Snapshot recency does not guarantee current 1H/4H closed bars.'},'delivery':prior.get('delivery') or {'channels':{}},'source_selector_version':'v61-sources-1'}

    result['near_entry']=near_entries(result,completed)
    result['jev_reconciliation']=jev_audit
    for frame in mtf:
        for values in frame['timeframes'].values():
            values.pop('_jev_anchor',None)
        frame['derivatives']=observed_derivatives(market,frame['symbol'],frame['market'],completed)
    result['fast_radar']=radar_refresh.report(feeds['radar'],transport['radar'],completed)
    result['category_evidence']=category_evidence
    result['replay_audit']=replay_audit
    result['fx_recovery']=fx_recovery
    result['funding_history']=funding_history
    numeric_audits=[{'symbol':r['symbol'],'market':r['market'],'timeframe':tf,'status':x['indicator_audit']['status'],'input_sha256':x['indicator_audit']['input_sha256'],'frozen_input_available':x['indicator_audit']['frozen_input_available']} for r in mtf for tf,x in r['timeframes'].items() if x.get('indicator_audit')]
    result['indicator_reconciliation']={'status':'MISMATCH' if any(r['status']!='PASS' for r in numeric_audits) else 'PASS_FOR_OBSERVED_CRYPTO_INPUTS' if numeric_audits else 'UNAVAILABLE','audited':len(numeric_audits),'matched':sum(r['status']=='PASS' for r in numeric_audits),'frozen_inputs':sum(r['frozen_input_available'] for r in numeric_audits),'rows':numeric_audits,'scope':'Numeric reconciliation of available V6.1 crypto spot/perpetual candle calculations only; not canonical JEV/vendor equivalence, structural hypotheses, market data authenticity or statistical validation. Iran, US and metals without imported OHLC remain outside this audit.'}
    result['component_health']['iran_fx']=components({'iran':{'fx':fx['rows']}},completed)['iran_fx']
    try:manifest=json.loads((pathlib.Path(__file__).resolve().parents[2]/'ops/v7-acceptance.json').read_text())
    except (OSError,ValueError):manifest={}
    result['service_observations']=record_service_observation(prior.get('service_observations'),result,completed)
    result['mission_acceptance']=assess(result,manifest,completed)
    return result

def peak_rss_kib():
    """Peak RSS of this process. Only report where ru_maxrss has known KiB units."""
    if sys.platform == 'linux':
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        except (ImportError, AttributeError, OSError):
            pass
    return None

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--previous');parser.add_argument('--output',required=True);parser.add_argument('--symbols',default='BTC,ETH,SOL,DOGE,XRP,BNB');args=parser.parse_args();prior={}
    started=time.perf_counter_ns()
    cpu_start=time.process_time_ns()
    now=dt.datetime.now(UTC)
    if args.previous is not None:
        # A failed read of a durable journal must never look like a first run.
        previous=pathlib.Path(args.previous)
        prior=read_parent(previous,now)
        prior['service_observations']=service_parent(prior,previous.parent,now)
    p=run(now,prior,args.symbols.split(','))
    output=pathlib.Path(args.output)
    envelope_bytes=output.write_bytes(canonical(envelope(p)).encode('utf8'))
    service_bytes=0
    if p['service_observations'].get('status')=='RECORDING':
        service_bytes=output.with_name('service-observations.json').write_bytes(canonical(p['service_observations']).encode('utf8'))
    # Local CI measurements only. Delivery, provider quotas and billing are outside this scope.
    usage={'scope':'BEFORE_DELIVERY','wall_ms':(time.perf_counter_ns()-started)//1_000_000,
           'cpu_ms':(time.process_time_ns()-cpu_start)//1_000_000,'process_peak_rss_kib':peak_rss_kib(),
           'envelope_bytes':envelope_bytes,'service_bytes':service_bytes}
    print(canonical({'status':'COLLECTED','collector_usage':usage,'generated_at':p['generated_at'],'health':p['health'],'global_top50':len(p['universe']['global_top50']),'fx_effective':p['fx']['effective'],'forward_records':len(p['forward']['records']),'mtf_ok':sum(x['status']=='OK' for r in p['mtf'] for x in r['timeframes'].values()),'production_parameters_changed':False}))
if __name__=='__main__':main()
