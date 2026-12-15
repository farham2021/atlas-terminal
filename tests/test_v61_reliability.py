import datetime as dt
import unittest
from atlas.v61.analytics import envelope
from atlas.v61.reliability import acquire,source_health,components

class Recovery(unittest.TestCase):
    def setUp(self):
        self.now=dt.datetime(2026,12,15,12,tzinfo=dt.timezone.utc)
        self.good=envelope({'schema':'TEST','generated_at':self.now.isoformat()})
    def fetch(self,read,previous=None,now=None):
        return acquire('feed','latest.json','TEST',60,now or self.now,read,previous,sleep=lambda _:None,timer=lambda:0)
    def test_primary_outage_uses_verified_second_transport(self):
        def read(url,_):
            if 'raw.githubusercontent' in url:raise OSError('secret is never logged')
            return self.good
        data,state=self.fetch(read)
        self.assertEqual(data['schema'],'TEST')
        self.assertEqual(len(state['attempts']),3)
        self.assertEqual(state['last_source'].split('/')[2],'cdn.jsdelivr.net')
        self.assertNotIn('secret',str(state))
    def test_stale_cdn_and_bad_hash_fail_closed(self):
        stale=envelope({'schema':'TEST','generated_at':(self.now-dt.timedelta(seconds=61)).isoformat()})
        value,state=self.fetch(lambda url,_:dict(self.good,sha256='bad') if 'raw.' in url else stale)
        self.assertIsNone(value)
        self.assertEqual(state['success_rate'],0)
        self.assertEqual({a['code'] for a in state['attempts']},{'HASH','STALE'})
    def test_recovery_keeps_watermark_and_measures_outage(self):
        _,failed=self.fetch(lambda *_:{})
        now=self.now+dt.timedelta(seconds=30)
        data,state=self.fetch(lambda *_:self.good,failed,now)
        self.assertIsNotNone(data)
        self.assertEqual(state['recovery_seconds'],30)
        self.assertEqual(state['success_rate'],.5)
        self.assertEqual(state['last_payload_at'],self.now.isoformat())
    def test_open_circuit_skips_until_half_open(self):
        _,failed=self.fetch(lambda *_:{})
        _,failed=self.fetch(lambda *_:{},failed)
        data,blocked=self.fetch(lambda *_:self.good,failed)
        self.assertIsNone(data)
        self.assertTrue(all(a['status']=='CIRCUIT_OPEN' for a in blocked['attempts']))
        later=self.now+dt.timedelta(seconds=121)
        good=envelope({'schema':'TEST','generated_at':later.isoformat()})
        data,state=self.fetch(lambda *_:good,blocked,later)
        self.assertIsNotNone(data)
        self.assertEqual(state['providers']['raw']['failures'],0)
    def test_rollback_rejected_even_if_within_sla(self):
        _,state=self.fetch(lambda *_:self.good)
        old=envelope({'schema':'TEST','generated_at':(self.now-dt.timedelta(seconds=1)).isoformat()})
        data,state=self.fetch(lambda *_:old,state)
        self.assertIsNone(data)
        self.assertIn('ROLLBACK',str(state['attempts']))
    def test_health_expires_during_collection(self):
        data,state=self.fetch(lambda *_:self.good)
        health=source_health(data,state,self.now+dt.timedelta(seconds=61),60)
        self.assertEqual(health['status'],'UNAVAILABLE')
        self.assertEqual(health['last_success_at'],self.now.isoformat())
        self.assertEqual(health['age_seconds'],61)
    def test_future_timestamp_not_accepted(self):
        future=envelope({'schema':'TEST','generated_at':(self.now+dt.timedelta(seconds=1)).isoformat()})
        self.assertIsNone(self.fetch(lambda *_:future)[0])

class Components(unittest.TestCase):
    def test_file_freshness_does_not_make_old_price_fresh(self):
        now=dt.datetime(2026,12,15,12,tzinfo=dt.timezone.utc)
        market={'ts_utc':now.isoformat(),'top50':{'items':[{'symbol':'BTC','price_usd':100,'price_at':(now-dt.timedelta(seconds=61)).isoformat()}]}}
        result=components(market,now)
        self.assertEqual(result['price_reference']['fresh'],0)
        self.assertEqual(result['price_reference']['rows'][0]['status'],'STALE')
        self.assertEqual(result['nav']['status'],'UNAVAILABLE')
        self.assertNotEqual(result['live_price_stream']['status'],'FRESH')
    def test_zero_funding_valid_but_missing_clock_invalid(self):
        now=dt.datetime(2026,12,15,12,tzinfo=dt.timezone.utc)
        m={'assets':[{'symbol':'BTC','fr_pct':0,'funding_observed_at':now.isoformat(),'oi_usd':100}]}
        r=components(m,now)
        self.assertEqual(r['funding']['fresh'],1)
        self.assertEqual(r['open_interest']['fresh'],0)

if __name__=='__main__':unittest.main()
