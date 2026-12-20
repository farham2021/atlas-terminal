import copy,datetime as dt,hashlib,math,unittest
from decimal import Decimal as D
from unittest.mock import patch
from atlas.v61.analytics import technical,boundary,canonical
from atlas.v61.indicator_audit import reconcile,reproduce,reference,weighted,FIELDS
N=dt.datetime(2026,12,20,12,tzinfo=dt.timezone.utc)
def bars(n=250,tf='1H',scale=1.):
 end=boundary(N,tf);seconds={'15M':900,'1H':3600,'4H':14400,'1D':86400,'1W':604800}
 out=[]
 for i in range(n):
  if tf=='1M':
   m=end.year*12+end.month-1-n+i;t=end.replace(year=m//12,month=m%12+1)
  else:t=end-dt.timedelta(seconds=(n-i)*seconds[tf])
  c=(100+i*.03+math.sin(i*.7)*3)*scale;o=(100+i*.03+math.cos(i*.9))*scale
  out.append([int(t.timestamp()*1000),o,max(o,c)+scale,min(o,c)-scale,c,float(10+i%7)])
 return out
def report(raw,tf='1H'):return technical(raw,tf,N,'CI_ONLY','BTC-USDT-SWAP')
class IndicatorAudit(unittest.TestCase):
 def test_all_numeric_fields_reconcile_on_every_supported_timeframe(self):
  for tf in ('15M','1H','4H','1D','1W','1M'):
   raw=bars(tf=tf);x=reconcile(raw,tf,N,report(raw,tf),True)
   self.assertEqual(x['status'],'PASS');self.assertEqual(set(x['checks']),set(FIELDS));reproduce(x)
 def test_small_crypto_and_large_market_values_keep_scale_sensitive_tolerances(self):
  for scale in (7e-9,1.,1000.):
   raw=bars(scale=scale);x=reconcile(raw,'1H',N,report(raw))
   self.assertEqual(x['failed_fields'],[])
 def test_independent_reference_does_not_call_production_indicator_functions(self):
  raw=bars();r=report(raw)
  with patch('atlas.v61.analytics.ema',side_effect=AssertionError('production EMA not permitted')),patch('atlas.v61.analytics.ema_series',side_effect=AssertionError('production MACD not permitted')):
   self.assertEqual(reconcile(raw,'1H',N,r)['status'],'PASS')
 def test_geometric_sum_has_analytic_seed_result(self):
  self.assertEqual(weighted([D(4),D(5)],D(2),D('.5')),[D(2),D(3),D(4)])
 def test_flat_price_rsi_atr_macd_vwap_have_known_values(self):
  raw=bars(60)
  for r in raw:r[1:]=[100.,102.,98.,100.,10.]
  ref=reference(raw,'1H',N)
  for key,value in {'rsi14':50,'atr14':4,'macd':0,'macd_signal':0,'macd_histogram':0,'ema50':100,'vwap':100,'relative_volume':1}.items():self.assertAlmostEqual(ref[key],value,delta=1e-60 if value==0 else 1e-12)
 def test_rsi_known_two_to_one_gain_loss_ratio(self):
  raw=bars(40);price=100.
  for i,r in enumerate(raw):
   if 1<=i<=14:price+=2 if i%2 else -1
   r[1:]=[price,price+2,price-2,price,10.]
  self.assertAlmostEqual(reference(raw,'1H',N)['rsi14'],200/3,places=10)
 def test_each_corrupted_reported_indicator_is_detected(self):
  raw=bars();r=report(raw)
  for key in FIELDS:
   bad=copy.deepcopy(r);bad[key]=(bad[key] or 0)+1
   x=reconcile(raw,'1H',N,bad);self.assertEqual(x['status'],'MISMATCH');self.assertIn(key,x['failed_fields'])
 def test_missing_nonfinite_and_text_values_do_not_pass(self):
  raw=bars();r=report(raw)
  for value in (None,float('nan'),float('inf'),'50',True):
   bad={**r,'rsi14':value};self.assertIn('rsi14',reconcile(raw,'1H',N,bad)['failed_fields'])
 def test_daily_220_policy_is_not_relaxed_by_numeric_match(self):
  raw=bars(219,'1D');r=report(raw,'1D');x=reconcile(raw,'1D',N,r)
  self.assertEqual(x['status'],'PASS');self.assertFalse(r['daily_gate']);self.assertIsNone(r['ema200'])
  self.assertEqual(x['checks']['ema200']['status'],'EXPECTED_UNAVAILABLE')
  bad={**r,'ema200':100};self.assertIn('ema200',reconcile(raw,'1D',N,bad)['failed_fields'])
 def test_zero_volume_is_unavailable_not_observed_zero(self):
  raw=bars()
  for r in raw:r[5]=0.
  r=report(raw);x=reconcile(raw,'1H',N,r)
  self.assertEqual(x['status'],'PASS');self.assertIsNone(r['vwap']);self.assertIsNone(r['relative_volume'])
 def test_mismatched_metadata_is_not_numerically_verified(self):
  raw=bars();r=report(raw)
  for key,value in (('timeframe','4H'),('bars',249),('closed_at',(N-dt.timedelta(hours=1)).isoformat())):
   x=reconcile(raw,'1H',N,{**r,key:value});self.assertIn(key,x['failed_fields'])
 def test_open_bar_cannot_change_report_or_frozen_input(self):
  raw=bars();r=report(raw);x=reconcile(raw,'1H',N,r,True)
  opened=[int(N.timestamp()*1000),100,1e9,1,100,1e10]
  y=reconcile(raw+[opened],'1H',N,r,True)
  self.assertEqual(x,y)
 def test_gap_and_conflicting_duplicates_are_rejected(self):
  raw=bars();r=report(raw);bad=list(raw[-1]);bad[4]+=1
  for rows in (raw[:-1],raw[:50]+raw[51:],raw+[bad]):
   with self.assertRaises(ValueError):reconcile(rows,'1H',N,r)
 def test_frozen_hash_report_hash_and_results_are_verified(self):
  raw=bars();a=reconcile(raw,'1H',N,report(raw),True)
  bad=copy.deepcopy(a);bad['frozen_evidence']['input']['rows'][0][5]+=1
  with self.assertRaisesRegex(ValueError,'AUDIT_INPUT_HASH'):reproduce(bad)
  bad=copy.deepcopy(a);bad['frozen_evidence']['reported']['rsi14']+=1
  with self.assertRaisesRegex(ValueError,'AUDIT_REPORTED_HASH'):reproduce(bad)
  bad=copy.deepcopy(a);bad['checks']['atr14']['reference']+=1
  with self.assertRaisesRegex(ValueError,'AUDIT_RESULT_MISMATCH'):reproduce(bad)
 def test_source_identity_and_cutoff_are_bound_to_frozen_evidence(self):
  raw=bars();a=reconcile(raw,'1H',N,report(raw),True)
  bad=copy.deepcopy(a);r=bad['frozen_evidence']['reported'];r['instrument']='ETH-USDT-SWAP';bad['frozen_evidence']['reported_sha256']=hashlib.sha256(canonical(r).encode()).hexdigest()
  with self.assertRaisesRegex(ValueError,'AUDIT_IDENTITY'):reproduce(bad)
  bad=copy.deepcopy(a);bad['evaluated_at']=(N+dt.timedelta(hours=1)).isoformat()
  with self.assertRaisesRegex(ValueError,'AUDIT_CUTOFF'):reproduce(bad)
 def test_scope_and_read_only_inputs_are_preserved(self):
  raw=bars();r=report(raw);old=copy.deepcopy((raw,r));a=reconcile(raw,'1H',N,r)
  self.assertEqual((raw,r),old);self.assertFalse(a['execution_authorized']);self.assertIn('No verification',a['method']['scope'])
  with self.assertRaisesRegex(ValueError,'AUDIT_FROZEN_INPUT_UNAVAILABLE'):reproduce(a)
 def test_oversized_raw_inputs_fail_before_processing(self):
  raw=bars();r=report(raw)
  with self.assertRaisesRegex(ValueError,'AUDIT_INPUT_TOO_LARGE'):reconcile(raw*3,'1H',N,r)
