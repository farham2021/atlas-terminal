import datetime as dt,json,os,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from atlas.v61.analytics import envelope,UTC
from atlas.v61 import radar_refresh as radar
from atlas.v61.reliability import acquire

N=dt.datetime(2026,12,26,20,17,tzinfo=UTC)
SHA='c'*40
def ago(t):return (N-dt.timedelta(seconds=t)).isoformat()
def source(age=50):
    return {'schema':radar.SCHEMA,'status':'PARTIAL','mode':'SHADOW',
            'completed_at':ago(age-2),'generated_at':ago(age),
            'broad_generated_at':ago(age+300),'coverage':{'observed':1,'targeted':1},
            'rows':[{'status':'OBSERVED','venue':'OKX_SWAP','symbol':'TEST','contract':'TEST-USDT-SWAP',
                     'technical':{'closed_at':ago(120),'price':11,'rvol_quote':3}}]}

class Radar(unittest.TestCase):
    def retry(self,item,state=None,original=None):
        return radar.recheck(original or {},state or {},N,lambda:(SHA,item),lambda:N)
    def test_current_snapshot_needs_no_git_io(self):
        p=source()
        q,s=radar.recheck(p,{'radar_recheck':{'status':'REJECTED'}},N,lambda:self.fail())
        self.assertEqual(q,p)
        self.assertNotIn('radar_recheck',s)
    def test_stale_transports_then_verified_commit_preserves_http_history(self):
        p,t=acquire('feed','latest.json',radar.SCHEMA,1200,N,lambda *_:envelope(source(1201)),
                    previous={'successful_cycles':2,'failed_cycles':1},sleep=lambda _:None)
        self.assertIsNone(p)
        q,s=self.retry(envelope(source()),t)
        self.assertEqual(q,source())
        self.assertEqual(s['successful_cycles'],2)
        self.assertEqual(s['failed_cycles'],2)
        self.assertEqual(s['success_rate'],.5)
        self.assertEqual(s['radar_recheck']['commit'],SHA)
        self.assertEqual(len(s['attempts']),4)
        self.assertEqual(s['last_payload_at'],ago(50))
    def test_within_ttl_still_requires_actual_current_quarter(self):
        p=source(800);p['rows'][0]['technical']['closed_at']=ago(1020)
        v=radar.report(p,{},N)
        self.assertEqual(v['status'],'CURRENT_CLOSED_BAR_MISSING')
        self.assertFalse(v['rows'])
        q,s=self.retry(envelope(source()),original=p)
        self.assertEqual(radar.report(q,s,N)['status'],'CURRENT')
        self.assertEqual(radar.report(q,s,N+dt.timedelta(minutes=14))['rows'],[])
    def test_source_age_not_refreshed_by_checkout(self):
        for age in (1201,-1):
            p,s=self.retry(envelope(source(age)))
            self.assertFalse(p)
            self.assertEqual(s['radar_recheck']['code'],'STALE')
        self.assertTrue(self.retry(envelope(source(1200)))[0])
    def test_invalid_envelope_or_corrupt_hash_isolated(self):
        for item in ({},None,{**envelope(source()),'sha256':'0'*64},envelope({'schema':'OTHER'})):
            self.assertFalse(self.retry(item)[0])
    def test_content_cannot_claim_unobserved_rows(self):
        for kwargs in ({'mode':'TRADE'},{'rows':[]},{'rows':[None]},{'coverage':{'observed':True,'targeted':1}},
                       {'coverage':{'observed':2,'targeted':2}},{'broad_generated_at':ago(3651)},
                       {'broad_generated_at':ago(49)},{'completed_at':ago(-1)},{'status':'UNAVAILABLE'}):
            self.assertFalse(self.retry(envelope({**source(),**kwargs}))[0])
    def test_previous_watermark_and_offset_equivalent_clock(self):
        self.assertEqual(self.retry(envelope(source()),{'last_payload_at':ago(40)})[1]['radar_recheck']['code'],'ROLLBACK')
        state={'last_payload_at':'2026-12-26T21:16:10+01:00','last_payload_sha256':'1'*64}
        self.assertEqual(self.retry(envelope(source()),state)[1]['radar_recheck']['code'],'CONFLICT')
    def test_conflicting_sources_quarantined(self):
        original=source(800);modified={**original,'status':'OK'}
        p,s=self.retry(envelope(modified),original=original)
        self.assertFalse(p)
        self.assertEqual(s['radar_recheck']['code'],'CONFLICT')
    def test_network_rollback_conflict_across_retries(self):
        _,state=acquire('feed','x',radar.SCHEMA,1200,N,lambda *_:envelope(source()))
        p,s=acquire('feed','x',radar.SCHEMA,1200,N,lambda *_:envelope({**source(),'status':'OK'}),state,sleep=lambda _:None)
        self.assertIsNone(p)
        self.assertEqual({a['code'] for a in s['attempts']},{'CONFLICT'})
    def test_failed_checkout_never_invents_data_or_leaks_errors(self):
        def fail():raise OSError('private string')
        q,t=radar.recheck({}, {},N,fail)
        self.assertFalse(q)
        self.assertNotIn('private',str(t))
        p=source(650)
        self.assertEqual(radar.recheck(p,{},N,fail)[0],p)
        self.assertFalse(radar.report(p,{},N+dt.timedelta(seconds=551))['rows'])
    def test_invalid_prices_future_closes_and_null_rows(self):
        for update in ({'price':0},{'price':float('inf')},{'closed_at':ago(-1)},{'closed_at':None}):
            p=source();p['rows'][0]['technical'].update(update)
            self.assertFalse(radar.report(p,{},N)['rows'])
        self.assertFalse(radar.report(None,{},N)['rows'])
    def test_checkout_guarded_outside_ci(self):
        with patch.dict(os.environ,{'GITHUB_ACTIONS':'false'}),patch.object(subprocess,'check_output') as cmd:
            with self.assertRaisesRegex(ValueError,'NOT_COLLECTOR'):radar.checkout_radar()
            cmd.assert_not_called()
    def test_artifact_uses_exact_commit_without_switching_branch(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'farham2021/atlas-terminal'}):
            repo=Path(tmp)/'origin';local=Path(tmp)/'client'
            def git(*args):
                return subprocess.check_output(['git',*map(str,args)],stderr=subprocess.DEVNULL).decode().strip()
            git('init','-b','atlas-market-radar',repo)
            (repo/'latest.json').write_text(json.dumps(envelope(source())))
            git('-C',repo,'add','latest.json')
            git('-C',repo,'-c','user.name=test','-c','user.email=test@localhost','commit','-m','fixture')
            git('init','-b','untouched',local);git('-C',local,'remote','add','origin',repo)
            before=os.getcwd()
            try:
                os.chdir(local);sha,e=radar.checkout_radar()
                self.assertEqual(sha,git('-C',repo,'rev-parse','HEAD'))
                self.assertEqual(e,envelope(source()))
                self.assertEqual(git('symbolic-ref','HEAD'),'refs/heads/untouched')
                self.assertFalse(Path('latest.json').exists())
            finally:os.chdir(before)
