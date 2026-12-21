"""Synthetic outcomes exercise the protocol; fixtures never become historical evidence."""
import copy,datetime as dt,unittest
from atlas.research.jev_outcomes import DEFAULTS,GATE_CHECKS,evaluate,describe,fold_rows
from atlas.research.jev_history import fetch_series,validate_series
from atlas_paper_execution_v2 import simulate_bracket_path
N=dt.datetime(2026,12,20,12,tzinfo=dt.timezone.utc);H=3600000

def protocol():return dict(DEFAULTS,frozen_at=N.isoformat())
def decision():return {'kind':'BACKTEST_DECISION_NOT_TRADE','state':'REVIEW','execution_authorized':False,'checks':{k:True for k in GATE_CHECKS},'rr_net_scenario':2.1,'signal_id':'a'*32,'symbol':'BTC','instrument':'BTC-USDT-SWAP','source':'OKX_SWAP','decision_at':(N-dt.timedelta(hours=3)).isoformat(),'side':'LONG','entry':100.,'sl':95.,'tp1':110.,'tp2':120.}
def series(rows=None):
 raw=[]
 for i in range(-3,0):raw.append([str(int(N.timestamp()*1000)+i*H),'100','104','96','100','1','1','100','1'])
 if rows:
  for index,values in rows.items():raw[index][1:5]=[str(x) for x in values]
 def read(url,p):return {'code':'0','data':list(reversed(raw))}
 return fetch_series('BTC','1H',int(N.timestamp()*1000)-3*H,int(N.timestamp()*1000),read)

class Outcomes(unittest.TestCase):
 def test_exact_entry_open_match_and_stop_apply_independent_fee_formula(self):
  r=evaluate(decision(),series({0:(100,104,94,96)}),N,protocol())
  self.assertEqual(r['status'],'CLOSED_SCENARIO');self.assertAlmostEqual(r['scenario']['scenario_realized_pnl_excluding_funding'],-5-(100+95)*18/20000)
  self.assertEqual(r['kind'],'BACKTEST_SCENARIO');self.assertIsNone(r['full_net_pnl']);self.assertIsNone(r['funding_cost']);self.assertFalse(r['learning_eligible'])
 def test_entry_open_mismatch_remains_unresolved_without_manufactured_pnl(self):
  r=evaluate(decision(),series({0:(101,104,99,102)}),N,protocol())
  self.assertEqual(r['status'],'ENTRY_WINDOW_UNRESOLVED');self.assertNotIn('realized_r_excluding_funding',r)
 def test_tp1_be_unknown_order_remains_flagged(self):
  r=evaluate(decision(),series({0:(100,111,100,110),1:(111,121,106,120)}),N,protocol())
  # First candle can return to entry after TP1; the existing model flags that ambiguity.
  self.assertEqual(r['status'],'CLOSED_SCENARIO');self.assertTrue(r['scenario']['ambiguities']);self.assertEqual(sum(f['qty'] for f in r['scenario']['fills']),1)
 def test_tp1_and_tp2_quantity_and_independent_costs_reconcile(self):
  r=evaluate(decision(),series({1:(111,121,106,120)}),N,protocol());x=r['scenario']
  self.assertEqual([f['price'] for f in x['fills']],[110,120]);self.assertEqual([f['qty'] for f in x['fills']],[.5,.5]);self.assertFalse(x['ambiguities'])
  self.assertAlmostEqual(x['realized_costs_scenario'],(.5*210+.5*220)*18/20000)
  self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],15-(.5*210+.5*220)*18/20000)
 def test_fold_boundary_uses_fixed_horizon_not_outcome_or_early_exit(self):
  rows=[{'decision_at':(N-dt.timedelta(hours=i)).isoformat(),'status':'CLOSED_SCENARIO','closed_at':(N-dt.timedelta(hours=i-1)).isoformat()} for i in (200,169,168,167)]
  selected=fold_rows(rows,N-dt.timedelta(hours=190),N,168)
  self.assertEqual(selected,rows[1:3]);self.assertEqual(fold_rows([{**r,'status':'OPEN_SCENARIO'} for r in rows],N-dt.timedelta(hours=190),N,168),[{**r,'status':'OPEN_SCENARIO'} for r in rows[1:3]])
 def test_missing_funding_and_unknown_entries_never_create_full_net_metrics(self):
  a=evaluate(decision(),series({0:(100,104,94,96)}),N,protocol());b=evaluate(decision(),series({0:(101,104,99,102)}),N,protocol());m=describe([a,b])
  self.assertEqual(m['all_candidates'],2);self.assertEqual(m['closed_scenarios'],1);self.assertIsNone(m['win_rate_after_all_costs']);self.assertIsNone(m['portfolio_equity_curve']);self.assertEqual(m['learning_eligible_samples'],0)
 def test_gate_failure_cannot_enter_outcome_study(self):
  for change in ({'state':'WAIT'},{'rr_net_scenario':1.99},{'checks':{'daily_220':False}},{'checks':{'current_1h':True}},{'kind':'FORWARD_PAPER'}):
   with self.assertRaisesRegex(ValueError,'CANONICAL_GATE'):evaluate({**decision(),**change},series(),N,protocol())
 def test_wrong_contract_and_changed_protocol_are_rejected(self):
  with self.assertRaisesRegex(ValueError,'IDENTITY'):evaluate({**decision(),'instrument':'ETH-USDT-SWAP'},series(),N,protocol())
  with self.assertRaisesRegex(ValueError,'PROTOCOL'):evaluate(decision(),series(),N,{**protocol(),'roundtrip_bps':0})
 def test_backtest_requires_explicit_matching_executor_plane(self):
  d=decision();r={'kind':'BACKTEST_SCENARIO','status':'OPEN','entered_at':d['decision_at'],'side':'LONG','entry':100,'initial_sl':95,'tp1':110,'tp2':120,'qty':1,'cost_model':{'roundtrip_bps':18,'not_actual_fills':True}}
  with self.assertRaisesRegex(ValueError,'EVIDENCE_PLANE'):simulate_bracket_path(r,[],N)
  with self.assertRaisesRegex(ValueError,'EVIDENCE_PLANE'):simulate_bracket_path({**r,'kind':'FORWARD_PAPER'},[],N,evidence_kind='BACKTEST_SCENARIO')
 def test_default_forward_output_remains_compatible_with_archived_reports(self):
  d=decision();r={'kind':'FORWARD_PAPER','status':'OPEN','entered_at':d['decision_at'],'side':'LONG','entry':100,'initial_sl':95,'tp1':110,'tp2':120,'qty':1,'cost_model':{'roundtrip_bps':18,'not_actual_fills':True}}
  bars=[[int(x[0]),*[float(v) for v in x[1:5]]] for x in validate_series(series())]
  result=simulate_bracket_path(r,bars,N)
  self.assertNotIn('evidence_kind',result);self.assertEqual(result['status'],'OPEN_SCENARIO')
 def test_no_post_decision_hour_is_right_censored(self):
  d=decision();r=evaluate(d,series(),dt.datetime.fromisoformat(d['decision_at']),protocol());self.assertEqual(r['status'],'RIGHT_CENSORED')
 def test_inputs_and_existing_forward_plane_are_unchanged(self):
  d=decision();s=series();old=copy.deepcopy((d,s));evaluate(d,s,N,protocol());self.assertEqual((d,s),old)

if __name__=='__main__':unittest.main()
