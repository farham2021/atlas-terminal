"""Recovery must request current candles without weakening any trading gate."""
import copy,datetime as dt,hashlib,json,unittest
from atlas_feed_recovery import assess,SCHEMAS,assess_jev_preventive,JEV_PROACTIVE_REFRESH_SECONDS
UTC=dt.timezone.utc

def envelope(p):
 raw=json.dumps(p);return {'schema':p['schema'],'payload':raw,'sha256':hashlib.sha256(raw.encode()).hexdigest()}
def snapshot():
 p={'schema':'ATLAS_JEV_V3','status':'PARTIAL','ts_utc':'2026-12-20T12:51:16+00:00','assets':[]}
 for symbol in ('BTC','ETH','SOL'):
  p['assets'].append({'symbol':symbol,'source':'OKX_SWAP','candle_closed_at':'2026-12-20T12:00:00+00:00','timeframes':{'1h':{'closed_at':'2026-12-20T12:00:00+00:00','source':'OKX_SWAP','status':'OK','price':100},'4h':{'closed_at':'2026-12-20T12:00:00+00:00','source':'OKX_SWAP','status':'OK','price':100}}})
 return p

class RecoveryClockTests(unittest.TestCase):
 def test_actual_boundary_shape_is_not_fresh_even_inside_age_ttl(self):
  now=dt.datetime(2026,12,20,13,15,tzinfo=UTC);r=assess(envelope(snapshot()),'atlas-jev-feed',2700,now)
  self.assertLess(r['age_seconds'],2700);self.assertFalse(r['current']);self.assertEqual(r['reason'],'CURRENT_CLOSED_CANDLE_MISSING')
 def test_same_input_current_before_boundary_and_stale_after_boundary(self):
  e=envelope(snapshot());before=dt.datetime(2026,12,20,12,59,tzinfo=UTC)
  self.assertTrue(assess(e,'atlas-jev-feed',2700,before)['current'])
  self.assertFalse(assess(e,'atlas-jev-feed',2700,before+dt.timedelta(minutes=1))['current'])
 def test_missing_current_4h_requests_refresh_even_with_current_1h(self):
  p=snapshot();p['ts_utc']='2026-12-20T16:05:00+00:00'
  for a in p['assets']:a['timeframes']['1h']['closed_at']='2026-12-20T16:00:00+00:00'
  r=assess(envelope(p),'atlas-jev-feed',2700,dt.datetime(2026,12,20,16,6,tzinfo=UTC));self.assertFalse(r['current'])
 def test_complete_recovery_is_fresh_and_does_not_authorize_trading(self):
  p=snapshot();p['ts_utc']='2026-12-20T13:15:00+00:00'
  for a in p['assets']:a['timeframes']['1h']['closed_at']='2026-12-20T13:00:00+00:00'
  p['assets'].append({'symbol':'GRAM','status':'SHORT_HISTORY'})
  before=copy.deepcopy(p);r=assess(envelope(p),'atlas-jev-feed',2700,dt.datetime(2026,12,20,13,16,tzinfo=UTC))
  self.assertTrue(r['current']);self.assertFalse(r['execution_authorized']);self.assertEqual(p,before)
 def test_hash_schema_future_and_old_time_fail_closed(self):
  now=dt.datetime(2026,12,20,12,59,tzinfo=UTC);e=envelope(snapshot())
  for bad in ({**e,'sha256':'0'*64},{**e,'schema':'BAD'},envelope({**snapshot(),'ts_utc':'2026-12-21T00:00:00+00:00'}),envelope({**snapshot(),'ts_utc':'2026-12-19T00:00:00+00:00'})):
   self.assertFalse(assess(bad,'atlas-jev-feed',2700,now)['current'])
 def test_other_feeds_preserve_schema_and_original_age_ttl(self):
  now=dt.datetime(2026,12,20,13,tzinfo=UTC)
  for branch,schema in SCHEMAS.items():
   if branch=='atlas-jev-feed':continue
   e=envelope({'schema':schema,'generated_at':'2026-12-20T12:50:00+00:00'})
   self.assertTrue(assess(e,branch,600,now)['current']);self.assertFalse(assess(e,branch,599,now)['current'])
 def test_no_naive_clock_unknown_source_or_empty_payload_is_accepted(self):
  for e,b,m,n in [({},'atlas-jev-feed',2700,dt.datetime.now(UTC)),(envelope(snapshot()),'unknown',2700,dt.datetime.now(UTC)),(envelope(snapshot()),'atlas-jev-feed',True,dt.datetime.now(UTC)),(envelope(snapshot()),'atlas-jev-feed',2700,dt.datetime.now())]:
   self.assertFalse(assess(e,b,m,n)['current'])

 def test_preventive_refresh_happens_before_warning_threshold(self):
  p=snapshot();p['ts_utc']='2026-12-20T12:05:00+00:00'
  t=dt.datetime(2026,12,20,12,30,tzinfo=UTC)
  self.assertEqual(JEV_PROACTIVE_REFRESH_SECONDS,1500)
  fresh=assess_jev_preventive(envelope(p),t)
  self.assertTrue(fresh['current']);self.assertFalse(fresh['execution_authorized'])
  old=assess_jev_preventive(envelope(p),t+dt.timedelta(seconds=1))
  self.assertEqual(old['reason'],'STALE_FEED');self.assertFalse(old['execution_authorized'])
 def test_four_hour_reference_must_be_valid_not_just_parent_clock(self):
  now=dt.datetime(2026,12,20,12,59,tzinfo=UTC)
  for mutation in ('missing','wrong-source','bad-status','wrong-clock'):
   p=snapshot();f=p['assets'][0]['timeframes']['4h']
   if mutation=='missing': del p['assets'][0]['timeframes']['4h']
   elif mutation=='wrong-source': f['source']='OTHER'
   elif mutation=='bad-status': f['status']='UNAVAILABLE'
   else: f['closed_at']='2026-12-20T08:00:00+00:00'
   self.assertEqual(assess_jev_preventive(envelope(p),now)['reason'],'CURRENT_CLOSED_CANDLE_MISSING')

if __name__=='__main__':unittest.main()
