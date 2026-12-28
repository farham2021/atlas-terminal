import datetime as dt,json,unittest,subprocess,io,contextlib
from unittest.mock import patch
from test_v61_recovery_clock import snapshot,envelope
from atlas_feed_recovery import SCHEMAS
import atlas_observatory_recovery as r

N=dt.datetime(2026,12,20,12,53,tzinfo=dt.timezone.utc)
def payload(b,age=0):
    t=(N-dt.timedelta(seconds=age)).isoformat()
    if b==r.MARKET:
        return envelope({**snapshot(),'ts_utc':t})
    if b==r.DESK:
        return envelope({'schema':'ATLAS_V61_V1','generated_at':t,'health':{'market':{'status':'VERIFIED','at':t},'broad':{'status':'VERIFIED','at':t},'radar':{'status':'VERIFIED','at':t}},'policy':{'daily_min_bars':220,'rr_min':2,'production_parameter_changes':False},'forward':{'kind':'FORWARD_PAPER'},'execution_authorized':False})
    return envelope({'schema':SCHEMAS[b],'generated_at':t})

class Pipeline(unittest.TestCase):
    def run_case(self,delays,trigger='',result='RECOVERY_REQUESTED_NOT_YET_VERIFIED',mutate=None):
        self.called=[];self.tick=0
        def read(b):
            e=payload(b,7200 if self.tick < delays.get(b,0) else 0)
            return mutate(b,e) if mutate else e
        def wait(_):self.tick+=1
        def request(b):
            self.called.append((b,self.tick));return result
        with contextlib.redirect_stdout(io.StringIO()):
            return r.recover(1500,trigger,read,request,lambda:N,wait,(1,1,1))
    def test_radar_preflight_only_requests_a_due_verified_broad_publisher(self):
        for age,expected in ((0,'FRESH'),(1800,'FRESH'),(1801,'COOLDOWN'),(5400,'COOLDOWN'),(-1,'FUTURE_FEED')):
            requests=[]
            def dispatch(branch):
                requests.append(branch)
                return 'COOLDOWN'
            self.assertEqual(r.prepare_radar_input(lambda b:payload(b,age),dispatch,lambda:N),expected)
            self.assertEqual(requests,[r.BROAD] if age>1800 else [])

    def test_radar_preflight_no_blind_dispatch_or_unsafe_fallback(self):
        def missing(branch):
            raise OSError()
        for read,expected in ((missing,'READ_FAILED'),(lambda b:dict(payload(b,5400),sha256='0'*64),'INVALID_FEED'),
                              (lambda b:payload(r.NEWS,5400),'INVALID_FEED')):
            self.assertEqual(r.prepare_radar_input(read,lambda b:self.fail(),lambda:N),expected)

    def test_desk_verifies_dependency_clocks_at_read_time(self):
        for key,ttl in [('radar',1200),('broad',7200)]:
            for age,accepted in [(ttl,True),(ttl+1,False),(-1,False),(1,False)]:
                p=json.loads(payload(r.DESK,30)['payload'])
                p['health'][key]['at']=(N-dt.timedelta(seconds=age)).isoformat()
                self.assertEqual(r.desk_current(envelope(p),N),accepted)
            p=json.loads(payload(r.DESK)['payload'])
            p['health'][key].pop('at')
            self.assertFalse(r.desk_current(envelope(p),N))

    def test_nonfinite_risk_floor_cannot_count_as_current(self):
        for value in (float('inf'),float('nan'),True,'2'):
            p=json.loads(payload(r.DESK)['payload'])
            p['policy']['rr_min']=value
            self.assertFalse(r.desk_current(envelope(p),N))

    def test_current_no_action(self):
        self.assertTrue(all(self.run_case({})[0].values()))
        self.assertEqual(self.called,[]);self.assertEqual(self.tick,0)
    def test_real_incident_order_and_bounded_dispatch(self):
        self.run_case({r.MARKET:2,r.BROAD:1,r.NEWS:1,r.RADAR:2,r.DESK:9})
        self.assertEqual(self.called,[(r.MARKET,0),(r.NEWS,0),(r.BROAD,0),(r.RADAR,1),(r.DESK,2)])
    def test_no_radar_or_desk_on_expired_broad(self):
        self.run_case({r.BROAD:99,r.RADAR:50,r.DESK:99})
        self.assertEqual(self.called,[(r.BROAD,0)]);self.assertEqual(self.tick,3)
    def test_no_reflexive_desk_dispatch(self):
        self.run_case({r.DESK:9},'ATLAS V6.1 Adaptive Quant Observatory')
        self.assertEqual(self.called,[])
    def test_stalled_publication_does_not_count_as_success(self):
        status,_=self.run_case({r.MARKET:9,r.DESK:9})
        self.assertFalse(status[r.MARKET]);self.assertEqual(self.called,[(r.MARKET,0)])
    def test_runs_and_cooldown_preserved(self):
        self.assertEqual(r.run_guard([],N),'REQUEST')
        for state,age,expected in [('completed',899,'COOLDOWN'),('completed',900,'REQUEST'),('in_progress',2000,'ALREADY_RUNNING'),('pending',2000,'ALREADY_RUNNING')]:
            self.assertEqual(r.run_guard([{'status':state,'createdAt':(N-dt.timedelta(seconds=age)).isoformat()}],N),expected)
        self.run_case({r.MARKET:9},result='COOLDOWN')
        self.assertEqual(self.tick,0)
    def test_corrupt_source_is_not_healthy(self):
        status,_=self.run_case({},mutate=lambda b,e:dict(e,sha256='0'*64) if b==r.RADAR else e)
        self.assertFalse(status[r.RADAR]);self.assertEqual(self.called,[(r.RADAR,0)])
    def test_desk_schema_hash_clock_cost_floor_and_mode(self):
        self.assertTrue(r.desk_current(payload(r.DESK,1200),N))
        self.assertTrue(r.desk_current(payload(r.DESK,1800),N-dt.timedelta(seconds=600)))
        self.assertFalse(r.desk_current(payload(r.DESK,1201),N))
        for e in (payload(r.DESK,1801),payload(r.DESK,-1),payload(r.NEWS),{},dict(payload(r.DESK),sha256='0'*64)):
            self.assertFalse(r.desk_current(e,N))
        p=json.loads(payload(r.DESK)['payload']);p['policy']['rr_min']=1.9
        self.assertFalse(r.desk_current(envelope(p),N))
    def test_desk_needs_current_market_source_and_verified_dependencies(self):
        p=json.loads(payload(r.DESK)['payload'])
        for k in ('market','broad','radar'):
            with self.subTest(source=k):
                p['health'][k]['status']='UNAVAILABLE'
                self.assertFalse(r.desk_current(envelope(p),N))
                p['health'][k]['status']='VERIFIED'
        for at in (N.replace(minute=0)-dt.timedelta(seconds=1),N+dt.timedelta(seconds=1)):
            p['health']['market']['at']=at.isoformat()
            self.assertFalse(r.desk_current(envelope(p),N))
        p.pop('health')
        self.assertFalse(r.desk_current(envelope(p),N))
    def test_desk_requests_once_when_recent_snapshot_still_has_unavailable_radar(self):
        def mutate(b,e):
            if b!=r.DESK:return e
            p=json.loads(e['payload']);p['health']['radar']['status']='UNAVAILABLE'
            return envelope(p)
        self.run_case({},mutate=mutate)
        self.assertEqual(self.called,[(r.DESK,0)])
    def test_news_publication_rechecked_while_waiting_for_other_inputs(self):
        status,_=self.run_case({r.MARKET:2,r.NEWS:1})
        self.assertTrue(status[r.NEWS])
        self.assertEqual(self.called,[(r.MARKET,0),(r.NEWS,0)])
    def test_git_object_selection_fixed_ref_and_size(self):
        sha=b'3'*40;out=json.dumps(payload(r.RADAR)).encode()
        with patch.object(r,'git',side_effect=[b'',sha,str(len(out)).encode(),out])as git:
            self.assertEqual(r.pinned_read(r.RADAR),payload(r.RADAR))
            self.assertEqual(git.call_args.args[1],sha.decode()+':latest.json')
        with patch.object(r,'git',side_effect=[b'',sha,b'17000000']):
            with self.assertRaisesRegex(ValueError,'INVALID_SIZE'):r.pinned_read(r.MARKET)
        with self.assertRaisesRegex(ValueError,'UNKNOWN_FEED'):r.pinned_read('main')
    def test_known_object_failure_does_not_fall_back_to_cache(self):
        with patch.object(r,'git',side_effect=[b'',b'a'*40,subprocess.CalledProcessError(1,['git'])]),patch.object(r.urllib.request,'urlopen') as get:
            with self.assertRaises(subprocess.CalledProcessError):r.pinned_read(r.MARKET)
            get.assert_not_called()
    def test_desk_guard_includes_active_production(self):
        with patch.object(r.subprocess,'check_output',side_effect=[b'[]',b'[{"status":"in_progress"}]']),patch.object(r.subprocess,'run') as run:
            self.assertEqual(r.request(r.DESK),'ALREADY_RUNNING')
            run.assert_not_called()
