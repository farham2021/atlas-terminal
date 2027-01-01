import copy,datetime as dt,unittest
from unittest.mock import patch
from atlas.v61.funding_history import actual_rate,collect,digest,reproduce,URL
N=dt.datetime(2026,12,20,12,5,tzinfo=dt.timezone.utc)
H=3600000

def record():return {'id':'CI_ONLY','kind':'FORWARD_PAPER','status':'OPEN','symbol':'BTC','venue':'OKX_SWAP','signal_id':'a'*32,'snapshot_at':(N-dt.timedelta(hours=4,minutes=1)).isoformat(),'entered_at':(N-dt.timedelta(hours=4)).isoformat(),'entry':100,'initial_sl':95,'tp1':110,'tp2':120,'side':'LONG'}
def provenance(r):return {**{k:r[k] for k in ('symbol','venue','signal_id','snapshot_at','side','initial_sl','tp1','tp2')},'entry_reference':r['entry'],'instrument':r['symbol']+'-USDT-SWAP','source_sha256':'c'*64}
def legacy(r):return {'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{r['id']:provenance(r)}}
def event(hour,rate='0.001'):
 return {'instId':'BTC-USDT-SWAP','instType':'SWAP','fundingTime':str(int(N.replace(hour=hour,minute=0).timestamp()*1000)),'realizedRate':rate,'fundingRate':'0.99','method':'current_period','formulaType':'withRate'}
def reader(events=None):return lambda *_:{'code':'0','data':events if events is not None else [event(h) for h in range(12,7,-1)]}
def run(r=None,prev=None,now=N,read=None):
 r=r or record();return collect({'records':[r]},prev,legacy(r),now,read or reader(),clock=lambda:now)

class FundingHistory(unittest.TestCase):
 def test_new_entry_waits_and_same_window_close_reuses_only_actual_rates(self):
  def denied(*args):self.fail('unnecessary provider call')
  new=record();new['entered_at']=N.isoformat()
  waiting=run(r=new,read=denied)['results']['CI_ONLY']
  self.assertEqual(waiting['status'],'AWAITING_SETTLED_CUTOFF')
  self.assertNotIn('funding_cost_usd',waiting)
  previous=run()
  closed=record();closed.update(status='CLOSED',closed_at=N.replace(minute=0).isoformat())
  updated=run(r=closed,prev=previous,read=denied)
  self.assertEqual(updated['requests_used'],0)
  self.assertEqual(updated['inputs'],previous['inputs'])
  self.assertEqual(updated['results']['CI_ONLY']['reference_record']['status'],'CLOSED')
  self.assertIsNone(reproduce(updated,'CI_ONLY')['funding_cost_usd'])
  self.assertEqual(previous['results']['CI_ONLY']['reference_record']['status'],'OPEN')
 def test_actual_zero_is_observed_not_replaced_by_predicted_rate(self):
  self.assertEqual(actual_rate({'realizedRate':'0','fundingRate':'0.99'}),0)
  for v in ('',None,'nan','inf',True):
   with self.assertRaises(ValueError):actual_rate({'realizedRate':v,'fundingRate':'.001'})
 def test_realized_rates_are_not_funding_cash_or_pnl(self):
  x=run();r=x['results']['CI_ONLY'];self.assertEqual(r['status'],'OBSERVED_SETTLEMENT_RATES_ONLY');self.assertEqual(r['observed_events'],4)
  self.assertIsNone(r['funding_cost_usd']);self.assertFalse(r['execution_authorized']);self.assertNotIn('net_pnl',r)
  self.assertTrue(all(e['realized_rate']==.001 for e in r['events']));reproduce(x,'CI_ONLY')
 def test_negative_and_zero_rates_are_preserved(self):
  x=run(read=reader([event(12,'0'),event(11,'-.002'),event(8)]));r=x['results']['CI_ONLY']
  self.assertEqual([e['realized_rate'] for e in r['events']],[-.002,0]);self.assertEqual(r['observed_events'],2)
 def test_missing_actual_rate_never_falls_back_to_forecast(self):
  rows=[event(12,''),event(8)];x=run(read=reader(rows))
  self.assertEqual(x['results']['CI_ONLY']['reason'],'ACTUAL_FUNDING_RATE_UNAVAILABLE')
 def test_old_out_of_window_prediction_does_not_replace_or_poison_needed_rates(self):
  x=run(read=reader([event(12),event(8,'')]))
  self.assertEqual(x['results']['CI_ONLY']['status'],'OBSERVED_SETTLEMENT_RATES_ONLY')
  self.assertEqual(x['results']['CI_ONLY']['observed_events'],1)
 def test_no_assumed_eight_hour_grid(self):
  x=run(read=reader([event(12),event(9),event(8)]))
  self.assertEqual([e['at'][11:16] for e in x['results']['CI_ONLY']['events']],['09:00','12:00'])
 def test_incomplete_lookback_is_not_zero_cost_or_complete_coverage(self):
  def read(url,p):
   after=int(p['after']);rows=[e for e in [event(12),event(11),event(10)] if int(e['fundingTime'])<after]
   return {'code':'0','data':rows}
  x=run(read=read);r=x['results']['CI_ONLY'];self.assertEqual(r['status'],'UNAVAILABLE');self.assertNotIn('funding_cost_usd',r)
 def test_pagination_covers_start_without_inferred_missing_events(self):
  calls=[]
  def read(url,p):
   calls.append(p);return {'code':'0','data':[event(12),event(11),event(10),event(9)] if len(calls)==1 else [event(8)]}
  x=run(read=read);self.assertEqual(x['requests_used'],2);self.assertEqual(x['results']['CI_ONLY']['observed_events'],4)
 def test_duplicate_conflicting_event_rejects(self):
  x=run(read=reader([event(12),event(12,'.002'),event(8)]))
  self.assertEqual(x['results']['CI_ONLY']['reason'],'FUNDING_CONFLICT')
 def test_wrong_contract_or_type_rejects(self):
  for key,val in (('instId','ETH-USDT-SWAP'),('instType','FUTURES')):
   rows=[event(12),event(8)];rows[0][key]=val;x=run(read=reader(rows))
   self.assertEqual(x['results']['CI_ONLY']['reason'],'FUNDING_INSTRUMENT_MISMATCH')
 def test_future_event_is_not_a_settled_rate(self):
  x=run(read=reader([event(13),event(8)]))
  self.assertEqual(x['results']['CI_ONLY']['reason'],'FUNDING_FUTURE_OR_PAGINATION_CLOCK')
 def test_closed_cache_preserves_input_receipt_clock_without_network(self):
  r=record();r.update(status='CLOSED',closed_at=N.replace(hour=11,minute=0).isoformat())
  x=run(r,read=reader([event(11),event(10),event(9),event(8)]));old=copy.deepcopy(x)
  y=run(r,x,N+dt.timedelta(hours=1),lambda *_:self.fail('No request needed'))
  self.assertEqual(y['requests_used'],0);self.assertEqual(y['inputs'],x['inputs']);self.assertEqual(x,old)
  self.assertEqual(y['results']['CI_ONLY']['boundary_unknown'],1)
 def test_open_cache_extends_from_old_end_and_keeps_old_events(self):
  x=run();y=run(prev=x,now=N+dt.timedelta(hours=1),read=reader([event(13),event(12),event(11)]))
  self.assertEqual(y['results']['CI_ONLY']['observed_events'],5);reproduce(y,'CI_ONLY')
 def test_historical_revision_is_not_silently_overwritten(self):
  x=run();y=run(prev=x,now=N+dt.timedelta(hours=1),read=reader([event(13),event(12,'.02'),event(11)]))
  self.assertEqual(y['results']['CI_ONLY']['reason'],'FUNDING_HISTORICAL_REVISION')
 def test_entry_boundary_assessment_is_unknown(self):
  r=record();r['entered_at']=N.replace(hour=8,minute=0,second=20).isoformat();r['snapshot_at']=N.replace(hour=7,minute=59).isoformat()
  x=run(r,read=reader([event(12),event(8),event(7)]))
  self.assertEqual(x['results']['CI_ONLY']['boundary_unknown'],1)
  self.assertIsNone(x['results']['CI_ONLY']['funding_cost_usd'])
 def test_very_recent_entry_awaits_settled_cutoff(self):
  r=record();r['entered_at']=(N-dt.timedelta(seconds=30)).isoformat()
  x=run(r,read=lambda *_:self.fail('No history request before cutoff'))
  self.assertEqual(x['results']['CI_ONLY']['status'],'AWAITING_SETTLED_CUTOFF')
 def test_journal_and_prior_are_read_only(self):
  r=record();old=copy.deepcopy(r);x=run(r);before=copy.deepcopy(x);run(r,x)
  self.assertEqual(r,old);self.assertEqual(x,before)
 def test_input_hash_and_derived_result_are_reproduced(self):
  x=run();bad=copy.deepcopy(x);h=bad['results']['CI_ONLY']['input_sha256'];bad['inputs'][h]['events'][0]['realized_rate']+=.01
  with self.assertRaisesRegex(ValueError,'FUNDING_INPUT_HASH'):reproduce(bad,'CI_ONLY')
  bad=copy.deepcopy(x);bad['results']['CI_ONLY']['observed_events']=99
  with self.assertRaisesRegex(ValueError,'FUNDING_RESULT_MISMATCH'):reproduce(bad,'CI_ONLY')
 def test_rate_missing_errors_do_not_expose_provider_error_text(self):
  def read(*_):raise OSError('private diagnostic')
  x=run(read=read);self.assertNotIn('private diagnostic',str(x));self.assertEqual(x['results']['CI_ONLY']['reason'],'OSError')
 def test_backtest_parser_rejects_predicted_fallback_and_preserves_zero(self):
  import atlas_futures_backtest_18m as b
  rows=[event(12,''),event(8)]
  with patch.object(b,'okx_get',return_value=rows),patch.object(b.time,'sleep'):
   with self.assertRaisesRegex(ValueError,'ACTUAL_FUNDING_RATE_UNAVAILABLE'):b.okx_funding('BTC',int(N.replace(hour=8,minute=0).timestamp()*1000),int(N.timestamp()*1000))
  rows=[event(12,'0'),event(8)]
  with patch.object(b,'okx_get',return_value=rows),patch.object(b.time,'sleep'):
   self.assertEqual(dict(b.okx_funding('BTC',int(N.replace(hour=8,minute=0).timestamp()*1000),int(N.timestamp()*1000)))[int(rows[0]['fundingTime'])],0)

 def test_request_budget_defers_unqueried_distinct_instruments(self):
  records=[];leg={'schema':'ATLAS_V7_REPLAY_SOURCE_PROVENANCE_V1','records':{}}
  for i in range(10):
   r=record();r['id']=str(i);r['symbol']='C'+str(i);records.append(r);leg['records'][r['id']]=provenance(r)
  def read(url,p):
   rows=[event(12),event(8)]
   for e in rows:e['instId']=p['instId']
   return {'code':'0','data':rows}
  x=collect({'records':records},None,leg,N,read,clock=lambda:N)
  self.assertEqual(x['requests_used'],8);self.assertEqual(sum(r['status']=='DEFERRED' for r in x['results'].values()),2)
 def test_same_instrument_and_window_share_one_public_request(self):
  r=record();other={**r,'id':'CI_SECOND'};leg=legacy(r);leg['records'][other['id']]=provenance(other)
  x=collect({'records':[r,other]},None,leg,N,reader(),clock=lambda:N)
  self.assertEqual(x['requests_used'],1);self.assertEqual(len(x['inputs']),1)
 def test_receive_clock_is_separate_from_historical_settlement_cutoff(self):
  x=run();r=x['results']['CI_ONLY'];value=copy.deepcopy(x['inputs'][r['input_sha256']]);value['received_at']=(N+dt.timedelta(hours=1)).isoformat();h=digest(value)
  x['inputs']={h:value};r['input_sha256']=h
  with self.assertRaisesRegex(ValueError,'FUNDING_RECEIVE_CLOCK'):reproduce(x,'CI_ONLY')
  x['generated_at']=(N+dt.timedelta(hours=1)).isoformat()
  out=reproduce(x,'CI_ONLY');self.assertEqual(out['observed_through'],N.replace(minute=0).isoformat())
 def test_source_snapshot_cannot_look_ahead_of_entry(self):
  r=record();r['snapshot_at']=N.isoformat();x=run(r)
  self.assertEqual(x['results']['CI_ONLY']['reason'],'FUNDING_ENTRY_LOOKAHEAD')

 def test_delayed_response_does_not_move_funding_cutoff(self):
  r=record();x=collect({'records':[r]},None,legacy(r),N,reader(),clock=lambda:N+dt.timedelta(hours=1))
  self.assertEqual(x['generated_at'],(N+dt.timedelta(hours=1)).isoformat())
  self.assertEqual(reproduce(x,'CI_ONLY')['observed_through'],N.replace(minute=0).isoformat())
