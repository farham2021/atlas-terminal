import datetime as dt,json,unittest,subprocess,io,contextlib
from unittest.mock import patch
from test_v61_recovery_clock import snapshot,envelope
from atlas_feed_recovery import SCHEMAS
import atlas_observatory_recovery as r

N=dt.datetime(2026,12,20,12,53,tzinfo=dt.timezone.utc)
def radar(t,desk=False):
    at=dt.datetime.fromisoformat(t)
    close=at.replace(minute=at.minute//15*15,second=0,microsecond=0).isoformat()
    identity={'symbol':'TEST','venue':'TEST','contract':'TESTUSDT'}
    coverage={'targeted':1,'observed':1}
    if desk:
        return dict(coverage,status='CURRENT',mode='SHADOW_OBSERVATION_ONLY',generated_at=t,
                    checked_at=t,expected_close=close,execution_authorized=False,
                    rows=[dict(identity,closed_at=close,close=1)])
    return dict(schema=SCHEMAS[r.RADAR],mode='SHADOW',status='PARTIAL',generated_at=t,completed_at=t,
                broad_generated_at=t,coverage=coverage,
                rows=[dict(identity,status='OBSERVED',technical={'closed_at':close,'price':1})])

def payload(b,age=0):
    t=(N-dt.timedelta(seconds=age)).isoformat()
    if b==r.MARKET:
        return envelope({**snapshot(),'ts_utc':t})
    if b==r.RADAR:
        return envelope(radar(t))
    if b==r.DESK:
        return envelope({'schema':'ATLAS_V61_V1','generated_at':t,'fast_radar':radar(t,True),'health':{'market':{'status':'VERIFIED','at':t},'broad':{'status':'VERIFIED','at':t},'radar':{'status':'VERIFIED','at':t}},'policy':{'daily_min_bars':220,'rr_min':2,'production_parameter_changes':False},'forward':{'kind':'FORWARD_PAPER'},'execution_authorized':False})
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
            for age,accepted in [(ttl,key=='broad'),(ttl+1,False),(-1,False),(1,False)]:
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
        self.assertTrue(r.desk_current(payload(r.DESK,480),N))
        self.assertFalse(r.desk_current(payload(r.DESK,481),N))
        self.assertFalse(r.desk_current(payload(r.DESK,1200),N))
        self.assertFalse(r.desk_current(payload(r.DESK,1800),N-dt.timedelta(seconds=600)))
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

    def test_current_quarter_cannot_be_inferred_from_file_age(self):
        for age,ok in [(0,True),(480,True),(481,False),(600,False)]:
            e=payload(r.RADAR,age)
            self.assertEqual(r.input_status(e,r.RADAR,600,N)['current'],ok)
        self.assertEqual(r.input_status(payload(r.RADAR,601),r.RADAR,600,N)['reason'],'STALE_FEED')
        old=payload(r.RADAR,481)
        self.run_case({r.DESK:9},mutate=lambda b,e:old if b==r.RADAR and self.tick==0 else e)
        self.assertEqual(self.called,[(r.RADAR,0),(r.DESK,1)])

    def test_reject_missing_observations_duplicates_wrong_contract_clocks_and_prices(self):
        for bad in ('empty','duplicate','bad-close','future','price','source','naive','shape','count','mode'):
            p=radar(N.isoformat())
            row=p['rows'][0]
            if bad=='empty':p['rows']=[]
            if bad=='duplicate':
                p['rows']*=2
                p['coverage']={'targeted':2,'observed':2}
            if bad=='bad-close':row['technical']['closed_at']=N.isoformat()
            if bad=='future':p['completed_at']=(N+dt.timedelta(seconds=1)).isoformat()
            if bad=='price':row['technical']['price']=True
            if bad=='source':p['broad_generated_at']=(N-dt.timedelta(seconds=3601)).isoformat()
            if bad=='naive':row['technical']['closed_at']='2026-12-20T12:45:00'
            if bad=='shape':p['rows']=[None]
            if bad=='count':p['coverage']['observed']=False
            if bad=='mode':p['mode']='TRADE'
            self.assertFalse(r.input_status(envelope(p),r.RADAR,600,N)['current'],bad)

    def test_desk_proof_must_match_source_and_collect_time(self):
        for key,value in [('generated_at',(N-dt.timedelta(seconds=1)).isoformat()),('checked_at',None),
                          ('execution_authorized',True),('expected_close',N.isoformat()),('rows',[])]:
            p=json.loads(payload(r.DESK)['payload'])
            p['fast_radar'][key]=value
            self.assertFalse(r.desk_current(envelope(p),N),key)

    def test_delayed_desk_read_cannot_request_against_previous_quarter(self):
        current=[N]
        def read(b):
            if b==r.DESK:current[0]=N+dt.timedelta(minutes=7)
            return payload(b,99 if b==r.DESK else 0)
        with contextlib.redirect_stdout(io.StringIO()):
            status,_=r.recover(1500,read=read,dispatch=lambda b:self.fail(b),clock=lambda:current[0],waits=())
        self.assertFalse(status[r.RADAR])

    def test_stalled_radar_does_not_starve_an_independently_recovered_hour(self):
        status,attempted=self.run_case({r.RADAR:99,r.DESK:99,r.MARKET:1},result='ALREADY_RUNNING')
        self.assertEqual(self.called,[(r.MARKET,0),(r.RADAR,0),(r.DESK,3)])
        self.assertFalse(status[r.RADAR])
        self.assertEqual(attempted[r.DESK],'ALREADY_RUNNING')
        self.run_case({r.RADAR:99,r.DESK:99},result='COOLDOWN')
        self.assertEqual(self.called,[(r.RADAR,0),(r.DESK,0)])

    def test_recent_previous_quarter_can_release_only_an_independent_market_refresh(self):
        # A real 17:13 radar was under 200 seconds old at 17:17, but belonged to 17:00.
        def previous(b,e):return payload(b,481) if b==r.RADAR else e
        status,actions=self.run_case({r.DESK:99,r.MARKET:1},mutate=previous)
        self.assertEqual(self.called,[(r.MARKET,0),(r.RADAR,0),(r.DESK,3)])
        self.assertTrue(status[r.MARKET])
        self.assertFalse(status[r.RADAR])
        self.assertEqual(actions[r.DESK],'RECOVERY_REQUESTED_NOT_YET_VERIFIED')
        for result in ['COOLDOWN','ALREADY_RUNNING']:
            status,actions=self.run_case({r.DESK:99},result=result,mutate=previous)
            self.assertEqual(actions[r.DESK],result)
            self.assertFalse(status[r.RADAR])
        self.run_case({},mutate=previous)
        self.assertNotIn(r.DESK,dict(self.called))
        self.run_case({r.DESK:99},trigger='ATLAS V6.1 Adaptive Quant Observatory',mutate=previous)
        self.assertNotIn(r.DESK,dict(self.called))

    def test_same_hour_expired_desk_is_not_protected_by_an_old_quarter(self):
        for age,expected in [(1800,False),(1801,True)]:
            def stale(b,e):
                return payload(b,age) if b==r.DESK else payload(b,481) if b==r.RADAR else e
            self.run_case({},mutate=stale)
            self.assertEqual(r.DESK in dict(self.called),expected)

    def test_broken_recent_radar_is_not_evidence_of_a_boundary_rollover(self):
        for seconds in [0,481,601]:
            for bad in ('clock','future','price','digest'):
                def mutate(b,e):
                    if b!=r.RADAR:return e
                    e=payload(b,seconds);p=json.loads(e['payload'])
                    if bad=='digest':return dict(e,sha256='0'*64)
                    if bad=='clock':p['rows'][0]['technical']['closed_at']=(N-dt.timedelta(minutes=40)).isoformat()
                    if bad=='price':p['rows'][0]['technical']['price']=False
                    if bad=='future':p['completed_at']=(N+dt.timedelta(seconds=1)).isoformat()
                    return envelope(p)
                self.run_case({r.DESK:99},mutate=mutate)
                self.assertNotIn(r.DESK,dict(self.called),(seconds,bad))

    def test_market_expiring_during_catchup_read_fails_closed(self):
        clock=[N];requested=[]
        def read(b):
            if b==r.DESK:clock[0]=N+dt.timedelta(minutes=7)
            return payload(b,{r.DESK:7200,r.RADAR:481}.get(b,0))
        with contextlib.redirect_stdout(io.StringIO()):
            r.recover(1500,read=read,dispatch=lambda b:requested.append(b) or 'COOLDOWN',
                      clock=lambda:clock[0],waits=())
        self.assertEqual(requested,[r.RADAR])

    def test_no_market_catchup_on_current_desk_recursion_bad_hash_or_read_error(self):
        def missing(b,e):
            if b==r.DESK:raise OSError()
            return e
        for mutate in (missing,lambda b,e:dict(e,sha256='0'*64) if b==r.DESK else e,
                       lambda b,e:dict(e,sha256='0'*64) if b==r.RADAR else e):
            self.run_case({r.RADAR:99,r.DESK:99},mutate=mutate)
            self.assertEqual(self.called,[(r.RADAR,0)])
        self.run_case({r.RADAR:99})
        self.assertEqual(self.called,[(r.RADAR,0)])
        self.run_case({r.RADAR:99,r.DESK:99},trigger='ATLAS V6.1 Adaptive Quant Observatory')
        self.assertEqual(self.called,[(r.RADAR,0)])
        self.run_case({r.RADAR:99,r.DESK:99,r.MARKET:99})
        self.assertNotIn(r.DESK,dict(self.called))
