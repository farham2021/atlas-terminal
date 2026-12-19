import datetime as dt,unittest
from atlas.v61.analytics import iran_score
N=dt.datetime(2026,12,18,tzinfo=dt.timezone.utc)
class IranEvidence(unittest.TestCase):
    def complete(self,value=80):
        return {'symbol':'TEST_ONLY','price':1000,'price_unit':'IRR','nav':100,'nav_unit':'TMN','nav_at':N.isoformat(),'quote_at':N.isoformat(),**{k:value for k in ('technical_score','money_flow_score','liquidity_score','volume_score','usd_context_score','gold_context_score','codal_score')}}
    def test_quote_only_is_not_a_complete_100_score(self):
        r=iran_score({'price':100,'quote_at':N.isoformat()},N)
        self.assertIsNone(r['score']);self.assertEqual(r['state'],'WATCH');self.assertAlmostEqual(r['coverage'],1/9)
        self.assertEqual(len(r['missing']),8);self.assertEqual(r['observed_component_mean'],100)
    def test_invalid_or_future_quote_cannot_count_as_coverage(self):
        for row in ({'price':0,'quote_at':N.isoformat()},{'price':100,'quote_at':(N+dt.timedelta(seconds=1)).isoformat()}):
            r=iran_score(row,N);self.assertEqual(r['state'],'WAIT');self.assertEqual(r['coverage_score'],0)
    def test_units_are_converted_before_nav_bubble(self):
        r=iran_score(self.complete(),N);self.assertEqual(r['nav_bubble_pct'],0);self.assertEqual(r['coverage'],1)
        self.assertEqual(r['state'],'RESEARCH_ENTRY');self.assertAlmostEqual(r['score'],710/9)
        self.assertFalse(r['execution_authorized'])
    def test_missing_units_or_stale_nav_cannot_create_bubble_or_entry(self):
        for key,value in (('nav_unit',None),('price_unit',None),('nav_at',(N-dt.timedelta(days=2)).isoformat())):
            row=self.complete();row[key]=value;r=iran_score(row,N)
            self.assertIsNone(r['nav_bubble_pct']);self.assertIsNone(r['score']);self.assertEqual(r['state'],'WATCH')
    def test_complete_bearish_evidence_keeps_exit_threshold(self):
        r=iran_score(self.complete(10),N);self.assertEqual(r['state'],'EXIT_WARNING');self.assertLess(r['score'],35)
    def test_invalid_component_does_not_get_renormalized(self):
        row=self.complete();row['money_flow_score']=101;r=iran_score(row,N)
        self.assertIsNone(r['score']);self.assertIn('money_flow',r['missing']);self.assertEqual(r['state'],'WATCH')
        row=self.complete();row.update(price=1e308,nav=1e-308);r=iran_score(row,N)
        self.assertIsNone(r['score']);self.assertIsNone(r['nav_bubble_pct'])
    def test_fresh_retrieval_cannot_substitute_for_unknown_quote_time(self):
        from atlas.v61.reliability import components
        row={'symbol':'TEST_ONLY','price':6180,'captured_at':N.isoformat(),'retrieved_at':N.isoformat(),'quote_at':None,'quote_status':'TIME_UNVERIFIED'}
        r=iran_score(row,N);self.assertEqual(r['state'],'WAIT');self.assertEqual(r['coverage_score'],0)
        self.assertIsNone(r['quote_at']);self.assertEqual(r['retrieved_at'],N.isoformat())
        self.assertEqual(r['quote_timestamp_status'],'UNVERIFIED_SOURCE_TIME')
        health=components({'iran':{'items':[row]}},N)['iran_equity_quote']
        self.assertEqual(health['fresh'],0);self.assertEqual(health['rows'][0]['status'],'TIME_UNVERIFIED')
    def test_new_reception_clock_cannot_renew_stale_quote(self):
        row=self.complete();row['quote_at']=(N-dt.timedelta(hours=3)).isoformat();row['retrieved_at']=N.isoformat()
        r=iran_score(row,N);self.assertEqual(r['state'],'WAIT');self.assertIsNone(r['components']['quote_fresh'])
        self.assertIsNone(r['nav_bubble_pct']);self.assertIsNone(r['score'])
    def test_provider_unverified_time_flag_is_respected_even_with_a_date(self):
        row=self.complete();row['quote_status']='TIME_UNVERIFIED'
        r=iran_score(row,N);self.assertEqual(r['state'],'WAIT');self.assertIsNone(r['components']['quote_fresh'])
        self.assertIsNone(r['score']);self.assertIsNone(r['nav_bubble_pct'])
    def test_verified_last_session_timestamp_still_uses_normal_freshness_sla(self):
        row=self.complete();row['quote_status']='LAST_SESSION';r=iran_score(row,N)
        self.assertEqual(r['state'],'RESEARCH_ENTRY');self.assertEqual(r['quote_timestamp_status'],'VERIFIED_SOURCE_TIME')
        row['quote_at']=(N-dt.timedelta(days=1)).isoformat();self.assertEqual(iran_score(row,N)['state'],'WAIT')
    def test_recent_nav_from_another_tehran_date_is_not_price_comparable(self):
        row=self.complete();row['nav_at']=(N-dt.timedelta(hours=4)).isoformat();r=iran_score(row,N)
        self.assertIsNone(r['nav_bubble_pct']);self.assertIsNone(r['score']);self.assertIn('nav_value',r['missing'])
if __name__=='__main__':unittest.main()
