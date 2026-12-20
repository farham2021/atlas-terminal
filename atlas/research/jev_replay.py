"""Read-only reconstruction of canonical JEV decisions, not trade performance."""
import bisect,copy,datetime as dt,hashlib,math
from collections import Counter
from decimal import Decimal as D,localcontext
from pathlib import Path
from atlas.research.jev_history import FrozenReader,verify_code,digest,STEPS
from atlas.v61.analytics import gate,stamp,canonical
from atlas.v61.indicator_audit import reference
from atlas_core import perp,timeframe_observation,add_market_context
from atlas_futures_backtest_18m import walk_forward
UTC=dt.timezone.utc;FOUR=14400000

def numeric_audit(reader,asset,as_of):
    out=[]
    for tf,reported in [('4H',{'price':asset['price'],'ema200':asset['ema200'],'rsi14':asset['rsi'],'atr14':asset['atr14'],'percent_b':asset['percent_b']}),('1H',{k:asset['timeframes']['1h'].get(k) for k in ('price','ema200','rsi14')}),('1Dutc',{k:asset['timeframes']['1d'].get(k) for k in ('price','ema200','rsi14')})]:
        key=(asset['instrument'],tf);cutoff=int(as_of.timestamp()*1000)//STEPS[tf]*STEPS[tf];idx=bisect.bisect_left(reader.times[key],cutoff)
        raw=reader.series[key][max(0,idx-250):idx]
        rows=[[int(r[0]),*[float(x) for x in r[1:5]],float(r[7])] for r in raw]
        expected=reference(rows,'1D' if tf=='1Dutc' else tf,as_of)
        if tf=='4H':
            with localcontext() as ctx:
                ctx.prec=70;c=[D.from_float(r[4]) for r in rows[-20:]];mean=sum(c)/20;sd=(sum((x-mean)**2 for x in c)/20).sqrt()
                expected['percent_b']=float((c[-1]-mean+2*sd)/(4*sd)) if sd else .5
        checks={};scale=max(abs(r[i]) for r in rows for i in (1,2,3,4))
        for k,value in reported.items():
            target=expected[k]
            if target is None:checks[k]={'status':'EXPECTED_UNAVAILABLE' if value is None else 'MISMATCH','reported':value,'reference':None};continue
            tolerance=128*math.ulp(scale if k in ('price','ema200','atr14') else max(1.,abs(target)))+abs(target)*1e-10
            valid=isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
            error=abs(value-target) if valid else None
            checks[k]={'status':'PASS' if error is not None and error<=tolerance else 'MISMATCH','reported':value if valid else None,'reference':target,'absolute_error':error,'tolerance':tolerance}
        manifest={'source':'OKX_SWAP','instrument':asset['instrument'],'timeframe':tf,'as_of':as_of.isoformat(),'volume_basis':'quote currency field 7, matching canonical JEV','rows':rows}
        out.append({'symbol':asset['symbol'],'timeframe':tf,'as_of':as_of.isoformat(),'input_sha256':digest(manifest),'status':'PASS' if all(c['status'] in ('PASS','EXPECTED_UNAVAILABLE') for c in checks.values()) else 'MISMATCH','checks':checks,'execution_authorized':False})
    return out

