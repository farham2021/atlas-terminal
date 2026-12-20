import copy,datetime as dt,unittest
from atlas_paper_execution_v2 import simulate_bracket_path
N=dt.datetime(2026,12,20,12,tzinfo=dt.timezone.utc)
H=3600000

def record(side='LONG'):
    return {'id':'CI_ONLY','kind':'FORWARD_PAPER','status':'OPEN','side':side,'entered_at':(N-dt.timedelta(hours=3)).isoformat(),'entry':100.,'initial_sl':95. if side=='LONG' else 105.,'tp1':110. if side=='LONG' else 90.,'tp2':120. if side=='LONG' else 80.,'qty':2.,'cost_model':{'roundtrip_bps':18,'not_actual_fills':True}}
def bar(i,o=100,h=104,l=96,c=101):return [int(N.timestamp()*1000)+i*H,o,h,l,c]
def path(*bars):
    out=[bar(-3),bar(-2),bar(-1)]
    for i,b in enumerate(bars):out[i]=b
    return out

class ExecutionPath(unittest.TestCase):
    def test_long_stop_costs_match_independent_cash_formula(self):
        x=simulate_bracket_path(record(),path(bar(-3,h=104,l=94,c=96)),N)
        self.assertEqual(x['status'],'CLOSED_SCENARIO');self.assertEqual(x['fills'][0]['price'],95)
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],-10.351)
        self.assertEqual(x['fills'][0]['bar_open_ms'],bar(-3)[0]);self.assertEqual(len(x['fills']),1)
    def test_short_stop_costs(self):
        x=simulate_bracket_path(record('SHORT'),path(bar(-3,h=106,l=96,c=104)),N)
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],-10.369)
    def test_gap_stop_uses_worse_open_not_old_stop(self):
        x=simulate_bracket_path(record(),path(bar(-3),bar(-2,o=90,h=93,l=85,c=89)),N)
        self.assertEqual(x['fills'][0]['reason'],'GAP_STOP_AT_OPEN');self.assertEqual(x['fills'][0]['price'],90)
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],-20.342)
    def test_short_gap_stop(self):
        x=simulate_bracket_path(record('SHORT'),path(bar(-3),bar(-2,o=112,h=113,l=108,c=109)),N)
        self.assertEqual(x['fills'][0]['price'],112);self.assertLess(x['scenario_realized_pnl_excluding_funding'],-24)
    def test_same_bar_sl_tp_is_flagged_and_conservative(self):
        x=simulate_bracket_path(record(),path(bar(-3,h=121,l=94)),N)
        self.assertEqual(x['fills'][0]['reason'],'SL_STOP');self.assertEqual(x['ambiguities'][0]['code'],'SL_TP_ORDER_UNKNOWN_STOP_FIRST')
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],-10.351)
    def test_partial_tp1_then_later_tp2_balances_quantity_and_cost(self):
        x=simulate_bracket_path(record(),path(bar(-3),bar(-2,o=103,h=111,l=101,c=109),bar(-1,o=108,h=121,l=106,c=120)),N)
        self.assertEqual([f['qty'] for f in x['fills']],[1,1]);self.assertEqual([f['price'] for f in x['fills']],[110,120])
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],29.613)
        self.assertAlmostEqual(x['realized_costs_scenario'],.387);self.assertEqual(x['remaining_qty'],0)
        self.assertEqual(x['ambiguities'],[])
    def test_new_be_stop_same_bar_is_explicit_assumption(self):
        x=simulate_bracket_path(record(),path(bar(-3,h=121,l=99)),N)
        self.assertEqual([f['reason'] for f in x['fills']],['TP1_LIMIT','BE_STOP_ASSUMED'])
        self.assertEqual(x['ambiguities'][0]['code'],'TP1_BE_ORDER_UNKNOWN_BE_ASSUMED')
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],9.631)
    def test_tp1_at_open_has_known_precedence_before_range_be(self):
        x=simulate_bracket_path(record(),path(bar(-3),bar(-2,o=110,h=111,l=99,c=101)),N)
        self.assertEqual([f['reason'] for f in x['fills']],['TP1_LIMIT_AT_OPEN','BE_STOP'])
        self.assertEqual(x['ambiguities'],[])
    def test_gap_through_both_targets_does_not_invent_improved_fill(self):
        x=simulate_bracket_path(record(),path(bar(-3),bar(-2,o=125,h=126,l=99,c=101)),N)
        self.assertEqual([f['price'] for f in x['fills']],[110,120]);self.assertEqual(x['ambiguities'],[])
    def test_short_partial_exit_then_be(self):
        x=simulate_bracket_path(record('SHORT'),path(bar(-3),bar(-2,o=98,h=99,l=89,c=90),bar(-1,o=99,h=101,l=95,c=100)),N)
        self.assertEqual([f['price'] for f in x['fills']],[90,100]);self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],9.649)
    def test_partial_entry_hour_level_touch_halts_without_pnl(self):
        r=record();r['entered_at']=(N-dt.timedelta(hours=2,minutes=45)).isoformat()
        x=simulate_bracket_path(r,path(bar(-3,l=94)),N)
        self.assertEqual(x['status'],'ENTRY_WINDOW_UNRESOLVED');self.assertNotIn('scenario_realized_pnl_excluding_funding',x)
    def test_entry_outside_entry_hour_range_is_not_assumed_filled(self):
        r=record();r['entered_at']=(N-dt.timedelta(hours=2,minutes=45)).isoformat()
        x=simulate_bracket_path(r,path(bar(-3,o=102,h=104,l=101,c=103)),N)
        self.assertEqual(x['status'],'ENTRY_WINDOW_UNRESOLVED')
    def test_partial_hour_without_level_touch_is_not_used_for_marks(self):
        r=record();r['entered_at']=(N-dt.timedelta(hours=2,minutes=45)).isoformat()
        x=simulate_bracket_path(r,path(),N);self.assertTrue(x['initial_partial_hour_excluded'])
        self.assertEqual(x['status'],'OPEN_SCENARIO');self.assertAlmostEqual(x['scenario_unrealized_pnl_excluding_funding'],1.6382)
    def test_open_partial_position_costs_reconcile(self):
        x=simulate_bracket_path(record(),path(bar(-3),bar(-2,o=103,h=111,l=101,c=109),bar(-1,o=108,h=109,l=106,c=108)),N)
        self.assertEqual(x['remaining_qty'],1);self.assertEqual(len(x['fills']),1)
        self.assertAlmostEqual(x['scenario_realized_pnl_excluding_funding'],9.811)
        self.assertAlmostEqual(x['scenario_unrealized_pnl_excluding_funding'],7.8128)
    def test_no_post_exit_prices_change_pnl(self):
        a=path(bar(-3,l=94));b=copy.deepcopy(a);b[1]=bar(-2,o=500,h=600,l=400,c=550)
        self.assertEqual(simulate_bracket_path(record(),a,N),simulate_bracket_path(record(),b,N))
    def test_missing_reversed_duplicate_and_future_bars_reject(self):
        rows=path()
        for bad in (rows[1:],list(reversed(rows)),[rows[0],rows[0],rows[2]],rows+[bar(0)]):
            with self.assertRaises(ValueError):simulate_bracket_path(record(),bad,N)
    def test_invalid_ohlc_and_nonfinite_data_reject(self):
        for bad in (bar(-3,h=99),bar(-3,l=102),bar(-3,l=0),bar(-3,h=float('nan'))):
            with self.assertRaises(ValueError):simulate_bracket_path(record(),path(bad),N)
    def test_source_data_and_journal_are_not_mutated(self):
        r=record();r['realized_pnl']=999;r['fills']=[{'at':'UNUSED_REFERENCE_HISTORY'}];rows=path();old=copy.deepcopy((r,rows))
        x=simulate_bracket_path(r,rows,N);self.assertEqual((r,rows),old);self.assertFalse(x['execution_authorized']);self.assertTrue(x['original_journal_mutated'] is False)
        self.assertNotIn('net_pnl',x);self.assertIn('NOT_OBSERVED',x['funding_status'])
    def test_cost_and_plane_provenance_fail_closed(self):
        for key,value in (('cost_model',{}),('kind','DEMO'),('status','CANCELLED'),('qty',float('inf')),('side','BUY')):
            r=record();r[key]=value
            with self.assertRaises(ValueError):simulate_bracket_path(r,path(),N)
    def test_future_entry_naive_time_and_misaligned_closed_exit_reject(self):
        for key,value in (('entered_at',(N+dt.timedelta(hours=1)).isoformat()),('entered_at','2026-12-20T09:00:00')):
            r=record();r[key]=value
            with self.assertRaises(ValueError):simulate_bracket_path(r,path(),N)
        r=record();r.update(status='CLOSED',closed_at=(N-dt.timedelta(minutes=1)).isoformat())
        with self.assertRaises(ValueError):simulate_bracket_path(r,path(),N)
    def test_closed_record_does_not_consume_post_reference_exit_bars(self):
        r=record();r.update(status='CLOSED',closed_at=(N-dt.timedelta(hours=1)).isoformat())
        with self.assertRaises(ValueError):simulate_bracket_path(r,path(),N)
        self.assertEqual(simulate_bracket_path(r,path()[:2],N)['status'],'OPEN_SCENARIO')

