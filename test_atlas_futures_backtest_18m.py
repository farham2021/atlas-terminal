"""Deterministic guards for the 18-month research evaluator."""
import datetime
import unittest
from atlas_futures_backtest_18m import add_months, walk_forward, metrics
UTC=datetime.timezone.utc

class ResearchWindowTests(unittest.TestCase):
 def test_month_end(self):
  self.assertEqual(add_months(datetime.datetime(2026,3,31,tzinfo=UTC),-1),datetime.datetime(2026,2,28,tzinfo=UTC))
 def test_three_complete_nonoverlapping_folds(self):
  start=datetime.datetime(2025,5,16,12,tzinfo=UTC)
  end=add_months(start,18)
  windows=walk_forward([],start,end)
  self.assertEqual(len(windows),3)
  self.assertEqual(windows[0]["test_start"],add_months(start,4).isoformat())
  self.assertEqual(windows[1]["test_start"],add_months(start,10).isoformat())
  self.assertEqual(windows[2]["test_end"],end.isoformat())
  self.assertEqual(windows[0]["test_end"],add_months(start,6).isoformat())
 def test_oos_boundary_not_training(self):
  start=datetime.datetime(2025,5,16,12,tzinfo=UTC)
  trades=[{"signal_at":add_months(start,4).isoformat(),"exit_at":add_months(start,4).isoformat(),"net_r":1},
          {"signal_at":add_months(start,6).isoformat(),"exit_at":add_months(start,6).isoformat(),"net_r":1}]
  windows=walk_forward(trades,start,add_months(start,18))
  self.assertEqual(windows[0]["metrics"]["trades"],1)
  self.assertEqual(windows[1]["metrics"]["trades"],0)
 def test_empty_metrics(self):
  self.assertEqual(metrics([])["verdict"],"INSUFFICIENT")


class AcceptanceScopeTests(unittest.TestCase):
 def test_complete_real_rate_coverage_and_sample_cannot_certify_legacy_strategy(self):
  # Synthetic transport/trade fixtures test a false approval path; never performance evidence.
  import json, tempfile
  from pathlib import Path
  from unittest.mock import patch
  import atlas_futures_backtest_18m as engine
  now=datetime.datetime.now(UTC).replace(minute=0,second=0,microsecond=0)
  end=now-datetime.timedelta(hours=now.hour%4)
  start=add_months(end,-18)
  ms=lambda t:int(t.timestamp()*1000)
  bars=[(t,1,1,1,1,1) for t in range(ms(start),ms(end),engine.MS)]
  rates=[(t,0) for t in range(ms(start),ms(end),28800000)]
  signal=add_months(start,4).isoformat()
  trades=[{'signal_at':signal,'exit_at':signal,'side':'LONG','net_r':1} for _ in range(50)]
  # The exact aligned end is frozen even if the CI wall clock crosses a candle boundary.
  class Clock(datetime.datetime):
   @classmethod
   def now(cls,tz=None):return end
  with tempfile.TemporaryDirectory() as out, patch.object(engine.datetime,'datetime',Clock),patch.object(engine,'source_data',return_value=('OKX_SWAP',bars,rates)),patch.object(engine,'simulate',return_value=trades),patch('sys.argv',['backtest','--symbols','BTC','--out',out]),patch('builtins.print'):
   engine.main()
   report=json.loads((Path(out)/'summary.json').read_text())
  self.assertTrue(report['all_funding_empirical'])
  self.assertTrue(report['aggregate_oos']['minimum_sample_met'])
  self.assertEqual(report['verdict'],'RESEARCH_ONLY_NOT_V7_ACCEPTED')
  scope=report['validation_scope']
  self.assertFalse(scope['full_mission_approved'])
  self.assertFalse(scope['verified_daily_bars_supplied'])
  self.assertEqual(scope['minimum_rr_required'],2)
  self.assertEqual((scope['legacy_first_target_rr'],scope['legacy_second_target_rr']),(1.5,2.5))
  self.assertIn('CANONICAL_COST_ADJUSTED_RR_NOT_VERIFIED',scope['blockers'])
  self.assertEqual(len(scope['blockers']),4)



class ActualRateParserTests(unittest.TestCase):
 def test_zero_and_negative_actual_rate_are_preserved(self):
  from atlas_futures_backtest_18m import actual_rate
  self.assertEqual(actual_rate({'realizedRate':'0','fundingRate':'0.99'}),0.)
  self.assertEqual(actual_rate({'realizedRate':'-0.0001'}),-.0001)
 def test_forecast_missing_and_invalid_actual_values_are_rejected(self):
  from atlas_futures_backtest_18m import actual_rate
  for value in (None,'',True,'NaN','Infinity','1.2'):
   with self.assertRaises(ValueError):actual_rate({'realizedRate':value,'fundingRate':'0.01'})
  with self.assertRaises(ValueError):actual_rate({'fundingRate':'0.01'})
 def test_historical_parser_accepts_actual_zero_without_forecast_substitution(self):
  from unittest.mock import patch
  import atlas_futures_backtest_18m as engine
  rows=[{'fundingTime':'1500','realizedRate':'0','fundingRate':'0.99'},{'fundingTime':'900'}]
  with patch.object(engine,'okx_get',return_value=rows),patch.object(engine.time,'sleep'):
   self.assertEqual(engine.okx_funding('BTC',1000,2000),[(1500,0.)])
 def test_historical_parser_rejects_forecast_only_row(self):
  from unittest.mock import patch
  import atlas_futures_backtest_18m as engine
  with patch.object(engine,'okx_get',return_value=[{'fundingTime':'1500','fundingRate':'0.01'}]):
   with self.assertRaises(ValueError):engine.okx_funding('BTC',1000,2000)

if __name__=="__main__":unittest.main()
