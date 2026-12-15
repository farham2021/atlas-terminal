import datetime as dt,hashlib,json,unittest
from atlas.research.radar_input import acquire
N=dt.datetime(2026,12,16,tzinfo=dt.timezone.utc)
def wrapped(at):
    p=json.dumps({'generated_at':at.isoformat(),'mode':'SHADOW','status':'PARTIAL'})
    return json.dumps({'schema':'ATLAS_SHADOW_V2','payload':p,'sha256':hashlib.sha256(p.encode()).hexdigest()}).encode()
class RadarInput(unittest.TestCase):
    def test_stale_then_new_artifact_preserves_exact_bytes(self):
        fresh=wrapped(N);data=iter([wrapped(N-dt.timedelta(hours=2)),fresh]);wait=[]
        raw,attempts=acquire(lambda:next(data),lambda:N,wait.append)
        self.assertEqual(raw,fresh);self.assertEqual(attempts,2);self.assertEqual(wait,[15])
    def test_permanent_stale_is_bounded_and_never_published(self):
        wait=[];calls=[]
        def load():calls.append(1);return wrapped(N-dt.timedelta(hours=2))
        with self.assertRaises(ValueError):acquire(load,lambda:N,wait.append)
        self.assertEqual(len(calls),4);self.assertEqual(sum(wait),105)
    def test_corrupt_hash_never_triggers_a_fallback_or_wait(self):
        value=json.loads(wrapped(N));value['sha256']='bad';wait=[]
        with self.assertRaises(ValueError):acquire(lambda:json.dumps(value).encode(),lambda:N,wait.append)
        self.assertEqual(wait,[])
    def test_transient_transport_failure_recovers(self):
        calls=[]
        def load():
            calls.append(1)
            if len(calls)==1:raise OSError('network')
            return wrapped(N)
        self.assertEqual(acquire(load,lambda:N,lambda _:None)[1],2)
if __name__=='__main__':unittest.main()
