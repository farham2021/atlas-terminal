import datetime as dt,unittest
from atlas.v61.analytics import iran_score
N=dt.datetime(2026,12,18,tzinfo=dt.timezone.utc)
class IranEvidence(unittest.TestCase):
    def complete(self,value=80):
        return {'symbol':'TEST_ONLY','price':1000,'price_unit':'IRR','nav':100,'nav_unit':'TMN','nav_at':N.isoformat(),'captured_at':N.isoformat(),**{k:value for k in ('technical_score','money_flow_score','liquidity_score','volume_score','usd_context_score','gold_context_score','codal_score')}}
    def test_quote_only_is_not_a_complete_100_score(self):
        r=iran_score({'price':100,'captured_at':N.isoformat()},N)
        self.assertIsNone(r['score']);self.assertEqual(r['state'],'WATCH');self.assertAlmostEqual(r['coverage'],1/9)
        self.assertEqual(len(r['missing']),8);self.assertEqual(r['observed_component_mean'],100)
    def test_invalid_or_future_quote_cannot_count_as_coverage(self):
        for row in ({'price':0,'captured_at':N.isoformat()},{'price':100,'captured_at':(N+dt.timedelta(seconds=1)).isoformat()}):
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
if __name__=='__main__':unittest.main()
