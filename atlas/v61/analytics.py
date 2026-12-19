"""ATLAS V6.1 deterministic research analytics. Never routes orders or edits production parameters."""
from __future__ import annotations
import calendar, datetime as dt, hashlib, json, math, statistics as st
from collections import defaultdict
UTC=dt.timezone.utc
POLICY={'version':'v6.1-policy-1','daily_min_bars':220,'rr_min':2.,'risk_fraction':.015,'portfolio_risk_fraction':.045,'leverage_max':3,'roundtrip_bps':18,'production_parameter_changes':False}
TF={'15M':900,'1H':3600,'4H':14400,'1D':86400,'1W':604800,'1M':None}
VENUES={'OKX_SWAP','BYBIT_LINEAR','GATE_USDT','BINANCE_FAPI'}
def number(x):
    if isinstance(x,bool):return None
    try:v=float(x);return v if math.isfinite(v) else None
    except (ValueError,TypeError,OverflowError):return None
def positive(x):return number(x) is not None and number(x)>0
def stamp(x):
    try:
        t=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
        return t.astimezone(UTC) if t.tzinfo else None
    except (ValueError,TypeError,AttributeError):return None
def recent(t,now,seconds):
    value=stamp(t);return value is not None and 0<=(now-value).total_seconds()<=seconds
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def envelope(x):
    p=canonical(x);return {'schema':x['schema'],'payload':p,'sha256':hashlib.sha256(p.encode()).hexdigest()}
def unpack(e,schema,now=None,ttl=None,previous=None):
    if not isinstance(e,dict) or e.get('schema')!=schema or not isinstance(e.get('payload'),str) or len(e['payload'])>15_000_000:raise ValueError('ENVELOPE')
    if hashlib.sha256(e['payload'].encode()).hexdigest()!=e.get('sha256'):raise ValueError('HASH')
    p=json.loads(e['payload'])
    if p.get('schema')!=schema:raise ValueError('SCHEMA')
    if now and ttl is not None and not recent(p.get('generated_at') or p.get('ts_utc'),now,ttl):raise ValueError('STALE')
    if previous and stamp(p.get('generated_at') or p.get('ts_utc'))<stamp(previous.get('generated_at') or previous.get('ts_utc')):raise ValueError('ROLLBACK')
    return p

