import unittest
from atlas.v61.explain import explain
class Explanation(unittest.TestCase):
    def test_missing_data_never_implies_high_quality_or_probability(self):
        value=explain({}, {})
        self.assertEqual(value['data_quality_score'],0)
        self.assertIsNone(value['confluence_score'])
        self.assertTrue(all(x['value'] is None for x in value['indicator_evidence']))
    def test_contradiction_and_missing_timeframe_are_explicit(self):
        a={'side':'LONG','d1_trend':'BULLISH','h4_trend':'BEARISH','h1_trend':'BULLISH'}
        value=explain(a,{'daily_220':True,'current_4h':True,'current_1h':False})
        self.assertEqual(value['confluence_score'],33.3)
        self.assertEqual(value['confluence_coverage'],'2/3')
    def test_bearish_agreement_is_not_entry_authorization(self):
        a={'side':'SHORT','d1_trend':'BEARISH','h4_trend':'BEARISH','h1_trend':'BEARISH','rsi':30,'ema200':100,'atr14':2,'macd':-1,'volume':100}
        checks={key:True for key in ('snapshot_fresh','canonical_research','daily_220','current_4h','current_1h')}
        value=explain(a,checks)
        self.assertEqual(value['confluence_score'],100)
        self.assertEqual(value['data_quality_score'],100)
        self.assertNotIn('state',value)
        self.assertEqual(checks['daily_220'],True)
if __name__=='__main__':unittest.main()
