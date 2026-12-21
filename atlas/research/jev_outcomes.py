"""Independent per-signal historical scenarios; never a portfolio or learning input."""
import copy,datetime as dt,hashlib,math
from collections import Counter
from atlas.research.jev_history import FrozenReader,digest,verify_code
from atlas.v61.analytics import number,positive,stamp
from atlas_paper_execution_v2 import simulate_bracket_path
HOUR=3600000

DEFAULTS={'schema':'ATLAS_JEV_OUTCOME_PROTOCOL_V1','entry':'ORIGINAL_REFERENCE_PRICE; REQUIRE_EXACT_NEXT_HOUR_OPEN_MATCH','holding_hours':168,'quantity':'ONE_BASE_UNIT; REPORT_R_PER_SIGNAL_NOT_ACCOUNT_RETURNS','roundtrip_bps':18,'funding':'UNKNOWN_NOT_ZERO','execution_kind':'BACKTEST_SCENARIO','independent_unseen_holdout':False,'production_parameters_changed':False,'execution_authorized':False}

GATE_CHECKS=frozenset(('alignment','canonical_research','current_1h','current_4h','daily_220','entry_distance','geometry','rr_after_cost','rr_gross','side','snapshot_fresh'))

def check_protocol(p):
    if any(p.get(k)!=v for k,v in DEFAULTS.items()) or stamp(p.get('frozen_at')) is None:raise ValueError('OUTCOME_PROTOCOL')

