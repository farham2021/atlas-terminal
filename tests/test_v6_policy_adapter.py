import unittest
from scripts.v6_policy_adapter import apply_policy

class V6PolicyTest(unittest.TestCase):
    def row(self, bars=220, side="LONG"):
        return {"symbol":"BTC","side":side,"entry":10,"sl":9,"tp1":12,"tp2":13,"rr":3,"timeframes":{"1d":{"bars":bars,"status":"OK"}}}

    def payload(self, row, fx=None):
        return {"schema":"ATLAS_JEV_V3","assets":[row],"iran":{"fx":fx or [],"fx_missing_market_quotes":[]},"observations":{"alerts":[1],"candidates":[1],"watch":[1]}}

    def test_minimum_history_and_no_promotion(self):
        for bars,side,expected in [(219,"LONG","WAIT"),(220,"LONG","LONG"),(300,"WAIT","WAIT"),("220","LONG","WAIT"),(220,"SHORT","SHORT")]:
            p=self.payload(self.row(bars,side))
            out=apply_policy(p)
            self.assertEqual(out["assets"][0]["side"],expected)
            self.assertEqual(p["assets"][0]["side"],side)
            if expected=="WAIT":
                self.assertIsNone(out["assets"][0]["entry"])

    def test_stale_all_wait(self):
        out=apply_policy(self.payload(self.row()),expired=True)
        self.assertEqual(out["status"],"STALE")
        self.assertEqual(out["assets"][0]["side"],"WAIT")
        self.assertEqual(out["observations"]["alerts"],[])
        self.assertIsNone(out["v6_governance"]["reported_fx_coverage"])

    def test_coverage_is_observed_not_declared(self):
        base={"price_toman":100,"source":"test fixture","captured_at":"2026-12-11T12:00:00Z"}
        fx=[dict(base,symbol="USD_IRR"),dict(base,symbol="USD_IRR"),dict(base,symbol="EUR_PROXY",derived=True),dict(base,symbol="EUR_IRR",derived=True),dict(base,symbol="AED_IRR",price_toman=-1),dict(base,symbol="TRY_IRR",source="")]
        g=apply_policy(self.payload(self.row(),fx))["v6_governance"]
        self.assertEqual(g["reported_fx_coverage"],1)
        self.assertEqual(g["observed_fx_symbols"],["USD_IRR"])
        self.assertEqual(g["derived_fx_symbols"],["EUR_IRR","EUR_PROXY"])
        self.assertIn("EUR_IRR",g["missing_observed_fx_symbols"])

    def test_schema_rejected(self):
        with self.assertRaises(ValueError):
            apply_policy({"schema":"OTHER","assets":[]})

if __name__=="__main__":
    unittest.main()
