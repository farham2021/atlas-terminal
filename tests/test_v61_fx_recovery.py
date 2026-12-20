import copy,datetime as dt,unittest
from atlas.v61.fx_recovery import combine,recover,NERKHARA_URL,NOBITEX,WALLEX
from atlas.v61.analytics import FX_REQUIRED
N=dt.datetime(2026,12,20,12,tzinfo=dt.timezone.utc)
def at(seconds=0):return (N+dt.timedelta(seconds=seconds)).isoformat()
def rows(seconds=0):
 return [{'symbol':s,'source':'TEST','price_toman':100.,'price':1000.,'unit':'IRR','captured_at':at(seconds),'derived':False} for s in FX_REQUIRED if s not in ('EUR_IRR','AED_IRR','TRY_IRR')]
def rates():return [{'base':'USD','quote':s,'date':N.date().isoformat(),'rate':v} for s,v in [('EUR',.9),('AED',3.67),('TRY',40.)]]
def provider():
 items=[]
 for native in ('usd','eur','aed','try','gold-18k','coin-emami','coin-bahar-azadi','coin-half','coin-quarter'):
  items.append({'id':native,'unit':'IRT','stale':False,'price':100000.,'method':'derived' if native in ('eur','aed','try') else 'average','sources':2,'updated_utc':at(),'spread_pct':1.})
 return {'api':'nerkhara/v1','generated_utc':at(),'items':items}
