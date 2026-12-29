import copy,datetime as dt,unittest
from test_v61 import N,asset,snapshot
from atlas.v61.analytics import gate
from atlas.v61.reference_gate import check
from atlas.v61.forward import advance

class ReferenceRisk(unittest.TestCase):
    def test_delivery_and_near_entries_require_numeric_gross_and_net(self):
        from atlas.v61.analytics import POLICY
        from atlas.v61.reference_gate import review_current,near_entries
        a=asset();m=snapshot(a);d=check(a,m,N)
        s=dict(generated_at=N.isoformat(),policy=dict(POLICY),execution_authorized=False,diagnostics=[d],
               health={'market':dict(status='VERIFIED',at=m['ts_utc'])})
        self.assertTrue(review_current(d,s,N))
        for key in ['rr_gross','reference_rr_gross','rr_net_scenario','reference_rr_net']:
            for bad in [None,False,'3',1.999,float('inf'),float('nan')]:
                r={**d,key:bad}
                s['diagnostics']=[r]
                self.assertFalse(review_current(r,s,N))
                r.update(state='WAIT',entry_distance_pct=.4,reasons=['entry_distance'],remaining=['entry_distance'],
                         checks=dict(d['checks'],entry_distance=False))
                self.assertEqual(near_entries(s,N),[])
        for patch in [dict(reference_price=None),dict(entry_distance_pct=-1),dict(entry_distance_pct=.251),
                      dict(remaining=['alignment']),dict(rr_net_scenario=d['rr_gross']+.01)]:
            r={**d,**patch};s['diagnostics']=[r]
            self.assertFalse(review_current(r,s,N))
        s['diagnostics']=[d,d]
        self.assertFalse(review_current(d,s,N))

    def test_long_and_short_exact_reference_are_safe(self):
        for direction in ('LONG','SHORT'):
            a=asset()
            if direction=='SHORT':a.update(side=direction,sl=110.,tp1=80.,tp2=65.)
            s=snapshot(a);d=check(a,s,N)
            self.assertEqual(d['state'],'REVIEW')
            r=advance(None,s,[d],N)['records'][0]
            self.assertEqual(r['reference_rr_net'],d['rr_net_scenario'])
            self.assertGreaterEqual(r['reference_rr_net'],2)
            self.assertFalse(d['execution_authorized'])
    def test_planned_rr_passes_but_both_references_fail_after_cost(self):
        for direction in ('LONG','SHORT'):
            a=asset();a.update(tp1=115.,tp2=121.)
            if direction=='SHORT':a.update(side=direction,sl=110.,tp1=85.,tp2=79.)
            a['timeframes']['1h']['price']=100.24 if direction=='LONG' else 99.76
            s=snapshot(a);old=gate(a,s,N)
            self.assertEqual(old['state'],'REVIEW')
            self.assertGreaterEqual(old['rr_net_scenario'],2)
            d=check(a,s,N)
            self.assertLess(d['reference_rr_net'],2)
            self.assertGreaterEqual(d['reference_rr_gross'],2)
            self.assertIn('reference_rr',d['reasons'])
            self.assertEqual(advance(None,s,[old],N)['records'],[])
    def test_status_label_does_not_replace_actual_checks(self):
        a=asset();s=snapshot(a);good=gate(a,s,N)
        a['timeframes']['1d']['bars']=219
        self.assertFalse(advance(None,s,[good],N)['records'])
    def test_out_of_alignment_partial_day_and_bad_daily_counts(self):
        for patch in ({'closed_at':(N-dt.timedelta(hours=4)).isoformat()},{'bars':220.5},{'bars':'250'},{'bars':None}):
            a=asset();a['timeframes']['1d'].update(patch);s=snapshot(a);prior=copy.deepcopy(s)
            self.assertIn('daily_220',check(a,s,N)['reasons'])
            self.assertEqual(s,prior)
    def test_time_of_analysis_cannot_precede_closed_bar(self):
        a=asset();s=snapshot(a);s['ts_utc']=(N-dt.timedelta(seconds=1)).isoformat()
        self.assertIn('reference_clock',check(a,s,N)['reasons'])
    def test_conflicting_rows_cannot_open_or_close(self):
        a=asset();s=snapshot(a);d=gate(a,s,N)
        state=advance(None,s,[d],N);s['assets'].append(copy.deepcopy(a))
        self.assertIn('unique_asset',check(a,s,N)['reasons'])
        self.assertFalse(advance(None,s,[d],N)['records'])
        later=N+dt.timedelta(hours=1);s['ts_utc']=later.isoformat()
        s['assets'][-1]['timeframes']['1h'].update(price=89.,closed_at=later.isoformat())
        r=advance(state,s,[],later)['records'][0]
        self.assertFalse(r['fills']);self.assertIsNone(r['unrealized_pnl'])
    def test_journal_does_not_move_back_in_time(self):
        a=asset();s=snapshot(a);j=advance(None,s,[],N+dt.timedelta(seconds=3))
        with self.assertRaisesRegex(ValueError,'JOURNAL_ROLLBACK'):advance(j,s,[],N)
    def test_bad_schema_cannot_close_open_trade(self):
        a=asset();s=snapshot(a);j=advance(None,s,[gate(a,s,N)],N)
        later=N+dt.timedelta(hours=1);s.update(schema='WRONG',ts_utc=later.isoformat())
        a['timeframes']['1h'].update(price=89.,closed_at=later.isoformat())
        self.assertFalse(advance(j,s,[],later)['records'][0]['fills'])


