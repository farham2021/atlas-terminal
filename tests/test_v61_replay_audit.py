import copy,datetime as dt,unittest
from atlas.v61.replay_audit import audit,collect,digest,identity,reproduce,HOUR
N=dt.datetime(2026,12,20,12,tzinfo=dt.timezone.utc)
def at(hours):return (N+dt.timedelta(hours=hours)).isoformat()
def row(hours,o=100,h=104,l=96,c=101):return [int((N+dt.timedelta(hours=hours)).timestamp()*1000),o,h,l,c]
def record():return {'id':'fixture-only','kind':'FORWARD_PAPER','symbol':'BTC','venue':'OKX_SWAP','signal_id':'a'*32,'snapshot_at':at(-3),'entered_at':(N-dt.timedelta(hours=2,minutes=45)).isoformat(),'side':'LONG','entry':100,'initial_sl':95,'tp1':105,'tp2':110,'status':'OPEN','fills':[],'realized_pnl':0}
def provenance(r):return {'symbol':r['symbol'],'venue':r['venue'],'instrument':'BTC-USDT-SWAP','signal_id':r['signal_id'],'snapshot_at':r['snapshot_at'],'source_sha256':'c'*64,'source_commit':'b'*40,'entry_reference':r['entry'],'initial_sl':r['initial_sl'],'tp1':r['tp1'],'tp2':r['tp2'],'side':r['side']}
def legacy(r):return {'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{r['id']:provenance(r)}}
def evidence(bars=None):return {'venue':'OKX_SWAP','instrument':'BTC-USDT-SWAP','received_at':N.isoformat(),'bars':bars or [row(-3),row(-2,h=111,l=94),row(-1,h=108,l=99)]}
def reader(bars):return lambda url,params:{'code':'0','data':[[str(t),str(o),str(h),str(l),str(c),'0','0','0','1'] for t,o,h,l,c in reversed(bars)]}
class RangeAudit(unittest.TestCase):
    def test_real_ranges_never_claim_fills_or_add_pnl(self):
        r=record();before=copy.deepcopy(r);out=audit(r,evidence(),provenance(r),N)
        self.assertEqual(out['status'],'AUDITED_RANGE_ONLY');self.assertFalse(out['execution_authorized'])
        self.assertEqual(out['events'][0]['status'],'SL_TP_ORDER_UNKNOWN')
        self.assertEqual(set(out['events'][0]['levels']),{'SL','TP1','TP2'})
        self.assertNotIn('net_pnl',out);self.assertEqual(r,before)
    def test_partial_entry_hour_cannot_prove_post_entry_touch(self):
        r=record();bars=[row(-3,h=106),row(-2),row(-1)]
        out=audit(r,evidence(bars),provenance(r),N)
        self.assertEqual(out['status'],'ENTRY_WINDOW_AMBIGUOUS')
        self.assertEqual(out['events'][0]['status'],'PRE_POST_ENTRY_ORDER_UNKNOWN')
        self.assertNotIn('TP1',out['first_touches'])
    def test_excursions_exclude_partial_entry_hour(self):
        r=record();bars=[row(-3,h=1000,l=1),row(-2,h=104,l=98),row(-1,h=103,l=99)]
        out=audit(r,evidence(bars),provenance(r),N)
        self.assertAlmostEqual(out['observed_mfe_pct'],4);self.assertAlmostEqual(out['observed_mae_pct'],-2)
        self.assertTrue(out['initial_partial_hour_excluded_from_excursions']);self.assertEqual(out['complete_post_entry_hours'],2)
    def test_gaps_duplicates_reversal_and_future_bars_are_rejected(self):
        r=record();bars=evidence()['bars']
        for bad in ([bars[0],bars[2]],[bars[0],bars[0],bars[1]],list(reversed(bars)),bars+[row(0)]):
            with self.assertRaises(ValueError):audit(r,evidence(bad),provenance(r),N)
    def test_invalid_ohlc_rejected(self):
        r=record()
        for bad in (row(-2,h=99),row(-2,l=102),row(-2,l=0),row(-2,h=float('nan'))):
            with self.assertRaises(ValueError):audit(r,evidence([row(-3),bad,row(-1)]),provenance(r),N)
    def test_missing_first_or_last_exposure_hour_rejected(self):
        r=record()
        for bars in ([row(-2),row(-1)],[row(-3),row(-2)]):
            with self.assertRaisesRegex(ValueError,'INCOMPLETE_EXPOSURE_WINDOW'):audit(r,evidence(bars),provenance(r),N)
    def test_future_entry_and_other_evidence_plane_rejected(self):
        for field,value in (('entered_at',at(1)),('kind','DEMO')):
            r=record();r[field]=value
            with self.assertRaises(ValueError):audit(r,evidence(),provenance(r),N)
    def test_source_receive_clock_and_entry_provenance_cannot_look_ahead(self):
        r=record();e=evidence();e['received_at']=at(1)
        with self.assertRaisesRegex(ValueError,'INPUT_RECEIVE_CLOCK'):audit(r,e,provenance(r),N)
        p=provenance(r);p['snapshot_at']=N.isoformat()
        with self.assertRaisesRegex(ValueError,'ENTRY_SOURCE_LOOKAHEAD'):audit(r,evidence(),p,N)
    def test_other_venue_cannot_fill_missing_history(self):
        r=record();e=evidence();e['venue']='BINANCE'
        with self.assertRaisesRegex(ValueError,'CANDLE_VENUE_MISMATCH'):audit(r,e,provenance(r),N)
    def test_reference_outside_hour_range_is_flagged_not_assumed_filled(self):
        r=record();e=evidence([row(-3,o=102,h=104,l=101,c=103),row(-2),row(-1)])
        out=audit(r,e,provenance(r),N)
        self.assertEqual(out['entry_reference_attainability'],'REFERENCE_OUTSIDE_ENTRY_HOUR_RANGE')
    def test_break_even_stop_uses_only_recorded_prior_tp1(self):
        r=record();r['fills']=[{'at':at(-1),'reason':'TP1_REFERENCE'}]
        e=evidence([row(-3),row(-2,h=106,l=99,c=106),row(-1,o=102,h=104,l=99,c=103)])
        out=audit(r,e,provenance(r),N)
        self.assertEqual(out['first_touches']['SL'],N.isoformat())
        self.assertEqual(out['events'][0]['stop_reference'],95)
        self.assertEqual(out['events'][1]['stop_reference'],100)
    def test_short_levels_have_correct_direction(self):
        r=record();r.update(side='SHORT',initial_sl=105,tp1=95,tp2=90)
        out=audit(r,evidence([row(-3),row(-2,h=106,l=89),row(-1)]),provenance(r),N)
        self.assertEqual(set(out['events'][0]['levels']),{'SL','TP1','TP2'})
    def test_closed_reference_lag_is_descriptive_and_no_post_exit_data_used(self):
        r=record();r.update(status='CLOSED',closed_at=N.isoformat())
        out=audit(r,evidence(),provenance(r),N);self.assertEqual(out['reference_exit_minus_first_stop_touch_seconds'],3600)
        r['closed_at']=at(-1)
        with self.assertRaisesRegex(ValueError,'INCOMPLETE_EXPOSURE_WINDOW'):audit(r,evidence(),provenance(r),N)
    def test_entry_metadata_mismatch_blocks_before_network(self):
        r=record();l=legacy(r);l['records'][r['id']]['entry_reference']=101
        out=collect({'records':[r]},None,l,N,lambda *_:self.fail('No network allowed'))
        self.assertEqual(out['requests_used'],0);self.assertEqual(out['results'][r['id']]['reason'],'ENTRY_LEVEL_PROVENANCE_MISMATCH')
    def test_closed_cache_preserves_input_clock_and_is_read_only(self):
        r=record();r.update(status='CLOSED',closed_at=N.isoformat());j={'records':[r]};before=copy.deepcopy(j)
        one=collect(j,None,legacy(r),N,reader(evidence()['bars']));old=copy.deepcopy(one)
        two=collect(j,one,legacy(r),N+dt.timedelta(hours=1),lambda *_:self.fail('Cached input must be reused'))
        self.assertEqual(two['requests_used'],0);self.assertTrue(two['results'][r['id']]['cache_used'])
        self.assertEqual(two['inputs'],one['inputs']);self.assertEqual(one,old);self.assertEqual(j,before)
    def test_new_hour_fetches_new_window_for_open_trade(self):
        r=record();one=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        two=collect({'records':[r]},one,legacy(r),N+dt.timedelta(hours=1),reader(evidence()['bars']+[row(0)]))
        self.assertEqual(two['requests_used'],1);self.assertEqual(two['results'][r['id']]['evaluated_until'],at(1))
    def test_changed_cache_is_rejected_and_refetched(self):
        r=record();one=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        key=one['results'][r['id']]['input_sha256'];one['inputs'][key]['bars'][0][2]=9999
        two=collect({'records':[r]},one,legacy(r),N,reader(evidence()['bars']))
        self.assertEqual(two['requests_used'],1);self.assertEqual(digest(two['inputs'][key]),key)
    def test_unconfirmed_provider_candle_never_enters_audit(self):
        r=record();raw=reader(evidence()['bars'])('',{});raw['data'][0][8]='0'
        out=collect({'records':[r]},None,legacy(r),N,lambda *_:raw)
        self.assertEqual(out['results'][r['id']]['status'],'UNAVAILABLE')
        self.assertEqual(out['results'][r['id']]['reason'],'UNCONFIRMED_OR_INVALID_PROVIDER_CANDLE')
    def test_request_budget_defers_instead_of_fabricating_data(self):
        records=[];l={'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{}}
        for i in range(10):
            r=record();r['id']=str(i);records.append(r);l['records'][r['id']]=provenance(r)
        out=collect({'records':records},None,l,N,reader(evidence()['bars']))
        self.assertEqual(out['requests_used'],8);self.assertEqual(sum(r['status']=='DEFERRED' for r in out['results'].values()),2)
    def test_forward_entries_capture_provenance_without_changing_risk(self):
        import test_v61 as fixtures
        from atlas.v61.forward import advance
        from atlas.v61.analytics import gate
        a=fixtures.asset();a['instrument']='BTC-USDT-SWAP';s=fixtures.snapshot(a)
        j=advance(None,s,[gate(a,s,fixtures.N)],fixtures.N);r=j['records'][0]
        self.assertEqual(r['entry_evidence']['instrument'],'BTC-USDT-SWAP')
        self.assertEqual(r['entry_evidence']['initial_sl'],r['initial_sl'])
        self.assertEqual(len(r['entry_evidence']['source_payload_canonical_sha256']),64)
        self.assertFalse(j['execution_authorized'])
    def test_frozen_inputs_reproduce_without_later_journal_information(self):
        r=record();bundle=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        r.update(status='CLOSED',closed_at=at(10));r['fills'].append({'at':at(10),'reason':'TP1_REFERENCE'})
        calculated=reproduce(bundle,'fixture-only');self.assertEqual(calculated['evaluated_until'],N.isoformat())
        self.assertEqual(bundle['results']['fixture-only']['reference_record']['status'],'OPEN')
    def test_reproduction_rejects_changed_input(self):
        r=record();bundle=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        key=bundle['results'][r['id']]['input_sha256'];bundle['inputs'][key]['bars'][0][2]=9999
        with self.assertRaisesRegex(ValueError,'REPLAY_INPUT_HASH'):reproduce(bundle,r['id'])
    def test_reproduction_rejects_changed_observation(self):
        r=record();bundle=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        bundle['results'][r['id']]['first_touches']['SL']=at(-3)
        with self.assertRaisesRegex(ValueError,'REPLAY_RESULT_MISMATCH'):reproduce(bundle,r['id'])
    def test_reproduction_rejects_changed_entry_assumptions(self):
        r=record();bundle=collect({'records':[r]},None,legacy(r),N,reader(evidence()['bars']))
        bundle['results'][r['id']]['reference_record']['entry']=101
        with self.assertRaisesRegex(ValueError,'ENTRY_LEVEL_PROVENANCE_MISMATCH'):reproduce(bundle,r['id'])
    def test_pure_audit_also_enforces_the_bounded_window(self):
        r=record();r['entered_at']=at(-301)
        with self.assertRaisesRegex(ValueError,'EXPOSURE_EXCEEDS_BOUNDED_HISTORY_WINDOW'):audit(r,evidence(),provenance(r),N)
    def test_overflow_is_unavailable_not_an_invalid_json_number(self):
        r=record();r.update(entry=1e-308,initial_sl=5e-309,tp1=2e-308,tp2=3e-308)
        with self.assertRaisesRegex(ValueError,'NONFINITE_REPLAY_RETURN'):audit(r,evidence(),provenance(r),N)
    def test_receive_time_and_historical_cutoff_are_separate(self):
        r=record();e=evidence();later=N+dt.timedelta(seconds=5);e['received_at']=later.isoformat()
        with self.assertRaisesRegex(ValueError,'INPUT_RECEIVE_CLOCK'):audit(r,e,provenance(r),N)
        out=audit(r,e,provenance(r),N,later);self.assertEqual(out['evaluated_until'],N.isoformat())
        e['bars'].append(row(0))
        with self.assertRaisesRegex(ValueError,'UNCLOSED_OR_FUTURE_BAR'):audit(r,e,provenance(r),N,N+dt.timedelta(hours=1))
if __name__=='__main__':unittest.main()