class FxRecovery(unittest.TestCase):
 def test_valid_cached_fx_survives_analysis_transport_outage_without_clock_renewal(self):
  old=combine(rows(-3600),[],rates(),N);before=copy.deepcopy(old)
  out,t=recover([],old,rates(),N,lambda *_:self.fail('No request needed'))
  self.assertEqual(out['effective'],10);self.assertEqual(out['direct'],7);self.assertEqual(t['requests_used'],0)
  self.assertTrue(all(r['captured_at']==at(-3600) for r in out['rows']));self.assertEqual(old,before)
  self.assertNotIn('last_provider_success_at',t)
 def test_expired_cached_quotes_are_not_live_and_budget_is_three(self):
  old=combine(rows(-7201),[],rates(),N);calls=[]
  def read(url,_):calls.append(url);raise OSError('private diagnostic must not escape')
  out,t=recover([],old,rates(),N,read)
  self.assertEqual(out['effective'],0);self.assertEqual(t['requests_used'],3)
  self.assertEqual(calls,[NERKHARA_URL,NOBITEX,WALLEX]);self.assertNotIn('private diagnostic',str(t))
  self.assertTrue(all(r['data_class']=='STALE' for r in out['rows']))
 def test_direct_provider_plus_canonical_usdt_parser_recovers_ten(self):
  def read(url,_):
   if url==NERKHARA_URL:return provider()
   if url==NOBITEX:return {'status':'ok','lastTradePrice':'1000000','lastUpdate':N.timestamp()*1000}
   self.fail(url)
  out,t=recover([],None,rates(),N,read)
  self.assertEqual((out['effective'],out['direct'],out['computed']),(10,7,3));self.assertEqual(t['requests_used'],2)
  self.assertEqual(t['last_provider_success_at'],at());self.assertEqual(next(r for r in out['rows'] if r['symbol']=='USDT_IRR')['source'],'NOBITEX')
 def test_wrong_primary_pair_cannot_count_and_secondary_pair_is_exact(self):
  def read(url,_):
   if url==NERKHARA_URL:return provider()
   if url==NOBITEX:return {'status':'ok','lastTradePrice':1000000,'lastUpdate':N.timestamp()*1000-300001}
   return {'success':True,'result':{'symbols':{'USDTTMN':{'symbol':'USDTTMN','stats':{'lastPrice':100000}}}}}
  out,t=recover([],None,rates(),N,read)
  self.assertEqual(out['effective'],10);self.assertEqual(t['requests_used'],3)
  q=next(r for r in out['rows'] if r['symbol']=='USDT_IRR');self.assertEqual(q['source'],'WALLEX');self.assertIn('unverified',q['timestamp_type'])
 def test_same_source_clock_conflict_is_quarantined(self):
  original=rows();bad=copy.deepcopy(original);bad[0]['price_toman']=101;bad[0]['price']=1010
  out=combine(bad,original,rates(),N)
  self.assertLess(out['effective'],10);self.assertTrue(out['conflicts'])
  usd=next(r for r in out['rows'] if r.get('covers')=='USD_IRR');self.assertEqual(usd['data_class'],'INVALID')
 def test_newest_same_source_quote_wins_without_rollback(self):
  old=rows(-60);current=rows();out=combine(old,current,rates(),N)
  self.assertEqual(out['effective'],10);self.assertTrue(all(r['captured_at']==at() for r in out['rows']))
 def test_direct_observation_is_separate_from_computed_reference(self):
  old=combine(rows(),[],rates(),N)
  newer={'symbol':'EUR_IRR','source':'TEST_EUR','price_toman':110.,'unit':'IRR','captured_at':at(),'derived':False}
  out=combine([newer],old['rows'],rates(),N)
  self.assertEqual((out['effective'],out['direct'],out['computed']),(10,8,2))
 def test_future_and_malformed_input_clocks_never_count(self):
  future=rows(1);out=combine(future,[],rates(),N);self.assertEqual(out['effective'],0)
  bad=rows();bad[0]['inputs_at']=['2026-99-99'];out=combine(bad,[],rates(),N)
  self.assertLess(out['effective'],10);self.assertTrue(any(r['data_class']=='INVALID' for r in out['rows']))
 def test_no_blending_or_mutation_of_analysis_plane(self):
  original=rows();before=copy.deepcopy(original)
  out,t=recover(original,None,rates(),N,lambda *_:self.fail('No network needed'))
  self.assertEqual(original,before);self.assertIn('NOT_CANONICAL_TRADE_GATE',out['evidence_plane'])
  self.assertNotIn('assets',out);self.assertNotIn('execution_authorized',out)
 def test_backoff_is_bounded_and_recovery_timing_is_recorded(self):
  def fail(*_):raise OSError()
  _,failed=recover([],None,rates(),N,fail)
  out,waiting=recover([],None,rates(),N+dt.timedelta(seconds=30),lambda *_:self.fail('Circuit still open'),failed)
  self.assertEqual(waiting['reason'],'RETRY_BACKOFF');self.assertEqual(waiting['requests_used'],0);self.assertEqual(out['effective'],0)
  out,restored=recover(rows(),None,rates(),N+dt.timedelta(seconds=60),lambda *_:self.fail('Current quotes already complete'),waiting)
  self.assertEqual(out['effective'],10);self.assertEqual(restored['recovery_seconds'],60)
  self.assertIsNone(restored['unavailable_since']);self.assertIsNone(restored['retry_after'])
 def test_expired_reference_does_not_create_fresh_conversion(self):
  ref=rates()
  for r in ref:r['date']='2026-12-01'
  out=combine(rows(),[],ref,N)
  self.assertEqual(out['effective'],7);self.assertEqual(out['computed'],0)
 def test_final_publication_expiry_still_applies(self):
  out,_=recover(rows(-7199),None,rates(),N,lambda *_:self.fail('No request needed'))
  final=combine([],out['rows'],rates(),N+dt.timedelta(seconds=2))
  self.assertEqual(final['effective'],0)

 def test_unknown_units_or_disagreeing_irr_toman_values_are_invalid(self):
  for field,value in (('unit','USD'),('unit',None),('price',99999)):
   bad=rows();bad[0][field]=value
   out=combine(bad,[],rates(),N)
   self.assertLess(out['effective'],10)
   self.assertTrue(any(r.get('diagnostic_code')=='FX_UNIT_OR_VALUE_MISMATCH' and r['data_class']=='INVALID' for r in out['rows']))
