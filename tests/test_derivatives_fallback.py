import unittest,datetime as dt,json,hashlib
from atlas_derivatives_fallback import derive,needs_refresh
NOW=dt.datetime(2026,12,12,12,20,tzinfo=dt.timezone.utc)
T=NOW.isoformat();H="2026-12-12T12:00:00+00:00"
def pack(p):
    s=json.dumps(p);return json.dumps({"schema":"ATLAS_JEV_V3","payload":s,"sha256":hashlib.sha256(s.encode()).hexdigest()})
def sample():
    return {"schema":"ATLAS_JEV_V3","status":"PARTIAL","ts_utc":T,"assets":[{"symbol":s,"source":"OKX_SWAP","candle_closed_at":H,"timeframes":{"1h":{"status":"OK","source":"OKX_SWAP","closed_at":H,"price":100}}} for s in ("BTC","ETH","SOL")],"derivatives":{"symbols":{"BTC":{"source":"OKX_SWAP","instrument":"BTC-USDT-SWAP","oi_at":T,"open_interest_usd":123,"funding_observed_at":T,"funding_rate_pct":.01,"funding_interval_hours":8}}}}
class TestFallback(unittest.TestCase):
    def test_scope(self):
        x=derive(pack(sample()),NOW);self.assertEqual(x["status"],"OK");self.assertIsNone(x["global_oi"]);self.assertEqual(x["symbols"]["BTC"]["open_interest_usd"],123)
    def test_stale_and_identity(self):
        p=sample();p["derivatives"]["symbols"]["BTC"]["oi_at"]="2026-12-12T10:00:00Z";x=derive(pack(p),NOW);self.assertIsNone(x["symbols"]["BTC"]["open_interest_usd"]);self.assertEqual(x["status"],"PARTIAL")
        p["derivatives"]["symbols"]["BTC"]["instrument"]="ETH-USDT-SWAP";self.assertEqual(derive(pack(p),NOW)["status"],"UNAVAILABLE")
    def test_hourly_refresh(self):
        p=sample();self.assertFalse(needs_refresh(pack(p),NOW));p["assets"][1]["timeframes"]["1h"]["closed_at"]="2026-12-12T11:00:00Z";self.assertTrue(needs_refresh(pack(p),NOW))
    def test_stale_snapshot(self):
        with self.assertRaises(ValueError):derive(pack(sample()),NOW+dt.timedelta(hours=2))