class ScenarioIntegration(unittest.TestCase):
    def test_scenario_reproduction_and_qty_tamper_detection(self):
        import test_v61_replay_audit as f
        from atlas.v61.replay_audit import collect,reproduce
        r=f.record();r.update(qty=1.,cost_model={'roundtrip_bps':18,'not_actual_fills':True})
        journal={'records':[r]};old=copy.deepcopy(journal)
        bundle=collect(journal,None,f.legacy(r),f.N,f.reader(f.evidence()['bars']))
        x=reproduce(bundle,r['id']);self.assertIn('execution_scenario',x)
        self.assertEqual(journal,old);self.assertEqual(bundle['schema'],'OHLC_RANGE_AUDIT_V2')
        bundle['results'][r['id']]['reference_record']['qty']=2
        with self.assertRaisesRegex(ValueError,'REPLAY_RECORD_HASH'):reproduce(bundle,r['id'])
    def test_legacy_inputs_reused_but_old_results_not_mutated(self):
        import test_v61_replay_audit as f
        from atlas.v61.replay_audit import collect,reproduce
        r=f.record();r.update(qty=1.,cost_model={'roundtrip_bps':18,'not_actual_fills':True},status='CLOSED',closed_at=f.N.isoformat())
        one=collect({'records':[r]},None,f.legacy(r),f.N,f.reader(f.evidence()['bars']))
        one['schema']='OHLC_RANGE_AUDIT_V1';one['results'][r['id']]['version']='OHLC_RANGE_AUDIT_V1'
        one['results'][r['id']].pop('execution_scenario');old=copy.deepcopy(one)
        self.assertNotIn('execution_scenario',reproduce(one,r['id']))
        two=collect({'records':[r]},one,f.legacy(r),f.N,lambda *_:self.fail('No network needed'))
        self.assertEqual(one,old);self.assertEqual(two['requests_used'],0)
        self.assertIn('execution_scenario',two['results'][r['id']]);reproduce(two,r['id'])
    def test_exact_entry_time_open_mismatch_is_unresolved(self):
        x=simulate_bracket_path(record(),path(bar(-3,o=101,h=104,l=99,c=102)),N)
        self.assertEqual(x['status'],'ENTRY_WINDOW_UNRESOLVED')
    def test_bounded_history_checked_before_large_expected_range(self):
        r=record();r['entered_at']='1900-01-01T00:00:00+00:00'
        with self.assertRaisesRegex(ValueError,'SCENARIO_BAR_LIMIT'):simulate_bracket_path(r,[],N)