def boundary(now,tf):
    now=now.astimezone(UTC)
    if tf=='1M':return now.replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    if tf=='1W':return (now-dt.timedelta(days=now.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
    return dt.datetime.fromtimestamp(int(now.timestamp())//TF[tf]*TF[tf],UTC)
def next_bar(t,tf):
    if tf=='1M':return t.replace(year=t.year+(t.month==12),month=t.month%12+1)
    return t+dt.timedelta(seconds=TF[tf])
def validate_bars(raw,tf,now):
    rows={}
    for r in raw:
        if len(r)!=6:raise ValueError('BAR_SHAPE')
        t=dt.datetime.fromtimestamp(r[0]/1000,UTC);o,h,l,c,v=map(number,r[1:])
        if any(x is None for x in (o,h,l,c,v)) or not 0<l<=min(o,c)<=max(o,c)<=h or v<0 or t!=boundary(t,tf):raise ValueError('BAR_VALUES')
        if next_bar(t,tf)>boundary(now,tf):continue
        if r[0] in rows and rows[r[0]]!=list(r):raise ValueError('CONFLICTING_BAR')
        rows[r[0]]=list(r)
    a=sorted(rows.values())
    if len(a)<35:raise ValueError('SHORT_HISTORY')
    if next_bar(dt.datetime.fromtimestamp(a[-1][0]/1000,UTC),tf)!=boundary(now,tf):raise ValueError('MISSING_LATEST_CLOSED_BAR')
    if any(next_bar(dt.datetime.fromtimestamp(x[0]/1000,UTC),tf).timestamp()*1000!=y[0] for x,y in zip(a,a[1:])):raise ValueError('GAP')
    return a

def ema(values,n):
    if len(values)<n:return None
    a=st.mean(values[:n])
    for v in values[n:]:a+=(v-a)*2/(n+1)
    return a
def ema_series(values,n):
    a=values[0];out=[a]
    for v in values[1:]:a+=(v-a)*2/(n+1);out.append(a)
    return out

def technical(raw,tf,now,venue,instrument):
    a=validate_bars(raw,tf,now);c=[r[4] for r in a];p=c[-1]
    tr=[max(b[2]-b[3],abs(b[2]-x[4]),abs(b[3]-x[4])) for x,b in zip(a,a[1:])]
    gains=[max(0,y-x) for x,y in zip(c,c[1:])];losses=[max(0,x-y) for x,y in zip(c,c[1:])]
    def wilder(v):
        x=st.mean(v[:14])
        for y in v[14:]:x=(13*x+y)/14
        return x
    g,l,atr=wilder(gains),wilder(losses),wilder(tr)
    rsi=50 if g==l==0 else 100 if l==0 else 100-100/(1+g/l)
    macd=[x-y for x,y in zip(ema_series(c,12),ema_series(c,26))];signal=ema_series(macd,9)[-1]
    highs=[(i,r[2]) for i,r in enumerate(a[2:-2],2) if r[2]>max(x[2] for x in a[i-2:i]) and r[2]>=max(x[2] for x in a[i+1:i+3])]
    lows=[(i,r[3]) for i,r in enumerate(a[2:-2],2) if r[3]<min(x[3] for x in a[i-2:i]) and r[3]<=min(x[3] for x in a[i+1:i+3])]
    structural='UNKNOWN'
    if len(highs)>=2 and len(lows)>=2:
        structural='UP' if highs[-1][1]>highs[-2][1] and lows[-1][1]>lows[-2][1] else 'DOWN' if highs[-1][1]<highs[-2][1] and lows[-1][1]<lows[-2][1] else 'RANGE'
    break_up=bool(highs and c[-2]<=highs[-1][1]<p);break_down=bool(lows and c[-2]>=lows[-1][1]>p)
    bos='UP' if break_up and structural=='UP' else 'DOWN' if break_down and structural=='DOWN' else None
    choch='UP' if break_up and structural=='DOWN' else 'DOWN' if break_down and structural=='UP' else None
    levels=sorted(set([v for _,v in highs[-12:]]+[v for _,v in lows[-12:]]))
    support=max((v for v in levels if v<p),default=None);resistance=min((v for v in levels if v>p),default=None)
    gaps=[];inversions=[]
    for i in range(max(2,len(a)-45),len(a)):
        side='UP' if a[i][3]>a[i-2][2] else 'DOWN' if a[i][2]<a[i-2][3] else None
        if not side:continue
        lower,upper=(a[i-2][2],a[i][3]) if side=='UP' else (a[i][2],a[i-2][3])
        following=a[i+1:];broken=any(r[4]<lower if side=='UP' else r[4]>upper for r in following)
        zone={'direction':side,'lower':lower,'upper':upper,'formed_at':next_bar(dt.datetime.fromtimestamp(a[i][0]/1000,UTC),tf).isoformat()}
        if broken:inversions.append({**zone,'direction':'DOWN' if side=='UP' else 'UP','basis':'closed-through original FVG; research hypothesis'})
        elif not any(r[3]<=lower if side=='UP' else r[2]>=upper for r in following):gaps.append(zone)
    # Rolling typical-price VWAP, explicitly separate from exchange tick VWAP.
    day=boundary(now,'1D').timestamp()*1000
    window=[r for r in a if r[0]>=day] if tf in ('15M','1H','4H') else a[-20:]
    if not window:window=a[-min(24,len(a)):]
    # Input volume is base quantity, not quote turnover.
    volume=sum(r[5] for r in window);vwap=sum((r[2]+r[3]+r[4])/3*r[5] for r in window)/volume if volume>0 else None
    avgvol=st.mean(r[5] for r in a[-21:-1]);rvol=a[-1][5]/avgvol if avgvol>0 else None
    ma50=ema(c,50);ma200=ema(c,200) if len(c)>=220 else None
    trend='UP' if ma50 is not None and p>ma50 else 'DOWN' if ma50 is not None and p<ma50 else 'UNKNOWN'
    regime='HIGH_VOLATILITY' if atr/p>.05 else 'TREND_'+trend if trend in ('UP','DOWN') and abs(p-ma50)>atr else 'RANGE_OR_TRANSITION'
    def scenario(side):
        trigger=resistance if side=='LONG' else support
        if trigger is None or atr<=0:return None
        d=1 if side=='LONG' else -1
        return {'side':side,'trigger':trigger,'invalidation':trigger-d*1.5*atr,'target1':trigger+d*3*atr,'target2':trigger+d*4.5*atr,'status':'CONDITIONAL_RESEARCH_ONLY','execution_authorized':False}
    equal_highs=[v for _,v in highs[-8:] if sum(abs(v-x)<=atr*.1 for _,x in highs[-8:])>=2] if atr else []
    return {'status':'OK','source':venue,'instrument':instrument,'timeframe':tf,'bars':len(a),'closed_at':boundary(now,tf).isoformat(),'price':p,'trend':trend,'structure':structural,'bos':bos,'choch':choch,'support':support,'resistance':resistance,'ema50':ma50,'ema200':ma200,'rsi14':rsi,'macd':macd[-1],'macd_signal':signal,'macd_histogram':macd[-1]-signal,'atr14':atr,'vwap':vwap,'vwap_basis':'base-volume typical-price; UTC session when available, otherwise bounded rolling window','relative_volume':rvol,'fvg':gaps[-5:],'ifvg':inversions[-5:],'liquidity':{'buy_side':highs[-1][1] if highs else None,'sell_side':lows[-1][1] if lows else None,'equal_highs':equal_highs,'basis':'confirmed swing proxies; not actual resting orders'},'regime':regime,'bullish':scenario('LONG'),'bearish':scenario('SHORT'),'daily_gate':tf!='1D' or len(a)>=220,'returns':[[a[i][0],math.log(c[i]/c[i-1])] for i in range(max(1,len(a)-90),len(a))]}

def gate(asset,snapshot,now):
    a=asset;s=snapshot;tf=a.get('timeframes') or {};d=tf.get('1d') or {};h=tf.get('1h') or {};four=tf.get('4h') or {};checks={}
    checks['snapshot_fresh']=s.get('schema')=='ATLAS_JEV_V3' and s.get('status') in ('OK','PARTIAL') and recent(s.get('ts_utc'),now,4500)
    checks['canonical_research']=a.get('source') in VENUES and a.get('research_mode')=='RESEARCH_ONLY' and a.get('paper_only') is True
    checks['side']=a.get('side') in ('LONG','SHORT')
    checks['daily_220']=d.get('status')=='OK' and d.get('bars',0)>=220 and d.get('ema_period')==200 and d.get('source')==a.get('source') and recent(d.get('closed_at'),now,86400)
    checks['current_4h']=four.get('status')=='OK' and four.get('source')==a.get('source') and stamp(four.get('closed_at'))==boundary(now,'4H') and stamp(a.get('candle_closed_at'))==boundary(now,'4H')
    checks['current_1h']=h.get('status')=='OK' and h.get('source')==a.get('source') and stamp(h.get('closed_at'))==boundary(now,'1H') and positive(h.get('price'))
    checks['alignment']=a.get('mtf_aligned') is True
    vals=[number(a.get(k)) for k in ('entry','sl','tp1','tp2')]
    valid=all(v is not None and v>0 for v in vals);rr=None;netrr=None
    if valid:
        e,sl,t1,t2=vals;valid=sl<e<t1<t2 if a.get('side')=='LONG' else t2<t1<e<sl if a.get('side')=='SHORT' else False
        if valid:
            risk=abs(e-sl);cost=(e+t2)*POLICY['roundtrip_bps']/20000;rr=abs(t2-e)/risk;netrr=(abs(t2-e)-cost)/(risk+(e+sl)*POLICY['roundtrip_bps']/20000)
    checks['geometry']=valid;checks['rr_gross']=rr is not None and rr>=2;checks['rr_after_cost']=netrr is not None and netrr>=2
    price=number(h.get('price'));entry=number(a.get('entry'));distance=100*abs(price/entry-1) if positive(price) and positive(entry) else None
    checks['entry_distance']=distance is not None and distance<=.25
    reasons=[k for k,v in checks.items() if not v]
    from atlas.v61.explain import explain
    return {**explain(a,checks),'symbol':a.get('symbol'),'source':a.get('source'),'state':'REVIEW' if not reasons else 'WAIT','checks':checks,'reasons':reasons,'remaining':reasons,'readiness_score':round(100*sum(checks.values())/len(checks),1),'score_type':'GATE_COMPLETION_NOT_PROBABILITY','entry_distance_pct':distance,'rr_gross':rr,'rr_net_scenario':netrr,'execution_authorized':False,'production_signal':'UNCONFIRMED_RESEARCH_ONLY'}

def universe(rows,spot,perps,diagnostics,now,category_evidence=None):
    catalog=[];seen=set();ranks=set();symbols=defaultdict(list)
    eligible=[x for x in rows if isinstance(x,dict) and type(x.get('market_cap_rank')) is int and 1<=x['market_cap_rank']<=250 and isinstance(x.get('id'),str) and x['id']]
    ids=defaultdict(list);rank_ids=defaultdict(set)
    for x in eligible:
        ids[x['id']].append(x);rank_ids[x['market_cap_rank']].add(x['id'])
    conflicts={ident for ident,items in ids.items() if any(item!=items[0] for item in items)}
    bad_ranks={rank for rank,idents in rank_ids.items() if len(idents)>1}
    for x in eligible:
        if x['id'] in conflicts or x['market_cap_rank'] in bad_ranks:continue
        rank=x.get('market_cap_rank');ident=x.get('id');symbol=str(x.get('symbol','')).upper()
        if type(rank)!=int or not 1<=rank<=250 or not isinstance(ident,str) or not ident or ident in seen or rank in ranks:continue
        seen.add(ident);ranks.add(rank);symbols[symbol].append(ident)
        price=number(x.get('current_price'));at=x.get('last_updated');fresh=positive(price) and recent(at,now,3600)
        catalog.append({'id':ident,'symbol':symbol,'global_rank':rank,'name':x.get('name',symbol),'price_usd':price if fresh else None,'last_price_usd':price,'price_at':at,'price_status':'INVALID' if not positive(price) or not stamp(at) else 'OBSERVED' if fresh else 'STALE','volume_24h_usd':number(x.get('total_volume')),'change_24h_pct':number(x.get('price_change_percentage_24h')),'categories':x.get('categories') or []})
    catalog.sort(key=lambda x:x['global_rank']);tradable=[];perpetual=[]
    from atlas.v61.eligibility import evaluate,valid_groups
    eligibility=evaluate(catalog,category_evidence,now)
    for r in catalog:
        sym=r['symbol'];ident=sym+'_USDT';collision=len(symbols[sym])!=1
        if not collision and eligibility[r['id']]['status']=='CATEGORY_FILTER_PASSED' and r['price_status']=='OBSERVED' and spot.get(ident,{}).get('trade_status')=='tradable':tradable.append({**r,'instrument':ident,'venue':'GATE_SPOT','identity':'EXACT_TICKER_ONLY_NOT_CONTRACT_ADDRESS','eligibility':eligibility[r['id']]})
        p=perps.get(ident,{})
        if not collision and r['price_status']=='OBSERVED' and p.get('type')=='direct' and p.get('in_delisting') is False and p.get('status')=='trading' and p.get('contract_type') not in ('metals','stocks','indices','forex'):perpetual.append({**r,'instrument':ident,'venue':'GATE_USDT','identity':'EXACT_TICKER_ONLY_NOT_CONTRACT_ADDRESS'})
    bysymbol={r['symbol']:r for r in catalog if len(symbols[r['symbol']])==1}
    opportunities=[{**bysymbol[d['symbol']],'diagnostics':d} for d in diagnostics if d['state']=='REVIEW' and d['symbol'] in bysymbol and bysymbol[d['symbol']]['price_status']=='OBSERVED']
    opportunities.sort(key=lambda r:(-r['diagnostics']['readiness_score'],r['global_rank']))
    global50=[r for r in catalog if r['global_rank']<=50]
    return {'global_top50':global50,'tradable_top50':tradable[:50],'perpetual_top50':perpetual[:50],'opportunity_top50':opportunities[:50],'missing_global_ranks':sorted(set(range(1,51))-{r['global_rank'] for r in global50}),'fresh_global_prices':sum(r['price_status']=='OBSERVED' for r in global50),'ranking_source':'CoinGecko','quarantined_ids':sorted(conflicts),'quarantined_ranks':sorted(bad_ranks),'evaluated_at':now.isoformat(),'requested_each':50,'observed_catalog':len(catalog),'category_filter_status':'VERIFIED' if valid_groups(category_evidence,now) else 'UNAVAILABLE','category_decisions':[{'id':r['id'],'symbol':r['symbol'],'global_rank':r['global_rank'],**eligibility[r['id']]} for r in catalog],'method':'Global membership and fresh prices counted separately. Tradable excludes current publisher-classified stablecoins/wrapped tokens; unavailable category evidence fails closed. Subsets retain original global rank and require separate venue checks.'}

FX_REQUIRED=('USD_IRR','EUR_IRR','AED_IRR','TRY_IRR','USDT_IRR','GOLD18','COIN_EMAMI','COIN_AZADI','COIN_HALF','COIN_QUARTER')
def fx_coverage(rows,reference,now):
    out=[]
    for original in rows:
        r=dict(original);valid=positive(r.get('price_toman'));at=r.get('captured_at');derived=r.get('derived') is True
        inputs=r.get('inputs_at') or [at]
        fresh=valid and recent(at,now,7200) and all(recent(t,now,4*86400 if len(str(t))==10 else 7200) if len(str(t))!=10 else 0<=(now.date()-dt.date.fromisoformat(t)).days<=4 for t in inputs)
        r['data_class']='INVALID' if not valid or not stamp(at) else ('COMPUTED' if derived else 'OBSERVED') if fresh else 'STALE'
        r['covers']=r.get('symbol','').replace('_PROXY','_IRR') if r.get('symbol') in ('EUR_PROXY','AED_PROXY','TRY_PROXY') else r.get('symbol')
        out.append(r)
    base=next((x for x in out if x.get('symbol')=='USD_IRR' and x['data_class']=='OBSERVED'),None)
    existing={x.get('covers') for x in out if x['data_class'] in ('COMPUTED','OBSERVED')}
    if base:
        for code in ('EUR','AED','TRY'):
            if code+'_IRR' in existing:continue
            r=next((x for x in reference if x.get('base')=='USD' and x.get('quote')==code),None)
            if not r or not positive(r.get('rate')):continue
            try:valid=0<=(now.date()-dt.date.fromisoformat(r['date'])).days<=4
            except (ValueError,KeyError):valid=False
            if not valid:continue
            toman=base['price_toman']/r['rate']
            out.append({'symbol':code+'_PROXY','covers':code+'_IRR','price_toman':toman,'price':toman*10,'unit':'IRR','derived':True,'data_class':'COMPUTED','captured_at':base['captured_at'],'inputs_at':[base['captured_at'],r['date']],'reference_at':r['date'],'reference_rate':r['rate'],'source':str(base.get('source'))+' × Frankfurter reference','source_url':'https://frankfurter.dev/methodology/','method':'local IRR per USD divided by reference currency per USD; indicative conversion, not cash quotation'})
    direct={r['covers'] for r in out if r['data_class']=='OBSERVED'};effective={r['covers'] for r in out if r['data_class'] in ('OBSERVED','COMPUTED')}
    return {'rows':out,'direct':len(set(FX_REQUIRED)&direct),'effective':len(set(FX_REQUIRED)&effective),'required':10,'missing':sorted(set(FX_REQUIRED)-effective),'computed':len((set(FX_REQUIRED)&effective)-direct),'method':'Effective includes explicitly labeled valid conversions; observed cash coverage remains separate.'}

def correlations(analysis):
    series={key:{t:v for t,v in item.get('returns',[])} for key,item in analysis.items() if item.get('status')=='OK'};matrix=[]
    for i,(a,x) in enumerate(series.items()):
        for b,y in list(series.items())[i:]:
            common=sorted(x.keys()&y.keys());corr=None
            if len(common)>=60:
                xv=[x[t] for t in common];yv=[y[t] for t in common]
                if st.pstdev(xv)>0 and st.pstdev(yv)>0:corr=st.correlation(xv,yv)
            matrix.append({'a':a,'b':b,'samples':len(common),'correlation':corr,'status':'OBSERVED' if corr is not None else 'INSUFFICIENT_ALIGNED_RETURNS'})
    return {'timeframe':'1H','minimum_aligned_returns':60,'rows':matrix,'method':'Pearson of aligned same-interval log returns; each series retains its venue; no forward fill'}

def performance(records,capital=1000):
    closed=sorted([r for r in records if r.get('status')=='CLOSED' and number(r.get('realized_pnl')) is not None],key=lambda r:r['closed_at'])
    pnl=[r['realized_pnl'] for r in closed];wins=sum(x>0 for x in pnl);g=sum(x for x in pnl if x>0);loss=-sum(x for x in pnl if x<0)
    equity=capital;peak=capital;draw=0;curve=[];returns=[]
    daily=defaultdict(float)
    for r in closed:
        value=r['realized_pnl'];returns.append(value/equity if equity>0 else 0);equity+=value;peak=max(peak,equity);draw=max(draw,(peak-equity)/peak);curve.append({'at':r['closed_at'],'equity':equity});daily[r['closed_at'][:10]]+=value
    # Trade-return ratios are nonannualized; annualized Sharpe is deliberately unavailable without daily equity coverage.
    sharpe=st.mean(returns)/st.stdev(returns) if len(returns)>=30 and st.stdev(returns)>0 else None
    downside=math.sqrt(st.mean(min(0,x)**2 for x in returns)) if returns else None
    sortino=st.mean(returns)/downside if len(returns)>=30 and downside and downside>0 else None
    groups={}
    for field in ('symbol','strategy','timeframe','session'):
        entries=defaultdict(list)
        for r in closed:entries[str(r.get(field,'UNKNOWN'))].append(r['realized_pnl'])
        groups[field]={k:{'trades':len(v),'net_pnl':sum(v),'win_rate':sum(x>0 for x in v)/len(v),'expectancy':st.mean(v)} for k,v in entries.items()}
    openrows=[r for r in records if r.get('status')=='OPEN'];known=[r.get('unrealized_pnl') for r in openrows if number(r.get('unrealized_pnl')) is not None]
    from atlas.v61.performance import reconcile
    return {**reconcile(records,capital),'closed':len(closed),'open':len(openrows),'realized_pnl':sum(r.get('realized_pnl',0) for r in records),'unrealized_pnl':sum(known) if len(known)==len(openrows) else None,'win_rate':wins/len(pnl) if pnl else None,'profit_factor':g/loss if loss else None,'profit_factor_note':'NO_LOSSES_OR_NO_TRADES' if loss==0 else None,'expectancy':st.mean(pnl) if pnl else None,'sharpe':sharpe,'sortino':sortino,'ratio_basis':'nonannualized per-trade net scenario returns; minimum 30; not annual Sharpe','equity':capital+sum(r.get('realized_pnl',0) for r in records),'groups':groups,'costs':sum(r.get('costs',0) for r in records)}


def portfolio_risk(records,equity):
    opened=[r for r in records if r.get('status')=='OPEN'];risk=sum(r.get('remaining_qty',r['qty'])*abs(r['entry']-r['sl'])+r.get('remaining_qty',r['qty'])*(r['entry']+r['sl'])*POLICY['roundtrip_bps']/20000 for r in opened)
    notional=sum(r.get('remaining_qty',r['qty'])*r['entry'] for r in opened);weights={r['symbol']:r.get('remaining_qty',r['qty'])*r['entry']/notional for r in opened} if notional else {}
    return {'open_risk_usd':risk,'open_risk_fraction':risk/equity if equity>0 else None,'notional_usd':notional,'weights':weights,'max_weight':max(weights.values(),default=0),'capacity_remaining_usd':max(0,equity*.045-risk),'risk_limit_fraction':.045,'stress_minus_20_pct_usd':-notional*.2,'stress_basis':'hypothetical uniform adverse 20% shock, not a forecast','correlation_risk':'REQUIRES_ALIGNED_POSITIONS','execution_authorized':False}

def iran_score(row,now):
    p=number(row.get('price'));nav=number(row.get('nav'));nav_at=row.get('nav_at') or row.get('nav_date');quote_at=row.get('quote_at')
    quote_time_verified=stamp(quote_at) is not None and row.get('quote_status') in (None,'VERIFIED','OBSERVED','OK','FRESH','LAST_SESSION')
    if isinstance(nav_at,str) and len(nav_at)==10:nav_at+='T00:00:00+00:00'
    units={'IRR':1,'RIAL':1,'ریال':1,'TMN':10,'TOMAN':10,'تومان':10}
    pu=units.get(str(row.get('price_unit') or row.get('unit') or '').strip().upper());nu=units.get(str(row.get('nav_unit') or '').strip().upper())
    from zoneinfo import ZoneInfo
    qt=stamp(quote_at);nt=stamp(nav_at);tehran=ZoneInfo('Asia/Tehran')
    same_date=bool(qt and nt and qt.astimezone(tehran).date()==nt.astimezone(tehran).date())
    bubble=100*(p*pu/(nav*nu)-1) if positive(p) and positive(nav) and pu and nu and quote_time_verified and same_date and recent(nav_at,now,86400) and recent(quote_at,now,7200) else None
    if bubble is not None and not math.isfinite(bubble):bubble=None
    components={'quote_fresh':100 if positive(p) and quote_time_verified and recent(quote_at,now,7200) else None,'nav_value':max(0,min(100,50-5*bubble)) if bubble is not None else None,'technical':number(row.get('technical_score')),'money_flow':number(row.get('money_flow_score')),'liquidity':number(row.get('liquidity_score')),'volume':number(row.get('volume_score')),'usd':number(row.get('usd_context_score')),'gold':number(row.get('gold_context_score')),'codal':number(row.get('codal_score'))}
    known={k:v for k,v in components.items() if v is not None and 0<=v<=100};missing=[k for k in components if k not in known]
    observed_mean=st.mean(known.values()) if known else None
    score=observed_mean if not missing else None
    # Missing money flow, NAV or source freshness cannot be renormalized into an entry decision.
    state='WAIT' if components['quote_fresh'] is None else 'WATCH' if missing else 'EXIT_WARNING' if score<35 else 'RESEARCH_ENTRY' if score>=75 else 'WATCH'
    return {'symbol':row.get('symbol'),'state':state,'score':score,'score_type':'COMPLETE_EVIDENCE_HEURISTIC_NOT_PROBABILITY','observed_component_mean':observed_mean,'coverage_score':100*len(known)/len(components),'components':components,'coverage':len(known)/len(components),'missing':missing,'nav_bubble_pct':bubble,'nav_at':nav_at,'quote_at':quote_at,'retrieved_at':row.get('retrieved_at') or row.get('captured_at'),'quote_timestamp_status':'VERIFIED_SOURCE_TIME' if quote_time_verified else 'UNVERIFIED_SOURCE_TIME','nav_unit_status':'VERIFIED' if pu and nu else 'UNVERIFIED','execution_authorized':False}

def attribution(records,missed):
    closed=[r for r in records if r.get('status')=='CLOSED'];reasons=defaultdict(lambda:{'trades':0,'pnl':0})
    for r in closed:
        k=r.get('exit_reason','UNKNOWN');reasons[k]['trades']+=1;reasons[k]['pnl']+=r.get('realized_pnl',0)
    return {'exit_reasons':dict(reasons),'cost_drag':sum(r.get('costs',0) for r in closed),'missed':missed[-300:],'method':'descriptive association of recorded decisions, not causal proof; missed outcomes mature prospectively only'}

def walk_forward(samples,candidates=(.5,1.,1.5),train=60,test=20,purge=5,as_of=None):
    if any(type(x) is not int for x in (train,test,purge)) or train<2 or test<1 or purge<0:raise ValueError('INVALID_WINDOWS')
    if not candidates or any(number(x) is None or number(x)<=0 or number(x)>POLICY['leverage_max'] for x in candidates):raise ValueError('INVALID_CANDIDATES')
    candidates=tuple(number(x) for x in candidates)
    rows=[dict(r) for r in samples]
    if any(not isinstance(r.get('id'),str) or not r['id'] for r in rows):raise ValueError('MISSING_SAMPLE_ID')
    if len({r['id'] for r in rows})!=len(rows):raise ValueError('DUPLICATE_SAMPLE')
    if any(not stamp(r.get('decision_at')) or not stamp(r.get('label_end')) or stamp(r['label_end'])<stamp(r['decision_at']) or number(r.get('net_r')) is None or number(r.get('cost_r')) is None or number(r['cost_r'])<0 or r.get('kind') not in ('BACKTEST','FORWARD_PAPER','SHADOW') for r in rows):raise ValueError('INVALID_OR_UNCOSTED_SAMPLE')
    if len({r['kind'] for r in rows})>1:raise ValueError('MIXED_EVIDENCE_PLANES')
    if as_of is not None and any(stamp(r['label_end'])>as_of for r in rows):raise ValueError('FUTURE_LABEL')
    rows.sort(key=lambda r:(stamp(r['decision_at']),r['id']))
    for r in rows:
        r['decision_at']=stamp(r['decision_at']).isoformat();r['label_end']=stamp(r['label_end']).isoformat()
        r['net_r']=number(r['net_r']);r['cost_r']=number(r['cost_r'])
    manifest={'samples':rows,'candidates':list(candidates),'train':train,'test':test,'purge':purge,'method':'scaled net reference returns with additional conservative cost penalty; not a new strategy backtest'}
    input_sha=hashlib.sha256(canonical(manifest).encode()).hexdigest()
    folds=[]
    for start in range(0,len(rows)-train-test-purge+1,test):
        testing=rows[start+train+purge:start+train+purge+test];cut=stamp(testing[0]['decision_at']);training=[r for r in rows[start:start+train] if stamp(r['label_end'])<cut]
        if len(training)<train//2:continue
        def value(r,w):return r['net_r']*w-r['cost_r']*abs(w-1)
        best=max(candidates,key=lambda w:st.mean(value(r,w) for r in training)-st.pstdev(value(r,w) for r in training)*.25)
        folds.append({'train_until':max(stamp(r['label_end']) for r in training).isoformat(),'train_ids':[r['id'] for r in training],'test_ids':[r['id'] for r in testing],'test_from':testing[0]['decision_at'],'test_until':max(stamp(r['label_end']) for r in testing).isoformat(),'weight':best,'test_net_r':sum(value(r,best) for r in testing),'samples':len(testing)})
    passed=len(folds)>=3 and all(f['test_net_r']>0 for f in folds) and sum(f['samples'] for f in folds)>=60
    return {'status':'RESEARCH_CANDIDATE' if passed else 'INSUFFICIENT_OR_FAILED_OOS','folds':folds,'candidate_weights':list(candidates),'input_sha256':input_sha,'method':manifest['method'],'observed_samples':len(rows),'minimum_samples_for_three_folds':train+purge+3*test,'parameter_version':'candidate-'+hashlib.sha256(canonical({'input':input_sha,'folds':folds}).encode()).hexdigest()[:12],'production_approved':False,'production_parameters_changed':False,'guardrails':{'chronological':True,'purged_label_overlap':True,'minimum_oos_folds':3,'costs_required':True,'independent_holdout_still_required':True,'as_of':as_of.isoformat() if as_of else None},'rollback_to':POLICY['version']}
