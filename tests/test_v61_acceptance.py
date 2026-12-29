import datetime as dt,unittest
from atlas.v61.acceptance import assess
from atlas.v61.analytics import FX_REQUIRED,POLICY
N=dt.datetime(2026,12,18,tzinfo=dt.timezone.utc)
class MissionAcceptance(unittest.TestCase):
    def test_forward_acceptance_replays_metrics_costs_folds_and_bound_rates(self):
        from atlas.v61.acceptance import forward_blockers
        from atlas.v61.analytics import performance,walk_forward
        from atlas.v61.forward import new_journal
        from test_v61_funding_history import run,record,N as as_of
        from copy import deepcopy
        journal=new_journal(as_of-dt.timedelta(days=1))
        r=record()
        r.update(realized_pnl=0.,qty=1.,costs=0.,fills=[])
        journal.update(records=[r],generated_at=as_of.isoformat(),metrics=performance([r],1000.))
        s=dict(generated_at=as_of.isoformat(),forward=journal,funding_history=run(r=r),
               learning=walk_forward([],as_of=as_of))
        self.assertEqual(forward_blockers(s),['FUNDING_CASH_UNVERIFIED'])
        for key,value in [('status','RESEARCH_CANDIDATE'),('input_sha256','a'*64),('folds',[{}, {}, {}])]:
            altered=deepcopy(s);altered['learning'][key]=value
            self.assertIn('WALK_FORWARD_REPLAY_MISMATCH',forward_blockers(altered))
        for key in ['funding_cost_usd','observed_events','input_sha256']:
            altered=deepcopy(s)
            altered['funding_history']['results'][r['id']][key]=0
            self.assertIn('FUNDING_RATE_EVIDENCE_INCOMPLETE',forward_blockers(altered))
            self.assertIn('FUNDING_CASH_UNVERIFIED',forward_blockers(altered))
        mutated=deepcopy(s);mutated['forward']['records'][0]['entry']+=1
        self.assertIn('FUNDING_RATE_EVIDENCE_INCOMPLETE',forward_blockers(mutated))
        altered=deepcopy(s);altered['forward']['metrics']['realized_pnl']=.01
        self.assertIn('FORWARD_EVIDENCE_INVALID',forward_blockers(altered))
        for key,value in [('kind','DEMO'),('status','CLOSED')]:
            altered=deepcopy(s);altered['forward']['records'][0][key]=value
            self.assertIn('FORWARD_EVIDENCE_INVALID',forward_blockers(altered))

    def test_holdout_claim_does_not_override_explicit_missing_holdout(self):
        s,m=self.complete_evidence()
        s['learning']['guardrails']={'independent_holdout_still_required':True}
        self.assertIn('INDEPENDENT_HOLDOUT_NOT_PASSED',{b['code'] for b in assess(s,m,N)['blockers']})

    def complete_evidence(self):
        from atlas.v61.analytics import technical
        from atlas.v61.indicator_audit import reconcile
        raw=[[int((N-dt.timedelta(hours=250-i)).timestamp()*1000),100.,102.,98.,100.,10.] for i in range(250)]
        observed=technical(raw,'1H',N,'CI_ONLY','CI_ONLY-USDT')
        observed['indicator_audit']=reconcile(raw,'1H',N,observed,True)
        return ({'mtf':[{'symbol':'CI_ONLY','market':'PERPETUAL','timeframes':{'1H':observed}}],'policy':dict(POLICY),'execution_authorized':False,'x':'DEFERRED',
                 'category_evidence':{'groups':{k:{'ids':['fixture-only'],'received_at':N.isoformat()} for k in ('stablecoins','wrapped-tokens')}},
                 'health':{k:{'status':'VERIFIED','at':N.isoformat()} for k in ('market','radar','broad','news')},
                 'universe':{'global_top50':[{'global_rank':i,'price_status':'OBSERVED','price_at':N.isoformat()} for i in range(1,51)]},
                 'fx':{'rows':[{'covers':k,'data_class':'OBSERVED','price_toman':1,'captured_at':N.isoformat()} for k in FX_REQUIRED]},
                 'learning':{'status':'RESEARCH_CANDIDATE','folds':[{}, {}, {}],'input_sha256':'test-only','independent_holdout':{'status':'PASSED'},'production_parameters_changed':False},
                 'forward':{'metrics':{'reconciliation':'PASS'}}},
                {'phases':[{'phase':i,'status':'VERIFIED'} for i in range(6)]})
    def test_complete_supplied_evidence_is_reviewable_not_auto_approved(self):
        snapshot,manifest=self.complete_evidence();r=assess(snapshot,manifest,N)
        self.assertEqual(r['blockers'],[]);self.assertEqual(r['status'],'READY_FOR_FINAL_REVIEW')
        self.assertFalse(r['full_mission_approved'])
    def test_clocks_are_recomputed_and_assessment_does_not_mutate_trade_gate(self):
        import copy
        snapshot,manifest=self.complete_evidence();before=copy.deepcopy(snapshot)
        r=assess(snapshot,manifest,N+dt.timedelta(hours=3))
        self.assertEqual(snapshot,before)
        self.assertEqual(r['status'],'NOT_ACCEPTED')
        self.assertEqual(sum(b['code']=='FEED_NOT_CURRENT' for b in r['blockers']),4)
    def test_empty_inputs_never_approve(self):
        r=assess({}, {},N);self.assertEqual(r['status'],'NOT_ACCEPTED');self.assertFalse(r['full_mission_approved'])
    def test_manual_phase_labels_cannot_hide_open_work(self):
        phases=[{'phase':i,'status':'VERIFIED','open':['Unfinished requirement']} for i in range(6)]
        r=assess({}, {'phases':phases},N)
        self.assertEqual(len([b for b in r['blockers'] if b['code']=='OPEN']),6)
    def test_fake_health_label_cannot_refresh_clock(self):
        s={'health':{'market':{'status':'VERIFIED','at':(N-dt.timedelta(hours=2)).isoformat()}}}
        r=assess(s,{},N);self.assertIn({'code':'FEED_NOT_CURRENT','phase':1,'source':'market'},r['blockers'])
    def test_aggregate_fx_count_is_not_row_evidence(self):
        r=assess({'fx':{'effective':10,'rows':[]}}, {},N)
        self.assertTrue(any(b['code']=='EFFECTIVE_FX_INCOMPLETE' for b in r['blockers']))
    def test_candidate_learning_never_substitutes_for_independent_holdout(self):
        s={'learning':{'status':'RESEARCH_CANDIDATE','folds':[{}, {}, {}],'input_sha256':'test','production_parameters_changed':False}}
        r=assess(s,{},N)
        self.assertTrue(any(b['code']=='INDEPENDENT_HOLDOUT_NOT_PASSED' for b in r['blockers']))
        self.assertFalse(r['full_mission_approved'])
    def test_hash_metadata_alone_is_not_independent_indicator_evidence(self):
        s,m=self.complete_evidence();s['mtf'][0]['timeframes']['1H']['indicator_audit'].pop('frozen_evidence')
        r=assess(s,m,N)
        self.assertTrue(any(x['code']=='INDICATOR_AUDIT_NOT_VERIFIED' for x in r['blockers']))
    def test_reported_table_values_must_match_frozen_audit(self):
        s,m=self.complete_evidence();s['mtf'][0]['timeframes']['1H']['rsi14']=60
        r=assess(s,m,N)
        self.assertTrue(any(x['code']=='INDICATOR_AUDIT_NOT_VERIFIED' for x in r['blockers']))
if __name__=='__main__':unittest.main()
