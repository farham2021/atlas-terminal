import unittest
from scripts.v6_oos_audit import summarize
class OOSAuditTests(unittest.TestCase):
    def test_actual_recorded_holdout_remains_rejected(self):
        p=summarize("research/liquidity-oos-2026-10.json")
        self.assertEqual(p["status"],"NOT_APPROVED")
        self.assertEqual(p["warnings"],237)
        self.assertEqual(p["one_atr_first"],98)
        self.assertEqual(p["ambiguous"],3)
        self.assertEqual(p["not_confirmed"],139)
        self.assertIn("NONPOSITIVE_NET_HOLDOUT",p["reasons"])
        self.assertIn("NO_CURRENT_GATE_VENUE_HOLDOUT",p["reasons"])
        self.assertAlmostEqual(p["mean_lead_hours_confirmed_only"],4.39795,places=4)
