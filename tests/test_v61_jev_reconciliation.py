import copy
import datetime as dt
import unittest
from unittest.mock import patch

from atlas.v61.analytics import boundary, technical
from atlas.v61.acceptance import assess
from atlas.v61.collector import fetch_bars
from atlas.v61.forward import advance
from atlas.v61.indicator_audit import reconcile
from atlas.v61.jev_reconciliation import INTERVALS, anchor, assess_inputs, checked_decisions
from test_v61 import asset, snapshot, N
from test_v61_indicator_audit import bars as sample_bars


def same_frame(tf, count=250):
    seconds = {'1D':86400, '1H':3600, '4H':14400}[tf]
    rows = [[int((boundary(N,tf)-dt.timedelta(seconds=i*seconds)).timestamp()*1000),
             100.,102.,98.,100.,1000.] for i in range(count,0,-1)]
    obs = technical(rows,tf,N,'OKX_PERPETUAL','ETH-USDT-SWAP')
    obs['indicator_audit'] = reconcile(rows,tf,N,obs)
    obs['_jev_anchor'] = anchor(rows,obs,tf,N)
    return rows,obs


def setup_pair():
    a=asset()
    a.update(price=100.,ema200=100.,rsi=50.,atr14=4.,percent_b=0.5,instrument='ETH-USDT-SWAP')
    for x in a['timeframes'].values():
        x.update(price=100.,ema200=100.,rsi14=50.,bars=250)
    return snapshot(a), [dict(symbol='ETH',market='PERPETUAL',
                        timeframes={tf:same_frame(tf)[1] for tf in INTERVALS})]


class JEVChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pair=setup_pair()

    def setUp(self):
        self.market,self.mtf=copy.deepcopy(self.pair)
        self.asset=self.market['assets'][0]

    def test_matches_all_three_and_confers_no_permission(self):
        proof=assess_inputs(self.market,self.mtf,N)
        self.assertEqual((proof['expected'],proof['matched'],proof['unavailable']),(3,3,0))
        self.assertFalse(proof['execution_authorized'])
        self.assertEqual(checked_decisions(self.market,proof,N)[0]['state'],'REVIEW')
        self.asset['side']='WAIT'
        self.assertEqual(checked_decisions(self.market,proof,N)[0]['state'],'WAIT')

    def test_every_reported_number_is_checked_and_conflict_vetoes_paper(self):
        for tf in INTERVALS:
            for key in ('price','rsi14','ema200'):
                for bad in (True,None,0.,'100',float('inf'),float('nan')):
                    m=copy.deepcopy(self.market)
                    m['assets'][0]['timeframes'][tf.lower()][key]=bad
                    self.assertEqual(assess_inputs(m,self.mtf,N)['mismatches'],1)
        for key in ('price','rsi','ema200','percent_b','atr14'):
            m=copy.deepcopy(self.market)
            m['assets'][0][key]+=0.01
            proof=assess_inputs(m,self.mtf,N)
            self.assertEqual(proof['status'],'MISMATCH')
            decisions=checked_decisions(m,proof,N)
            self.assertEqual(decisions[0]['state'],'WAIT')
            self.assertIn('jev_numeric_agreement',decisions[0]['remaining'])
            self.assertEqual(advance(None,m,decisions,N)['records'],[])

    def test_missing_or_different_contract_no_match_and_no_fabricated_mismatch(self):
        for change in ({'instrument':'ETH-USDC-SWAP'},{'source':'GATE_USDT'}):
            m=copy.deepcopy(self.market)
            m['assets'][0].update(change)
            p=assess_inputs(m,self.mtf,N)
            self.assertEqual((p['matched'],p['mismatches'],p['unavailable']),(0,0,3))
        self.market['assets'].append(self.asset)
        self.assertEqual(assess_inputs(self.market,self.mtf,N)['unavailable'],3)
        self.mtf[0]['market']='SPOT'
        p=assess_inputs(self.market,self.mtf,N)
        self.assertEqual((p['expected'],p['status']),(0,'INCOMPLETE'))

    def test_previous_hour_and_incomplete_daily_history(self):
        now=N+dt.timedelta(hours=1)
        self.assertEqual(assess_inputs(self.market,self.mtf,now)['unavailable'],1)
        self.assertEqual(assess_inputs(self.market,self.mtf,N+dt.timedelta(seconds=4501))['matched'],0)
        self.asset['timeframes']['1d']['bars']=219
        proof=assess_inputs(self.market,self.mtf,N)
        self.assertEqual(proof['matched'],2)
        self.assertEqual(checked_decisions(self.market,proof,N)[0]['state'],'WAIT')
        self.assertIsNone(same_frame('1D',219)[1]['_jev_anchor'])

    def test_collector_reuses_one_existing_read_and_exact_last_250(self):
        from test_v61_indicator_audit import N as clock
        raw=sample_bars(299,'4H')
        api={'code':'0','data':[[*r,9,8,'1'] for r in reversed(raw)]}
        with patch('atlas.v61.collector.get',return_value=api) as request:
            got=fetch_bars('ETH','4H','PERPETUAL','OKX',clock)
        request.assert_called_once()
        self.assertNotEqual(got['ema200'],got['_jev_anchor']['values']['ema200'])
        ref=technical(raw[-250:],'4H',clock,'OKX_PERPETUAL','ETH-USDT-SWAP')
        for field in ('price','ema200','rsi14','atr14'):
            self.assertAlmostEqual(got['_jev_anchor']['values'][field],ref[field],places=9)
        api['data'][0][8]='0'
        with patch('atlas.v61.collector.get',return_value=api), self.assertRaises(ValueError):
            fetch_bars('ETH','4H','PERPETUAL','OKX',clock)

    def test_readiness_cannot_use_an_expired_jev_comparison(self):
        s={'schema':'ATLAS_V61_V1','mtf':self.mtf,'health':{'market':{'at':self.market['ts_utc']}},
           'jev_reconciliation':assess_inputs(self.market,self.mtf,N)}
        def codes(now):
            return [b['code'] for b in assess(s,{},now)['blockers']]
        self.assertNotIn('JEV_SELECTED_FRAMES_NOT_RECONCILED', codes(N))
        self.assertIn('JEV_SELECTED_FRAMES_NOT_RECONCILED',codes(N+dt.timedelta(hours=1)))
        self.assertIn('JEV_PREVIOUS_HOUR',codes(N+dt.timedelta(hours=1)))
        s['jev_reconciliation']['rows'].pop()
        self.assertIn('JEV_SELECTED_FRAMES_NOT_RECONCILED',codes(N))
