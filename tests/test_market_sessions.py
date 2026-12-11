import unittest
from atlas.market_sessions import context,label

class MarketSessionTests(unittest.TestCase):
    def test_overlap_and_dst(self):
        self.assertEqual(label("2026-12-11T14:00:00Z"),"london+newyork")
        self.assertEqual(label("2026-03-09T12:30:00Z"),"london+newyork")
        self.assertEqual(label("2026-03-02T12:30:00Z"),"london")
    def test_weekend(self):
        self.assertFalse(context("2026-12-11T22:00:00Z")["fx_week_open"])
        self.assertEqual(label("2026-12-13T22:00:00Z"),"sydney")
    def test_holiday_uncertain_and_read_only(self):
        c=context("2026-12-25T14:00:00Z")
        self.assertEqual(c["mode"],"CONTEXT_ONLY")
        self.assertIn("london",c["uncertain_fx_windows"])
        self.assertEqual(c["crypto_schedule"],"CONTINUOUS_NOMINAL")
    def test_reject_naive(self):
        with self.assertRaises(ValueError):context("2026-12-11T14:00:00")
