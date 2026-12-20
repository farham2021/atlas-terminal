"""Synthetic pagination and temporal-isolation tests; no market performance claim."""
import copy,datetime as dt,unittest
from atlas.research.jev_history import fetch_series,validate_series,FrozenReader,URL,digest
from atlas_core import perp,timeframe_observation,add_market_context
from atlas.v61.analytics import gate
UTC=dt.timezone.utc;N=dt.datetime(2026,12,20,12,tzinfo=UTC)

def fixture(tf='1H',count=260):
 step={'1H':3600000,'4H':14400000,'1Dutc':86400000}[tf];end=int(N.timestamp()*1000);end=end//step*step;start=end-count*step
 rows=[[str(t),'100','102','98','100','10','100','1000','1'] for t in range(start,end,step)]
 def read(url,p):return {'code':'0','data':list(reversed([r for r in rows if int(r[0])<int(p['after'])]))[:100]}
 return fetch_series('BTC',tf,start,end,read)

class HistoricalInputTests(unittest.TestCase):
 def test_paginated_source_and_raw_quote_volume_are_preserved(self):
  x=fixture();self.assertEqual(len(x['pages']),3);r=validate_series(x)
  self.assertEqual(len(r),260);self.assertEqual(r[-1][7],'1000');self.assertEqual(digest(r),x['rows_sha256'])
 def test_frozen_reader_never_exposes_future_closed_rows(self):
  x=fixture();earlier=N-dt.timedelta(hours=3)
  r=FrozenReader([x],earlier)(URL,{'instId':'BTC-USDT-SWAP','bar':'1H','limit':260})['data']
  self.assertEqual(int(r[0][0])+3600000,int(earlier.timestamp()*1000))
  self.assertTrue(all(int(a[0])+3600000<=int(earlier.timestamp()*1000) for a in r))
 def test_changed_page_hash_or_query_is_rejected(self):
  for field in ('response_sha256','params'):
   x=fixture();x['pages'][0][field]='wrong'
   with self.assertRaises(ValueError):validate_series(x)
 def test_raw_gap_and_conflicting_rows_fail_closed(self):
  for mutation in ('gap','duplicate','future','open'):
   x=fixture();rows=x['pages'][0]['response']['data']
   if mutation=='gap':rows.pop(3)
   elif mutation=='duplicate':rows[3]=rows[2][:]
   elif mutation=='future':rows[0][0]=str(x['end_ms'])
   else:rows[0][8]='0'
   x['pages'][0]['response_sha256']=digest(x['pages'][0]['response'])
   with self.assertRaises(ValueError):validate_series(x)
 def test_no_external_or_cross_contract_fallback(self):
  read=FrozenReader([fixture()],N)
  for url,p in [('https://api.bybit.com/v5/market/kline',{}),(URL,{'instId':'ETH-USDT-SWAP','bar':'1H'}),(URL,{'instId':'BTC-USDT','bar':'1H'})]:
   with self.assertRaises(ValueError):read(url,p)
 def test_canonical_engine_uses_injected_reader_without_network(self):
  read=FrozenReader([fixture('1H'),fixture('4H'),fixture('1Dutc')],N)
  a=perp('BTC',N,read);daily=timeframe_observation('BTC','1Dutc',N,read,'OKX_SWAP');h=timeframe_observation('BTC','1H',N,read,'OKX_SWAP')
  add_market_context(a,daily,h,{});report=gate(a,{'schema':'ATLAS_JEV_V3','status':'OK','ts_utc':N.isoformat()},N)
  self.assertEqual(a['source'],'OKX_SWAP');self.assertEqual(daily['bars'],250)
  self.assertEqual(report['state'],'WAIT');self.assertFalse(report['execution_authorized'])
 def test_219_daily_rows_cannot_pass_canonical_daily_gate(self):
  read=FrozenReader([fixture('1H'),fixture('4H'),fixture('1Dutc',219)],N)
  a=perp('BTC',N,read);d=timeframe_observation('BTC','1Dutc',N,read,'OKX_SWAP');h=timeframe_observation('BTC','1H',N,read,'OKX_SWAP');add_market_context(a,d,h,{})
  r=gate(a,{'schema':'ATLAS_JEV_V3','status':'OK','ts_utc':N.isoformat()},N)
  self.assertFalse(r['checks']['daily_220']);self.assertEqual(d['status'],'SHORT_HISTORY')
 def test_duplicate_series_and_naive_time_rejected(self):
  x=fixture()
  with self.assertRaises(ValueError):FrozenReader([x,x],N)
  with self.assertRaises(ValueError):FrozenReader([x],N.replace(tzinfo=None))



class CanonicalReplayTests(unittest.TestCase):
 def dataset(self):
  import json
  from pathlib import Path
  p=json.loads(Path('ops/v7-canonical-research-protocol.json').read_text());p['research_start']=(N-dt.timedelta(hours=4)).isoformat();p['research_end']=N.isoformat()
  series=[]
  for symbol in ('BTC','ETH','SOL'):
   for tf in ('1H','4H','1Dutc'):
    x=fixture(tf);x['instrument']=symbol+'-USDT-SWAP'
    for page in x['pages']:page['params']['instId']=x['instrument']
    series.append(x)
  return {'schema':'ATLAS_JEV_HISTORY_DATASET_V1','protocol':p,'captured_at':N.isoformat(),'series':series,'errors':[],'status':'COMPLETE_INPUTS_ONLY'}
 def test_actual_production_functions_replay_read_only_without_network(self):
  from atlas.research.jev_replay import replay
  from pathlib import Path
  from unittest.mock import patch
  dataset=self.dataset();before=copy.deepcopy(dataset)
  with patch('urllib.request.urlopen',side_effect=AssertionError('network forbidden')):
   summary,rows=replay(dataset,Path('.'))
  self.assertEqual(dataset,before);self.assertEqual(summary['decisions'],6)
  self.assertEqual(summary['numeric_audit_samples'],18);self.assertEqual(summary['numeric_audit_matches'],18)
  self.assertEqual(summary['state_counts'],{'WAIT':6});self.assertFalse(summary['full_mission_approved'])
  self.assertFalse(summary['trade_outcomes_evaluated']);self.assertTrue(all(not r['execution_authorized'] for r in rows))
 def test_future_price_mutation_cannot_change_earlier_decision(self):
  from atlas.research.jev_replay import replay
  from pathlib import Path
  dataset=self.dataset();_,old=replay(dataset,Path('.'));changed=copy.deepcopy(dataset)
  x=next(x for x in changed['series'] if x['instrument']=='BTC-USDT-SWAP' and x['timeframe']=='1H')
  for page in x['pages']:
   for r in page['response']['data']:
    if int(r[0])>=int((N-dt.timedelta(hours=4)).timestamp()*1000):r[2]='2000';r[4]='999'
   page['response_sha256']=digest(page['response'])
  x.pop('rows_sha256');x['rows_sha256']=digest(validate_series(x))
  _,new=replay(changed,Path('.'));self.assertEqual(old[:3],new[:3])
 def test_missing_dataset_or_changed_canonical_code_is_rejected(self):
  from atlas.research.jev_replay import replay
  from pathlib import Path
  dataset=self.dataset();dataset['series'].pop()
  with self.assertRaises(ValueError):replay(dataset,Path('.'))
  dataset=self.dataset();dataset['protocol']['canonical_blobs']['atlas_core.py']='0'*40
  with self.assertRaisesRegex(ValueError,'CANONICAL_CODE_MISMATCH'):replay(dataset,Path('.'))

if __name__=='__main__':unittest.main()