def _evaluate(decision,series,raw,cutoff,protocol):
    check_protocol(protocol);before=copy.deepcopy(decision)
    t=stamp(decision.get('decision_at'));end=stamp(cutoff) if isinstance(cutoff,str) else cutoff
    if t is None or end is None or t>end or not isinstance(end,dt.datetime) or end.tzinfo is None:raise ValueError('OUTCOME_CLOCK')
    base={'signal_id':decision.get('signal_id'),'symbol':decision.get('symbol'),'decision_at':decision.get('decision_at'),'kind':'BACKTEST_SCENARIO','entry_rule':protocol['entry'],'execution_authorized':False,'full_net_pnl':None,'full_net_r':None,'funding_cost':None,'funding_status':'UNKNOWN_NOT_ZERO','learning_eligible':False}
    if decision.get('kind')!='BACKTEST_DECISION_NOT_TRADE' or decision.get('state')!='REVIEW' or decision.get('execution_authorized') is not False or not isinstance(decision.get('checks'),dict) or not GATE_CHECKS.issubset(decision['checks']) or not all(v is True for v in decision['checks'].values()) or not positive(decision.get('rr_net_scenario')) or decision['rr_net_scenario']<2:raise ValueError('OUTCOME_CANONICAL_GATE')
    if decision.get('source')!='OKX_SWAP' or series['instrument']!=decision.get('instrument') or decision.get('instrument')!=decision.get('symbol','')+'-USDT-SWAP' or series.get('timeframe')!='1H':raise ValueError('OUTCOME_IDENTITY')
    start_ms=int(t.timestamp()*1000);data_end=series['end_ms'];horizon=start_ms+protocol['holding_hours']*HOUR
    limit=min(int(end.timestamp()*1000)//HOUR*HOUR,data_end,horizon)
    base['label_window_end']=dt.datetime.fromtimestamp(min(horizon,data_end)/1000,dt.timezone.utc).isoformat()
    base['complete_fixed_horizon']=horizon<=data_end and horizon<=int(end.timestamp()*1000)
    if limit<=start_ms:return {**base,'status':'RIGHT_CENSORED','reason':'NO_COMPLETE_POST_DECISION_HOUR'}
    rows=[[int(r[0]),*[float(v) for v in r[1:5]]] for r in raw if start_ms<=int(r[0])<limit]
    record={'kind':'BACKTEST_SCENARIO','status':'OPEN','entered_at':t.isoformat(),'side':decision['side'],'entry':decision['entry'],'initial_sl':decision['sl'],'tp1':decision['tp1'],'tp2':decision['tp2'],'qty':1.,'cost_model':{'roundtrip_bps':18,'not_actual_fills':True}}
    outcome=simulate_bracket_path(record,rows,dt.datetime.fromtimestamp(limit/1000,dt.timezone.utc),evidence_kind='BACKTEST_SCENARIO')
    assert before==decision
    result={**base,'status':outcome['status'],'scenario':outcome,'assessment_end':dt.datetime.fromtimestamp(limit/1000,dt.timezone.utc).isoformat()}
    if outcome['status'] in ('OPEN_SCENARIO','CLOSED_SCENARIO'):
        risk=abs(record['entry']-record['initial_sl']);pnl=outcome['scenario_realized_pnl_excluding_funding'];cost=outcome['realized_costs_scenario']
        result.update(realized_r_excluding_funding=pnl/risk,cost_r_scenario=cost/risk,unrealized_r_excluding_funding=outcome['scenario_unrealized_pnl_excluding_funding']/risk if outcome['scenario_unrealized_pnl_excluding_funding'] is not None else None)
        if any(not math.isfinite(result[k]) for k in ('realized_r_excluding_funding','cost_r_scenario')):raise ValueError('OUTCOME_NONFINITE')
    return result

def evaluate(decision,series,cutoff,protocol):
    from atlas.research.jev_history import validate_series
    return _evaluate(decision,series,validate_series(series),cutoff,protocol)

def describe(rows):
    closed=[r for r in rows if r['status']=='CLOSED_SCENARIO'];returns=[r['realized_r_excluding_funding'] for r in closed];gains=sum(v for v in returns if v>0);losses=-sum(v for v in returns if v<0)
    return {'all_candidates':len(rows),'statuses':dict(Counter(r['status'] for r in rows)),'closed_scenarios':len(closed),'conditional_closed_mean_r_excluding_funding':sum(returns)/len(returns) if returns else None,'conditional_closed_profit_factor_excluding_funding':gains/losses if losses else None,'unknown_order_cases':sum(bool(r.get('scenario',{}).get('ambiguities')) for r in rows),'win_rate_after_all_costs':None,'portfolio_equity_curve':None,'learning_eligible_samples':0,'scope':'Closed-scenario conditional descriptive values exclude unresolved/open entries and Funding; not the full strategy win rate, total net return, account performance or calibrated probability.'}

def fold_rows(results,start,end,holding_hours):
    # Membership depends on the fixed label horizon, never the observed exit time.
    return [r for r in results if start<=stamp(r['decision_at'])<end and stamp(r['decision_at'])+dt.timedelta(hours=holding_hours)<=end]

def run(dataset,decisions,decision_report,protocol,root):
    check_protocol(protocol);verify_code(dataset['protocol'],root)
    if digest(decisions)!=decision_report.get('decision_rows_sha256') or decision_report.get('status')!='REPRODUCED_DECISIONS_ONLY' or decision_report.get('protocol_sha256')!=digest(dataset['protocol']):raise ValueError('OUTCOME_DECISION_PROVENANCE')
    manifest=[{'instrument':s['instrument'],'timeframe':s['timeframe'],'rows_sha256':s['rows_sha256']} for s in dataset['series']]
    if digest(manifest)!=decision_report.get('input_series_sha256') or dataset.get('status')!='COMPLETE_INPUTS_ONLY':raise ValueError('OUTCOME_DATA_PROVENANCE')
    series={(s['instrument'],s['timeframe']):s for s in dataset['series']};cutoff=stamp(dataset['protocol']['research_end'])
    reader=FrozenReader(dataset['series'],stamp(dataset['protocol']['research_start']))
    results=[]
    for d in decisions:
        if d['state']=='REVIEW':results.append(_evaluate(d,series[(d['instrument'],'1H')],reader.series[(d['instrument'],'1H')],cutoff,protocol))
    folds=[]
    for f in decision_report.get('retrospective_fold_decisions',[]):
        start=stamp(f['test_start']);end=stamp(f['test_end']);selected=fold_rows(results,start,end,protocol['holding_hours'])
        folds.append({'index':f['index'],'test_start':f['test_start'],'test_end':f['test_end'],'fixed_horizon_boundary_filter':True,'description':describe(selected),'unseen_independent_holdout':False})
    summary={'schema':'ATLAS_JEV_OUTCOME_AUDIT_V1','status':'RESEARCH_SCENARIOS_ONLY_NOT_ACCEPTED','protocol':copy.deepcopy(protocol),'protocol_sha256':digest(protocol),'decision_rows_sha256':digest(decisions),'outcome_rows_sha256':digest(results),'summary':describe(results),'retrospective_folds':folds,'full_mission_approved':False,'execution_authorized':False,'production_parameters_changed':False,'independent_unseen_holdout':False,'funding_cash_verified':False,'source_code_commit':dataset['protocol']['code_commit'],'scope':'Per-signal fixed-protocol counterfactuals. Exact entry/open mismatch stays unresolved. Signals may overlap and are not a portfolio simulation. No six-month Forward Paper history, actual fills, Funding-zero assumption, full-net Sharpe/Sortino, parameter selection or production approval.'}
    from pathlib import Path
    summary['implementation_sha256']={p:hashlib.sha256((Path(root)/p).read_bytes()).hexdigest() for p in ('atlas/research/jev_outcomes.py','atlas_paper_execution_v2.py')}
    return summary,results

if __name__=='__main__':
    import argparse,gzip,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--inputs',required=True);parser.add_argument('--decisions',required=True);parser.add_argument('--decision-report',required=True);parser.add_argument('--protocol',required=True);parser.add_argument('--output',required=True);a=parser.parse_args()
    data=json.loads(gzip.decompress(Path(a.inputs).read_bytes()));decisions=json.loads(gzip.decompress(Path(a.decisions).read_bytes()));report=json.loads(Path(a.decision_report).read_text());protocol=json.loads(Path(a.protocol).read_text());summary,rows=run(data,decisions,report,protocol,Path(__file__).resolve().parents[2]);out=Path(a.output);out.mkdir(parents=True,exist_ok=True);(out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');(out/'outcomes.json.gz').write_bytes(gzip.compress(__import__('atlas.v61.analytics',fromlist=['canonical']).canonical(rows).encode(),mtime=0));print(json.dumps(summary['summary'],indent=2))