class NearEntry(unittest.TestCase):
    def sample(self):
        from atlas.v61.analytics import POLICY
        a=asset()
        a['timeframes']['1h']['price']=100.4
        market=snapshot(a)
        d=check(a,market,N)
        self.assertEqual(d['reasons'],['entry_distance'])
        return dict(execution_authorized=False,policy=dict(POLICY),diagnostics=[d],
                    generated_at=N.isoformat(),health={'market':{'at':market['ts_utc'],'status':'VERIFIED'}})

    def test_sole_blocker_order_and_nonpromotion(self):
        from atlas.v61.reference_gate import near_entries,review_current
        s=self.sample()
        d=s['diagnostics'][0]
        s['diagnostics'] += [dict(d,symbol='B',entry_distance_pct=.32),dict(d,symbol='X',entry_distance_pct=None)]
        original=copy.deepcopy(s)
        rows=near_entries(s,N)
        self.assertEqual([x['symbol'] for x in rows],['B','ETH'])
        self.assertTrue(all(x['state']=='WAIT' and not review_current(x,s,N) for x in rows))
        self.assertEqual(s,original)
        s['diagnostics'].append(d)
        self.assertEqual([x['symbol'] for x in near_entries(s,N)],['B'])

    def test_distance_must_be_real_outside_band_and_only_blocker(self):
        from atlas.v61.reference_gate import near_entries
        s=self.sample()
        for field,values in [('entry_distance_pct',[None,True,.25,-.31,float('nan'),float('inf')]),
                             ('reference_price',[None,-4,False]),('reference_rr_net',[None,1.99]),
                             ('state',['REVIEW']),('execution_authorized',[True]),
                             ('remaining',[[],['entry_distance','daily_220']])]:
            for value in values:
                row=dict(s['diagnostics'][0]);row[field]=value
                self.assertEqual(near_entries(dict(s,diagnostics=[row]),N),[])
        for name in [*s['diagnostics'][0]['checks'],'jev_numeric_agreement']:
            copy_s=copy.deepcopy(s)
            copy_s['diagnostics'][0]['checks'][name]=name=='entry_distance'
            self.assertEqual(near_entries(copy_s,N),[])

    def test_cached_stale_or_previous_hour_is_not_an_approach(self):
        from atlas.v61.reference_gate import near_entries
        s=self.sample()
        self.assertFalse(near_entries(s,N+dt.timedelta(seconds=1801)))
        self.assertFalse(near_entries(s,N-dt.timedelta(seconds=1)))
        s['diagnostics'][0]['reference_at']=(N-dt.timedelta(hours=1)).isoformat()
        self.assertFalse(near_entries(s,N))
