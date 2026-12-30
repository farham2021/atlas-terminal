import datetime as dt,unittest
import contextlib,io,json,pathlib,tempfile,types
from unittest.mock import patch
from atlas.v61 import delivery
from atlas.v61.forward import advance as journal
from atlas.v61.service_observations import advance as observe
from atlas.v61.analytics import envelope,POLICY,boundary
from atlas.v61.reference_gate import check
from test_v61 import asset
from atlas.v61.delivery import candidates,queued_events,packets
N=dt.datetime(2026,12,15,tzinfo=dt.timezone.utc)
class Delivery(unittest.TestCase):
    def event(self,i,text='پیام'):
        return {'id':str(i),'symbol':'BTC','type':'RESEARCH_REVIEW','text':text}
    def test_all_transitions_preserved_beyond_eight(self):
        p={'generated_at':N.isoformat(),'diagnostics':[{'symbol':str(i),'state':'REVIEW'} for i in range(12)]}
        self.assertEqual(len(candidates(p,{})),12)
    def test_deferred_queue_survives_next_cycle_without_new_transition(self):
        pending,_=queued_events([self.event(i) for i in range(12)],{},N)
        later,expired=queued_events([],pending,N+dt.timedelta(minutes=1))
        claimed={str(i) for i in range(8)}
        self.assertEqual(len([e for k,e in later.items() if k not in claimed]),4)
        self.assertEqual(expired,0)
    def test_repeated_discovery_cannot_extend_ttl(self):
        e=self.event(1);pending,_=queued_events([e],{},N)
        later,expired=queued_events([e],pending,N+dt.timedelta(minutes=31))
        self.assertEqual(later,{})
        self.assertEqual(expired,1)
    def test_withdrawal_supersedes_unsent_review(self):
        review=self.event(1);pending,_=queued_events([review],{},N)
        withdrawal={**review,'id':'withdraw','type':'REVIEW_WITHDRAWN'}
        pending,_=queued_events([withdrawal],pending,N)
        self.assertEqual(list(pending),['withdraw'])
        current={'generated_at':N.isoformat(),'diagnostics':[]}
        previous={'diagnostics':[{'symbol':'BTC','state':'REVIEW'}]}
        self.assertEqual(candidates(current,previous)[0]['type'],'REVIEW_WITHDRAWN')
    def test_packet_membership_matches_complete_untruncated_text(self):
        rows=[self.event(i,'🟢'*1000+str(i)) for i in range(8)]
        batches=packets(rows)
        self.assertEqual([e['id'] for batch,_ in batches for e in batch],[str(i) for i in range(8)])
        for batch,text in batches:
            self.assertLessEqual(len(text.encode('utf-16-le'))//2,3500)
            self.assertEqual(text,'\n\n'.join(e['text'] for e in batch))
    def test_oversized_event_is_not_silently_truncated(self):
        with self.assertRaises(ValueError):packets([self.event(1,'x'*3501)])
    def delivery_fixture(self,names):
        moment=dt.datetime.now(dt.timezone.utc)
        now=moment.isoformat()
        base={'schema':'ATLAS_V61_V1','generated_at':now,'diagnostics':[],'execution_authorized':False,
              'health':{'market':{'status':'VERIFIED','at':now}},'policy':dict(POLICY)}
        rows=[]
        for name in names:
            a=asset();a['symbol']=name
            for field,tf in [('1d','1D'),('1h','1H'),('4h','4H')]:
                a['timeframes'][field]['closed_at']=boundary(moment,tf).isoformat()
            a['candle_closed_at']=a['timeframes']['4h']['closed_at'];rows.append(a)
        src={'assets':rows,'schema':'ATLAS_JEV_V3','ts_utc':now,'status':'PARTIAL'}
        return base,{**base,'diagnostics':[check(a,src,moment) for a in rows]}

    def test_review_expired_or_rejected_never_reaches_notifications(self):
        base,current=self.delivery_fixture(['BTC'])
        moment=dt.datetime.fromisoformat(current['generated_at'])
        e=self.event(1)
        self.assertTrue(delivery.still_valid(e,current,moment))
        self.assertFalse(delivery.still_valid(e,current,moment+dt.timedelta(hours=1)))
        d=current['diagnostics'][0]
        d['reference_rr_net']=1.999
        self.assertFalse(delivery.still_valid(e,current,moment))
        with tempfile.TemporaryDirectory() as tmp:
            self.run_delivery(pathlib.Path(tmp),current,base,lambda *_:self.fail('Invalid review sent'))
        self.assertTrue(delivery.still_valid(dict(e,type='PAPER_CLOSED'),current,moment))

    def run_delivery(self,root,current,previous,send):
        moment=dt.datetime.fromisoformat(current['generated_at'])
        before=moment-dt.timedelta(seconds=1)
        previous={**previous,'generated_at':before.isoformat(),'forward':journal(None,{},[],before)}
        previous['service_observations']=observe(None,previous,before)
        current={**current,'forward':journal(previous['forward'],{},[],moment)}
        current['service_observations']=observe(previous['service_observations'],current,moment)
        stage=root/'stage';stage.mkdir(exist_ok=True)
        path=stage/'current.json';old=stage/'previous.json'
        path.write_text(json.dumps(envelope(current)));old.write_text(json.dumps(envelope(previous)))
        (root/'latest.json').write_bytes(old.read_bytes())
        (stage/'service-observations.json').write_text(json.dumps(current['service_observations']))
        with patch('sys.argv',['delivery','--current',str(path),'--previous',str(old),'--repo',str(root)]),patch.object(delivery,'configured',lambda c:('test',) if c=='telegram' else None),patch.object(delivery,'send',send),patch.object(delivery.subprocess,'run',return_value=types.SimpleNamespace(returncode=0)),contextlib.redirect_stdout(io.StringIO()):
            delivery.main()
    def test_real_coordinator_defers_then_sends_without_losing_events(self):
        base,current=self.delivery_fixture([str(i) for i in range(12)]);sent=[]
        def send(c,cfg,text):sent.append(text);return 'API_ACKNOWLEDGED',str(len(sent))
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);self.run_delivery(root,current,base,send)
            claims=json.loads((root/'delivery-claims.json').read_text())
            self.assertEqual(len(claims['claims']),8)
            self.run_delivery(root,current,current,send)
            claims=json.loads((root/'delivery-claims.json').read_text())
            self.assertEqual(len(claims['claims']),12)
            self.assertTrue(all(v['status']=='API_ACKNOWLEDGED' for v in claims['claims'].values()))
    def test_ambiguous_send_is_not_automatically_retried(self):
        base,current=self.delivery_fixture(['BTC']);sent=[]
        def send(*args):sent.append(1);return 'UNCONFIRMED',None
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp);self.run_delivery(root,current,base,send);self.run_delivery(root,current,base,send)
            self.assertEqual(len(sent),1)
if __name__=='__main__':unittest.main()
