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
        r.update(realized_pnl=0.,qty=1.,remaining_qty=1.,costs=0.,fills=[],sl=r['initial_sl'],
                 tp1_taken=False,cost_model=dict(roundtrip_bps=18,funding='NOT_OBSERVED_NOT_ZERO',
                                                 not_actual_fills=True))
        journal.update(records=[r],generated_at=as_of.isoformat(),metrics=performance([r],1000.))
        s=dict(execution_authorized=False,generated_at=as_of.isoformat(),forward=journal,funding_history=run(r=r),
               learning=walk_forward([],as_of=as_of))
        self.assertEqual(forward_blockers(s),['FUNDING_CASH_UNVERIFIED'])
        later=as_of+dt.timedelta(seconds=5)
        future={**s,'generated_at':later.isoformat(),'funding_history':run(r=r,now=later)}
        self.assertIn('FUNDING_RATE_EVIDENCE_INCOMPLETE',forward_blockers(future))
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
                 'universe':{'global_top50':[{'id':str(i),'global_rank':i,'price_usd':1.,'price_status':'OBSERVED','price_at':N.isoformat()} for i in range(1,51)]},
                 'fx':{'rows':[{'covers':k,'data_class':'OBSERVED','price_toman':1,'captured_at':N.isoformat()} for k in FX_REQUIRED]},
                 'learning':{'status':'RESEARCH_CANDIDATE','folds':[{}, {}, {}],'input_sha256':'test-only','independent_holdout':{'status':'PASSED'},'production_parameters_changed':False},
                 'forward':{'metrics':{'reconciliation':'PASS'}}},
                {'phases':[{'phase':i,'status':'VERIFIED'} for i in range(6)]})
    def test_missing_or_legacy_schema_cannot_skip_runtime_evidence(self):
        # The old fixture looked complete only because it omitted the schema.
        snapshot,manifest=self.complete_evidence()
        for schema in (None,'LEGACY','ATLAS_V61_V1'):
            if schema:snapshot['schema']=schema
            report=assess(snapshot,manifest,N)
            codes={b['code'] for b in report['blockers']}
            self.assertEqual(report['status'],'NOT_ACCEPTED')
            self.assertFalse(report['full_mission_approved'])
            self.assertEqual('SNAPSHOT_SCHEMA_INVALID' in codes,schema!='ATLAS_V61_V1')
            self.assertTrue({'SERVICE_HISTORY_NOT_VERIFIED','FORWARD_EVIDENCE_INVALID',
                             'JEV_SELECTED_FRAMES_NOT_RECONCILED','CLOSED_BARS_NOT_CURRENT',
                             'INDEPENDENT_HOLDOUT_NOT_PASSED','PHASE_EVIDENCE_MISSING'}<=codes)
    def test_manifest_policy_and_phase_types_are_explicit(self):
        import json
        from pathlib import Path
        manifest=json.loads((Path(__file__).resolve().parents[1]/'ops/v7-acceptance.json').read_text())
        def codes(m):return {b['code'] for b in assess({},m,N)['blockers']}
        self.assertNotIn('ACCEPTANCE_MANIFEST_INVALID',codes(manifest))
        for change in (dict(minimum_rr=1.99),dict(minimum_rr='2'),dict(minimum_daily_bars=219),
                       dict(real_orders=0),dict(x='ON'),dict(automatic_production_parameter_changes=True),
                       dict(independent_labs=None)):
            self.assertIn('ACCEPTANCE_MANIFEST_INVALID',
                          codes(dict(manifest,policy={**manifest['policy'],**change})))
        for change in (dict(schema=''),dict(full_mission_approved=True),dict(policy=[])):
            self.assertIn('ACCEPTANCE_MANIFEST_INVALID',codes({**manifest,**change}))
        for bad in (None,{},[{},1],[dict(phase=False)]+manifest['phases'][1:],
                    [manifest['phases'][1]]+manifest['phases'][1:]):
            self.assertIn('INCOMPLETE_PHASE_INVENTORY',codes(dict(manifest,phases=bad)))
        manifest['phases'][0]['open']=None
        self.assertIn('PHASE_INVENTORY_INVALID',codes(manifest))
    def test_snapshot_boundaries_and_malformed_nested_data(self):
        s,m=self.complete_evidence()
        s.update(schema='ATLAS_V61_V1',generated_at=N.isoformat(),mode='RESEARCH_AND_FORWARD_PAPER_ONLY')
        def codes(**change):return {b['code'] for b in assess({**s,**change},m,N)['blockers']}
        self.assertFalse({'POLICY_NOT_VERIFIED','OPERATING_CONSTRAINTS','SNAPSHOT_NOT_CURRENT'} & codes())
        for change in (dict(rr_min=float('nan')),dict(rr_min='2'),dict(rr_min=1.99),
                       dict(daily_min_bars=220.),dict(daily_min_bars=219),dict(roundtrip_bps=0)):
            self.assertIn('POLICY_NOT_VERIFIED',codes(policy={**s['policy'],**change}))
        for change in (dict(mode='LIVE'),dict(execution_authorized=0),dict(x=None)):
            self.assertIn('OPERATING_CONSTRAINTS',codes(**change))
        for delay in (-1,1801):
            self.assertIn('SNAPSHOT_NOT_CURRENT',codes(generated_at=(N-dt.timedelta(seconds=delay)).isoformat()))
        for change in (dict(mtf=[None]),dict(health=[1]),dict(fx={'rows':None})):
            self.assertIn('SNAPSHOT_EVIDENCE_INVALID',codes(**change))
        for flag in (None,0,'false',True):
            s['learning']['guardrails']={'independent_holdout_still_required':flag}
            self.assertIn('INDEPENDENT_HOLDOUT_NOT_PASSED',codes())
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
    def test_price_coverage_requires_unique_members_and_current_numeric_quotes(self):
        snapshot,manifest=self.complete_evidence()
        snapshot['generated_at']=N.isoformat()
        rows=snapshot['universe']['global_top50']
        original=rows[0]
        def blocked():
            return 'GLOBAL_RANK_OR_PRICE_COVERAGE' in {b['code'] for b in assess(snapshot,manifest,N+dt.timedelta(seconds=2))['blockers']}
        self.assertFalse(blocked())
        for change in [dict(global_rank=True),dict(global_rank=2),dict(id='2'),dict(id=' '),
                       dict(price_at=(N+dt.timedelta(seconds=1)).isoformat()),
                       dict(price_at=(N-dt.timedelta(seconds=3599)).isoformat()),
                       *(dict(price_usd=v) for v in (None,0,-1,'2',True,float('inf'),float('nan')))]:
            with self.subTest(change=change):
                rows[0]={**original,**change}
                self.assertTrue(blocked())
    def test_effective_rates_must_be_valid_at_publication_and_review(self):
        snapshot,manifest=self.complete_evidence()
        snapshot['generated_at']=N.isoformat()
        row=snapshot['fx']['rows'][1]
        row.update(data_class='COMPUTED',inputs_at=[N.isoformat(),'2026-12-14'])
        def blocked():
            return 'EFFECTIVE_FX_INCOMPLETE' in {b['code'] for b in assess(snapshot,manifest,N+dt.timedelta(seconds=2))['blockers']}
        self.assertFalse(blocked())
        for value in ('2026-12-13','2026-12-19','2026-11-31',None,
                      (N-dt.timedelta(seconds=7199)).isoformat(),(N+dt.timedelta(seconds=1)).isoformat()):
            row['inputs_at']=[value]
            self.assertTrue(blocked())
        row.pop('inputs_at')
        row['captured_at']=(N+dt.timedelta(seconds=1)).isoformat()
        self.assertTrue(blocked())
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
