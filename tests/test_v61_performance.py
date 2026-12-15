import copy,datetime as dt,unittest
from atlas.v61.analytics import performance,gate
from atlas.v61.forward import advance
from test_v61 import N,asset,snapshot

class Reconciliation(unittest.TestCase):
    def row(self):
        return dict(kind='FORWARD_PAPER',status='OPEN',realized_pnl=19.,costs=1.,entry=100.,initial_sl=90.,qty=2.,fills=[dict(at=N.isoformat(),net_scenario_pnl=19.,cost_scenario=1.)])
    def test_partial_realized_cash_is_on_curve_before_close(self):
        m=performance([self.row()],1000)
        self.assertEqual(m['equity_curve'][-1]['equity'],1019)
        self.assertEqual(m['equity'],1019)
        self.assertIsNone(m['average_r'])
    def test_closed_average_r_and_drawdown_match_independent_arithmetic(self):
        a=self.row();a.update(status='CLOSED',closed_at=N.isoformat())
        b=self.row();b.update(status='CLOSED',closed_at=(N+dt.timedelta(hours=1)).isoformat(),realized_pnl=-10.,fills=[])
        m=performance([b,a],1000)
        self.assertAlmostEqual(m['average_r'],(.95-.5)/2)
        self.assertEqual([x['equity'] for x in m['equity_curve']],[1019,1009])
        self.assertAlmostEqual(m['max_drawdown'],10/1019)
        self.assertAlmostEqual(m['drawdown_curve'][-1]['drawdown'],10/1019)
    def test_mismatch_and_mixed_planes_fail_closed(self):
        a=self.row();a['realized_pnl']=20
        with self.assertRaises(ValueError):performance([a])
        a=self.row();b=copy.deepcopy(a);b['kind']='BACKTEST'
        with self.assertRaises(ValueError):performance([a,b])
    def test_cost_mismatch_and_pre_entry_event_rejected(self):
        a=self.row();a['costs']=2
        with self.assertRaises(ValueError):performance([a])
        a=self.row();a['entered_at']=(N+dt.timedelta(seconds=1)).isoformat()
        with self.assertRaises(ValueError):performance([a])
    def test_no_excursion_observation_is_not_zero_excursion(self):
        a=self.row();a.update(fills=[],realized_pnl=0,mfe_pct=0,mae_pct=0)
        m=performance([a]);self.assertIsNone(m['mfe_mean']);self.assertEqual(m['excursion_samples'],0)
    def test_same_valid_mark_refreshes_pnl_without_duplicate_fill(self):
        a=asset();s=snapshot(a);state=advance(None,s,[gate(a,s,N)],N)
        now=N+dt.timedelta(hours=1);s['ts_utc']=now.isoformat();a['timeframes']['1h'].update(price=121.,closed_at=now.isoformat())
        first=advance(state,s,[],now)
        second=advance(first,s,[],now+dt.timedelta(minutes=1))
        self.assertEqual(first['records'][0]['unrealized_pnl'],second['records'][0]['unrealized_pnl'])
        self.assertEqual(first['records'][0]['fills'],second['records'][0]['fills'])
        stale=advance(second,s,[],now+dt.timedelta(hours=2))
        self.assertIsNone(stale['records'][0]['unrealized_pnl'])
if __name__=='__main__':unittest.main()
