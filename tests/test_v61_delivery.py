import datetime as dt,unittest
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
    def test_packet_membership_matches_complete_untruncated_text(self):
        rows=[self.event(i,'🟢'*1000+str(i)) for i in range(8)]
        batches=packets(rows)
        self.assertEqual([e['id'] for batch,_ in batches for e in batch],[str(i) for i in range(8)])
        for batch,text in batches:
            self.assertLessEqual(len(text.encode('utf-16-le'))//2,3500)
            self.assertEqual(text,'\n\n'.join(e['text'] for e in batch))
    def test_oversized_event_is_not_silently_truncated(self):
        with self.assertRaises(ValueError):packets([self.event(1,'x'*3501)])
if __name__=='__main__':unittest.main()