def replay(dataset,root):
    protocol=dataset.get('protocol') or {};verify_code(protocol,root)
    if dataset.get('schema')!='ATLAS_JEV_HISTORY_DATASET_V1' or dataset.get('status')!='COMPLETE_INPUTS_ONLY' or dataset.get('errors') or len(dataset.get('series',[]))!=9:raise ValueError('REPLAY_INPUT_INCOMPLETE')
    start=stamp(protocol.get('research_start'));end=stamp(protocol.get('research_end'));captured=stamp(dataset.get('captured_at'))
    if start is None or end is None or end<=start or captured is None or captured<end or captured>dt.datetime.now(UTC) or protocol.get('symbols')!=['BTC','ETH','SOL']:raise ValueError('REPLAY_CLOCK_OR_COHORT')
    lo=int(start.timestamp()*1000);hi=int(end.timestamp()*1000)
    if lo%FOUR or hi%FOUR or (hi-lo)//FOUR>5000:raise ValueError('REPLAY_WINDOW')
    reader=FrozenReader(dataset['series'],start);expected={(s+'-USDT-SWAP',tf) for s in protocol['symbols'] for tf in STEPS}
    if set(reader.series)!=expected:raise ValueError('REPLAY_SERIES_IDENTITY')
    times=list(range(lo,hi+1,FOUR));audit_times={times[0],times[len(times)//2],times[-1]};rows=[];audits=[];reasons=Counter()
    for t in times:
        now=dt.datetime.fromtimestamp(t/1000,UTC);reader.as_of=now
        for symbol in protocol['symbols']:
            a=perp(symbol,now,reader);daily=timeframe_observation(symbol,'1Dutc',now,reader,'OKX_SWAP');hourly=timeframe_observation(symbol,'1H',now,reader,'OKX_SWAP')
            add_market_context(a,daily,hourly,{})
            snapshot={'schema':'ATLAS_JEV_V3','status':'OK','ts_utc':now.isoformat(),'historical_reconstructed':True,'evidence_plane':'BACKTEST','assets':[a]}
            decision=gate(a,snapshot,now)
            reasons.update(decision['reasons'])
            rows.append({'kind':'BACKTEST_DECISION_NOT_TRADE','symbol':symbol,'decision_at':now.isoformat(),'source':a['source'],'instrument':a['instrument'],'side':a['side'],'signal_id':a.get('signal_id'),'entry':a.get('entry'),'sl':a.get('sl'),'tp1':a.get('tp1'),'tp2':a.get('tp2'),'state':decision['state'],'checks':decision['checks'],'reasons':decision['reasons'],'rr_net_scenario':decision['rr_net_scenario'],'execution_authorized':False})
            if t in audit_times:audits.extend(numeric_audit(reader,a,now))
    folds=walk_forward([],start,end)
    for f in folds:
        # Decisions do not acquire a trade outcome by being inside an OOS date range.
        f.pop('metrics',None);test=[r for r in rows if stamp(f['test_start'])<=stamp(r['decision_at'])<stamp(f['test_end'])]
        f['decision_counts']=dict(Counter(r['state'] for r in test));f['outcomes_evaluated']=False
    verify_code(protocol,root)
    summary={'schema':'ATLAS_CANONICAL_JEV_DECISION_REPLAY_V1','status':'REPRODUCED_DECISIONS_ONLY' if all(a['status']=='PASS' for a in audits) else 'NUMERIC_MISMATCH','code_commit':protocol['code_commit'],'protocol_sha256':digest(protocol),'input_series_sha256':digest([{'instrument':s['instrument'],'timeframe':s['timeframe'],'rows_sha256':s['rows_sha256']} for s in dataset['series']]),'research_start':start.isoformat(),'research_end':end.isoformat(),'decisions':len(rows),'state_counts':dict(Counter(r['state'] for r in rows)),'wait_reasons':dict(reasons),'decision_rows_sha256':digest(rows),'numeric_audit_samples':len(audits),'numeric_audit_matches':sum(a['status']=='PASS' for a in audits),'numeric_audits':audits,'retrospective_fold_decisions':folds,'historical_publication_latency':'UNVERIFIED; completed bars are assumed available at each reconstructed cutoff','trade_outcomes_evaluated':False,'independent_unseen_holdout':False,'funding_cash_verified':False,'production_parameters_changed':False,'execution_authorized':False,'full_mission_approved':False,'scope':'Same production functions with frozen closed-bar reader. Selected independent 70-digit indicator arithmetic checks use exact canonical 250-bar seeds and quote-volume inputs. BACKTEST decisions are reconstructed, not historical published signals or executed trades. No return, Sharpe, profitability or independent unseen holdout claim.'}
    setups=[r for r in rows if r['side'] in ('LONG','SHORT')]
    summary['conditional_setup_diagnostics']={'canonical_setups':len(setups),'review':sum(r['state']=='REVIEW' for r in setups),'wait':sum(r['state']=='WAIT' for r in setups),'overlapping_wait_reason_counts':dict(Counter(k for r in setups if r['state']=='WAIT' for k in r['reasons'])),'scope':'Retrospective cutoff assumptions only, not current transport freshness or profitability.'}
    files=sorted(set(protocol['canonical_blobs'])|{'atlas/v61/explain.py','atlas/v61/indicator_audit.py','atlas_futures_backtest_18m.py','atlas/research/jev_history.py','atlas/research/jev_replay.py'})
    summary['implementation_sha256']={name:hashlib.sha256((Path(root)/name).read_bytes()).hexdigest() for name in files}
    return summary,rows

if __name__=='__main__':
    import argparse,gzip,json
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--input',required=True);parser.add_argument('--output',required=True);args=parser.parse_args()
    dataset=json.loads(gzip.decompress(Path(args.input).read_bytes()));summary,rows=replay(dataset,Path(__file__).resolve().parents[2]);out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');(out/'decisions.json.gz').write_bytes(gzip.compress(canonical(rows).encode(),mtime=0))
    print(json.dumps({k:v for k,v in summary.items() if k not in ('numeric_audits','retrospective_fold_decisions')},indent=2))
