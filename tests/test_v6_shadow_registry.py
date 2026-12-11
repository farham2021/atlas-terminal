import unittest
from datetime import datetime, timezone
from scripts.v6_shadow_registry import evaluate, resource_policy

class ShadowRegistryTests(unittest.TestCase):
    now=datetime(2026,12,11,12,30,tzinfo=timezone.utc)
    def payload(self,urgency="watch",close="2026-12-11T12:00:00Z"):
        return {"schema":"ATLAS_JEV_V3","ts_utc":self.now.isoformat(),"status":"OK","assets":[],"liquidity":{"items":[{"symbol":"BTCUSDT","venue":"GATE_USDT","timeframe":"1h","candle_close":close,"direction":"SHORT","alert":True,"details":{"event":"ifvg_retest","urgency":urgency,"action":"review_downside_risk","trigger_level":100}}]}}
    def test_dedup_and_escalation(self):
        a=evaluate(self.payload(),now=self.now)
        self.assertEqual(len(a["new_events"]),1)
        self.assertEqual(a["active"][0]["direction"],"DOWNSIDE_RISK")
        b=evaluate(self.payload(),a,now=self.now)
        self.assertEqual(b["new_events"],[])
        c=evaluate(self.payload("high"),b,now=self.now)
        self.assertEqual(c["active"][0]["revision"],2)
        self.assertEqual(c["new_events"],a["new_events"])
        self.assertEqual(c["active"][0]["channels"]["telegram"],"NOT_ENABLED_SHADOW")
    def test_old_or_future_candle_rejected(self):
        for close in ("2026-12-11T11:00:00Z","2026-12-11T13:00:00Z"):
            self.assertEqual(evaluate(self.payload(close=close),now=self.now)["active"],[])
    def test_stale_or_tampered_registry(self):
        p=self.payload()
        a=evaluate(p,now=self.now)
        p["status"]="STALE"
        self.assertEqual(evaluate(p,a,now=self.now)["active"],[])
        a["records"][0]["symbol"]="ETH"
        with self.assertRaises(ValueError):
            evaluate(self.payload(),a,now=self.now)
    def test_budget(self):
        self.assertFalse(resource_policy()["optional_external_allowed"])
        self.assertFalse(resource_policy({"verified":True,"used":85,"limit":100})["optional_external_allowed"])
        self.assertTrue(resource_policy({"verified":True,"used":10,"limit":100})["optional_external_allowed"])
        self.assertFalse(resource_policy({"verified":True,"used":10,"limit":100})["paid_services_allowed"])
