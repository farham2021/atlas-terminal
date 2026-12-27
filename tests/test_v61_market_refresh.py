import datetime as dt
import json
import os
import unittest
from unittest.mock import patch

from atlas.v61.analytics import UTC, envelope
from atlas.v61.market_refresh import confirm_market, observed_derivatives
from atlas.v61.radar_refresh import checkout_public

NOW = dt.datetime(2026, 12, 27, 18, 25, tzinfo=UTC)
SHA = 'a'*40


def ago(secs):
    return (NOW-dt.timedelta(seconds=secs)).isoformat()


def snapshot(age=100):
    data = dict(instrument='BTC-USDT-SWAP', oi_at=ago(120), funding_observed_at=ago(100))
    return {'schema':'ATLAS_JEV_V3','status':'PARTIAL','ts_utc':ago(age),
            'tokens_used':0,'supabase_reads':0,'metals':{k:{'symbol':k,'status':'UNAVAILABLE'} for k in ('XAUUSD','XAGUSD')},'us':{'symbols':[]},
            'macro':{'events':[]},'radar':{},'news':{},'iran':{'items':[],'funds':[],'fx':[]},
            'oos_baseline':{},'errors':{},
            'reports':{k:{'status':'NO_DATA','rows':[]} for k in ('HOURLY','DEEP4H','DAILY16','NIGHTLY23')},
            'derivatives':{'symbols':{'BTC':dict(data,status='OK',source='OKX_SWAP',
                                            funding_rate_pct=0,open_interest_usd=777)}},
            'assets':[dict(data,derivatives_source='OKX_SWAP',fr_pct=0,oi_usd=777,symbol='BTC')]}


class Confirmation(unittest.TestCase):
    def read(self,env,prev=None,old=None):
        return confirm_market(old or {},prev or {},NOW,lambda k:(SHA,env),lambda:NOW)

    def test_bad_hash_or_wrong_contract_fails_closed(self):
        env=envelope(snapshot());env['sha256']='1'*64
        self.assertFalse(self.read(env,old=snapshot(1200))[0])
        self.assertFalse(self.read(envelope(dict(snapshot(),tokens_used=50)))[0])
        self.assertFalse(self.read(envelope(dict(snapshot(),assets=[])))[0])

    def test_delayed_http_uses_verified_pin_without_clock_renewal(self):
        p=snapshot()
        res,state=self.read(envelope(p),{'last_payload_at':ago(1100),'failed_cycles':3},snapshot(1100))
        self.assertEqual(res,p)
        self.assertEqual(state['market_recheck'],{'status':'VERIFIED','commit':SHA})
        self.assertEqual(state['failed_cycles'],3)
        self.assertEqual(state['last_payload_at'],ago(100))

    def test_fresh_http_no_recheck(self):
        p=snapshot()
        self.assertEqual(confirm_market(p,{},NOW,lambda k:self.fail())[0],p)

    def test_conflicts_and_rollback_do_not_produce_an_observation(self):
        for t in (50,100):
            prior={'last_payload_at':ago(t),'last_payload_sha256':'b'*64}
            self.assertFalse(self.read(envelope(snapshot()),prior)[0])
        self.assertFalse(self.read(envelope(snapshot(1200)),old=dict(snapshot(1200),status='OK'))[0])
        for code in ('HASH','SCHEMA','CONFLICT','ROLLBACK'):
            self.assertFalse(self.read(envelope(snapshot()),{'attempts':[{'code':code}]})[0])

    def test_previous_hour_future_or_expired_pin_not_used(self):
        for age in (1501,4501,-1):
            self.assertFalse(self.read(envelope(snapshot(age)))[0])

    def test_outage_preserves_only_still_valid_http_copy(self):
        def missing(k):raise OSError('sensitive text')
        for age in (901,4501):
            p,state=confirm_market(snapshot(age),{},NOW,missing,lambda:NOW)
            self.assertEqual(bool(p),age<=4500)
            self.assertNotIn('sensitive text',str(state))

    def test_fixed_git_source_and_size(self):
        with patch.dict(os.environ,{'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'farham2021/atlas-terminal'}):
            with patch('subprocess.check_output',side_effect=[b'',SHA.encode(),b'45000',json.dumps(envelope(snapshot())).encode()])as git:
                with self.assertRaises(ValueError):checkout_public('arbitrary')
                self.assertEqual(checkout_public('market'),(SHA,envelope(snapshot())))
                self.assertIn('refs/heads/atlas-jev-feed',git.call_args_list[0].args[0])
                self.assertEqual(git.call_args.args[0][-1],SHA+':atlas_state.jev.json')
            with patch('subprocess.check_output',side_effect=[b'',SHA.encode(),b'2000001']):
                with self.assertRaises(ValueError):checkout_public('market')


class Observations(unittest.TestCase):
    def project(self,p):
        return observed_derivatives(p,'BTC','PERPETUAL',NOW)

    def test_funding_can_be_zero_and_spot_has_no_derivatives(self):
        d=self.project(snapshot())
        self.assertEqual(d['status'],'AVAILABLE')
        self.assertEqual(d['funding_rate_pct'],0)
        self.assertEqual(observed_derivatives(snapshot(),'BTC','SPOT',NOW)['status'],'NOT_APPLICABLE_TO_SPOT')

    def test_cross_venue_mismatch_or_duplicate_invalid(self):
        p=snapshot();p['assets'][0]['derivatives_source']='OTHER'
        self.assertEqual(self.project(p)['status'],'UNAVAILABLE')
        p=snapshot();p['assets'].append(p['assets'][0])
        self.assertEqual(self.project(p)['status'],'UNAVAILABLE')

    def test_validity_of_funding_and_oi_clocks_is_independent(self):
        for age,expected in ((900,'FRESH'),(901,'STALE'),(-1,'INVALID')):
            p=snapshot()
            for r in (p['assets'][0],p['derivatives']['symbols']['BTC']):
                r['funding_observed_at']=ago(age)
            d=self.project(p)
            self.assertEqual(d['funding_status'],expected)
            self.assertEqual(d['funding_rate_pct'],0 if age==900 else None)
            self.assertEqual(d['open_interest_usd'],777)

    def test_invalid_or_conflicting_open_interest_is_quarantined(self):
        for v in [0,None,False,1234,float('nan')]:
            p=snapshot();p['assets'][0]['oi_usd']=v
            d=self.project(p)
            self.assertEqual(d['status'],'PARTIAL')
            self.assertIsNone(d['open_interest_usd'])
