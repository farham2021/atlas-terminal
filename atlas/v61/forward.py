"""Prospective reference-paper journal. No exchange accounts; no historical fills fabricated."""
import copy,datetime as dt,hashlib
from atlas.v61.analytics import *
from atlas.market_sessions import label
from atlas.v61.reference_gate import check as reference_check

def new_journal(now):
    return {'schema':'ATLAS_V61_FORWARD_V1','started_at':now.isoformat(),'retention_days':183,'initial_capital_usd':1000.,'kind':'FORWARD_PAPER','records':[],'missed':[],'parameter_versions':[{'version':POLICY['version'],'at':now.isoformat(),'parameters':POLICY,'production_approved':False}],'execution_authorized':False}

def advance(previous,snapshot,diagnostics,now):
    state=copy.deepcopy(previous) if previous else new_journal(now)
    if state.get('schema')!='ATLAS_V61_FORWARD_V1' or state.get('kind')!='FORWARD_PAPER' or state.get('execution_authorized') is not False:raise ValueError('FORWARD_PLANE')
    if previous and state.get('generated_at') is not None and (stamp(state['generated_at']) is None or stamp(state['generated_at'])>now):raise ValueError('JOURNAL_ROLLBACK')
    if stamp(state['started_at'])>now:raise ValueError('JOURNAL_FUTURE')
    if len(state.get('records',[]))>50000:raise ValueError('ARCHIVE_REQUIRED_BEFORE_NEW_ENTRIES')
    from collections import Counter
    rows=snapshot.get('assets',[])
    counts=Counter(r.get('symbol') for r in rows)
    current=(snapshot.get('schema')=='ATLAS_JEV_V3' and snapshot.get('status') in ('OK','PARTIAL') and
             recent(snapshot.get('ts_utc'),now,4500) and stamp(snapshot['ts_utc'])>=boundary(now,'1H'))
    assets={(r.get('symbol'),r.get('source')):r for r in rows if current and counts[r.get('symbol')]==1}
    cost_bps=POLICY['roundtrip_bps']/20000
    for r in state['records']:
        if r['status']!='OPEN':continue
        r['unrealized_pnl']=None
        a=assets.get((r['symbol'],r['venue']),{});h=(a.get('timeframes') or {}).get('1h') or {};at=h.get('closed_at');p=number(h.get('price'))
        if not positive(p) or h.get('status')!='OK' or h.get('source')!=r['venue'] or stamp(at)!=boundary(now,'1H') or not recent(snapshot.get('ts_utc'),now,4500) or stamp(at)<=stamp(r['entered_at']):continue
        if r.get('last_mark_at') and stamp(at)<=stamp(r['last_mark_at']):
            # Repeated observation can refresh the same valid mark, never execute a second fill.
            if at==r['last_mark_at'] and p==r.get('last_mark_price'):
                sign=1 if r['side']=='LONG' else -1
                r['unrealized_pnl']=sign*(p-r['entry'])*r['remaining_qty']-r['remaining_qty']*(p+r['entry'])*cost_bps
            continue
        r['last_mark_at']=at;r['last_mark_price']=p;sign=1 if r['side']=='LONG' else -1;ret=sign*(p/r['entry']-1)
        r['mfe_pct']=max(r.get('mfe_pct',0),100*ret);r['mae_pct']=min(r.get('mae_pct',0),100*ret)
        # End-of-bar reference only. We do not infer intrabar touches or fill at a target that was never observed.
        stop=sign*(p-r['sl'])<=0;tp2=sign*(p-r['tp2'])>=0;tp1=sign*(p-r['tp1'])>=0
        qty=r['remaining_qty'];close_qty=qty if stop or tp2 else qty/2 if tp1 and not r['tp1_taken'] else 0
        if close_qty:
            reason='SL_REFERENCE' if stop else 'TP2_REFERENCE' if tp2 else 'TP1_REFERENCE'
            costs=close_qty*(r['entry']+p)*cost_bps;net=sign*(p-r['entry'])*close_qty-costs
            r['fills'].append({'at':at,'price':p,'qty':close_qty,'net_scenario_pnl':net,'cost_scenario':costs,'reason':reason,'method':'OBSERVED_CLOSED_1H_REFERENCE_NOT_EXECUTED_FILL'})
            r['realized_pnl']+=net;r['costs']+=costs;r['remaining_qty']-=close_qty
            if reason=='TP1_REFERENCE':r['tp1_taken']=True;r['sl']=r['entry']
            if r['remaining_qty']<=r['qty']*1e-8:r.update(status='CLOSED',closed_at=at,exit=p,exit_reason=reason,unrealized_pnl=0)
        if r['status']=='OPEN':r['unrealized_pnl']=sign*(p-r['entry'])*r['remaining_qty']-r['remaining_qty']*(p+r['entry'])*cost_bps
    equity=state['initial_capital_usd']+sum(r.get('realized_pnl',0) for r in state['records']);risk=portfolio_risk(state['records'],equity)
    seen={r['signal_id'] for r in state['records']};opened={r['symbol'] for r in state['records'] if r['status']=='OPEN'}
    for d in diagnostics:
        if d['state']!='REVIEW':continue
        a=assets.get((d['symbol'],d['source']),{});signal=a.get('signal_id')
        if not isinstance(signal,str) or len(signal)!=32 or signal in seen:continue
        d=reference_check(a,snapshot,now)
        if d['state']!='REVIEW':continue
        why=None
        if d['symbol'] in opened:why='SYMBOL_ALREADY_OPEN'
        elif len(opened)>=3:why='MAX_CONCURRENT_POSITIONS'
        h=a['timeframes']['1h'];entry=h['price'];sl=a['sl'];unitrisk=abs(entry-sl)+(entry+sl)*cost_bps
        qty=equity*.015/unitrisk if unitrisk>0 else 0;notional=qty*entry
        leverage=next((v for v in (1,2,3) if notional/v+notional*cost_bps<=equity and (sl-(entry*(1-1/v)/(1-.005-cost_bps)) if a['side']=='LONG' else entry*(1+1/v)/(1+.005+cost_bps)-sl)>=entry*.005),None)
        if not positive(qty) or leverage is None:why=why or 'MARGIN_OR_LIQUIDATION_BUFFER'
        if qty*unitrisk>risk['capacity_remaining_usd']+1e-8:why=why or 'PORTFOLIO_RISK_4_5'
        if why:
            key=hashlib.sha256((signal+why).encode()).hexdigest()
            if not any(x['id']==key for x in state['missed']):state['missed'].append({'id':key,'signal_id':signal,'symbol':d['symbol'],'observed_at':now.isoformat(),'reason':why,'entry_reference':entry,'outcome':'PENDING_PROSPECTIVE_OBSERVATION'})
            continue
        record={'id':hashlib.sha256(('V61|'+signal).encode()).hexdigest()[:32],'signal_id':signal,'kind':'FORWARD_PAPER','symbol':d['symbol'],'venue':d['source'],'strategy':a.get('model_version','JEV_CANONICAL'),'parameter_version':POLICY['version'],'timeframe':'4H','session':label(now),'side':a['side'],'entered_at':now.isoformat(),'entry_reference_at':h['closed_at'],'entry':entry,'sl':sl,'initial_sl':sl,'tp1':a['tp1'],'tp2':a['tp2'],'qty':qty,'remaining_qty':qty,'leverage':leverage,'status':'OPEN','realized_pnl':0.,'unrealized_pnl':None,'costs':0.,'cost_model':{'roundtrip_bps':18,'components':'fee + spread + slippage scenario','funding':'NOT_OBSERVED_NOT_ZERO','not_actual_fills':True},'tp1_taken':False,'mfe_pct':0.,'mae_pct':0.,'excursion_basis':'post-entry observed hourly closes; intrabar excursion unknown','fills':[],'entry_checks':d['checks'],'reference_rr_net':d['reference_rr_net'],'snapshot_at':snapshot['ts_utc']}
        record['entry_evidence']={'symbol':record['symbol'],'venue':record['venue'],'instrument':a.get('instrument'),'signal_id':signal,'snapshot_at':snapshot['ts_utc'],'source_payload_canonical_sha256':hashlib.sha256(canonical(snapshot).encode()).hexdigest(),'entry_reference':entry,'initial_sl':sl,'tp1':a['tp1'],'tp2':a['tp2'],'side':a['side']}
        state['records'].append(record);seen.add(signal);opened.add(d['symbol']);risk=portfolio_risk(state['records'],equity)
    # Mature missed directional reference outcomes without inventing whether a fill was attainable.
    for m in state['missed']:
        if m['outcome']!='PENDING_PROSPECTIVE_OBSERVATION' or (now-stamp(m['observed_at'])).total_seconds()<86400:continue
        a=next((a for a in snapshot.get('assets',[]) if a.get('symbol')==m['symbol']),None)
        h=(a or {}).get('timeframes',{}).get('1h',{})
        if h.get('status')=='OK' and stamp(h.get('closed_at'))==boundary(now,'1H') and positive(h.get('price')):m.update(outcome='OBSERVED_REFERENCE_RETURN_NOT_TRADE',observed_return_pct=100*(h['price']/m['entry_reference']-1),evaluated_at=now.isoformat())
    state['generated_at']=now.isoformat();state['missed']=state['missed'][-5000:];state['metrics']=performance(state['records'],state['initial_capital_usd']);state['portfolio_risk']=portfolio_risk(state['records'],state['metrics']['equity']);state['attribution']=attribution(state['records'],state['missed']);return state
