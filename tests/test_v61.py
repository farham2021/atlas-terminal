import copy,datetime as dt,json,math,unittest
from atlas.v61.analytics import *
from atlas.v61.forward import advance,new_journal
from atlas.v61.news import translate_events
N=dt.datetime(2026,12,14,16,tzinfo=UTC)
def asset():
    four=boundary(N,'4H').isoformat();hour=boundary(N,'1H').isoformat();day=boundary(N,'1D').isoformat()
    return {'symbol':'ETH','source':'OKX_SWAP','paper_only':True,'research_mode':'RESEARCH_ONLY','side':'LONG','mtf_aligned':True,'signal_id':'a'*32,'model_version':'fixture','candle_closed_at':four,'entry':100.,'sl':90.,'tp1':120.,'tp2':135.,'timeframes':{'1d':{'status':'OK','bars':220,'ema_period':200,'source':'OKX_SWAP','closed_at':day},'4h':{'status':'OK','source':'OKX_SWAP','closed_at':four},'1h':{'status':'OK','source':'OKX_SWAP','closed_at':hour,'price':100.}}}
def snapshot(a=None):return {'schema':'ATLAS_JEV_V3','status':'PARTIAL','ts_utc':N.isoformat(),'assets':[a or asset()]}
def bars(n=250,tf='1H'):
    end=boundary(N,tf);step=TF[tf];return [[int((end-dt.timedelta(seconds=(n-i)*step)).timestamp()*1000),100+i*.02,101+i*.02,99+i*.02,100.2+i*.02,10+i%3] for i in range(n)]
class Integrity(unittest.TestCase):
    def test_hash_and_rollback(self):
        p={'schema':'test','generated_at':N.isoformat()};e=envelope(p);self.assertEqual(unpack(e,'test',N,10),p)
        e['payload']+=' ';self.assertRaises(ValueError,unpack,e,'test')
        self.assertRaises(ValueError,unpack,envelope(p),'test',N,10,{'generated_at':(N+dt.timedelta(seconds=1)).isoformat()})
    def test_no_nan(self):self.assertRaises(ValueError,canonical,{'p':float('nan')})
class Technical(unittest.TestCase):
    def test_all_indicators_have_real_basis(self):
        x=technical(bars(),'1H',N,'fixture','ETH-USDT');self.assertEqual(x['bars'],250);self.assertIsNotNone(x['ema200']);self.assertTrue(0<=x['rsi14']<=100);self.assertGreater(x['atr14'],0);self.assertAlmostEqual(x['returns'][-1][1],math.log(bars()[-1][4]/bars()[-2][4]))
    def test_gap_and_unclosed_and_missing(self):
        a=bars();self.assertRaises(ValueError,technical,a[:-1],'1H',N,'v','s');self.assertRaises(ValueError,technical,a[:50]+a[51:],'1H',N,'v','s')
        b=bars();b.append([int(N.timestamp()*1000),100,110,90,100,1]);self.assertEqual(len(validate_bars(b,'1H',N)),250)
    def test_conflicting_duplicates(self):
        a=bars();b=list(a[-1]);b[-1]+=1;self.assertRaises(ValueError,validate_bars,a+[b],'1H',N)
    def test_daily_220_unchanged(self):
        x=technical(bars(219,'1D'),'1D',N,'fixture','s');self.assertFalse(x['daily_gate']);self.assertIsNone(x['ema200'])
    def test_month_and_week_calendar_boundaries(self):
        feb=dt.datetime(2026,2,1,tzinfo=UTC);self.assertEqual(next_bar(feb,'1M'),dt.datetime(2026,3,1,tzinfo=UTC));self.assertEqual(boundary(N,'1W').weekday(),0)
    def test_no_future_swings(self):
        a=bars();x=technical(a,'1H',N,'v','s');b=copy.deepcopy(a);b[-1][2]=1000000;y=technical(b,'1H',N,'v','s');self.assertEqual(x['liquidity']['buy_side'],y['liquidity']['buy_side'])
class Gate(unittest.TestCase):
    def test_ready_is_research_not_order(self):
        a=asset();d=gate(a,snapshot(a),N);self.assertEqual(d['state'],'REVIEW');self.assertFalse(d['execution_authorized'])
    def test_missing_220_blocks(self):
        a=asset();a['timeframes']['1d']['bars']=219;d=gate(a,snapshot(a),N);self.assertIn('daily_220',d['reasons'])
    def test_current_hour_and_venue(self):
        a=asset();a['timeframes']['1h']['closed_at']=(N-dt.timedelta(hours=1)).isoformat();d=gate(a,snapshot(a),N);self.assertIn('current_1h',d['reasons']);a=asset();a['timeframes']['1d']['source']='OTHER';self.assertIn('daily_220',gate(a,snapshot(a),N)['reasons'])
    def test_costs_and_entry_distance(self):
        a=asset();a['tp2']=120.;self.assertIn('rr_after_cost',gate(a,snapshot(a),N)['reasons']);a=asset();a['timeframes']['1h']['price']=101;self.assertIn('entry_distance',gate(a,snapshot(a),N)['reasons'])
    def test_observation_fallback_never_promoted(self):
        a=asset();a['source']='GATE_USDT';a['research_mode']='OBSERVATION_ONLY';self.assertIn('canonical_research',gate(a,snapshot(a),N)['reasons'])
class Universe(unittest.TestCase):
    def test_stale_rank_stays_catalog_not_tradable(self):
        rows=[{'id':str(i),'symbol':'C'+str(i),'name':'Coin','market_cap_rank':i,'current_price':100,'last_updated':(N-dt.timedelta(days=2) if i==8 else N).isoformat()} for i in range(1,101)]
        categories={'groups':{k:{'ids':['test-only-unranked'],'received_at':N.isoformat()} for k in ('stablecoins','wrapped-tokens')}}
        spot={r['symbol']+'_USDT':{'trade_status':'tradable'} for r in rows};u=universe(rows,spot,{},[],N,categories);self.assertEqual(len(u['global_top50']),50);self.assertEqual(u['fresh_global_prices'],49);self.assertEqual(u['global_top50'][7]['price_status'],'STALE');self.assertNotIn(8,[r['global_rank'] for r in u['tradable_top50']]);self.assertEqual(u['tradable_top50'][-1]['global_rank'],51)
    def test_symbol_collision_excluded(self):
        rows=[{'id':str(i),'symbol':'SAME','market_cap_rank':i,'current_price':10,'last_updated':N.isoformat()} for i in (1,2)];u=universe(rows,{'SAME_USDT':{'trade_status':'tradable'}},{},[],N);self.assertEqual(u['tradable_top50'],[])
class Fx(unittest.TestCase):
    def test_triangulates_without_cash_claim_or_unit_confusion(self):
        base={'symbol':'USD_IRR','price_toman':100000,'captured_at':N.isoformat(),'source':'fixture'};rates=[{'base':'USD','quote':c,'rate':v,'date':N.date().isoformat()} for c,v in [('EUR',.8),('AED',4),('TRY',40)]];r=fx_coverage([base],rates,N);self.assertEqual(r['effective'],4);self.assertEqual(r['direct'],1);eur=next(x for x in r['rows'] if x['symbol']=='EUR_PROXY');self.assertEqual(eur['price_toman'],125000);self.assertEqual(eur['price'],1250000);self.assertEqual(eur['data_class'],'COMPUTED')
    def test_stale_base_cannot_create_effective_rates(self):
        base={'symbol':'USD_IRR','price_toman':100000,'captured_at':(N-dt.timedelta(hours=3)).isoformat()};self.assertEqual(fx_coverage([base],[{'base':'USD','quote':'EUR','rate':.8,'date':N.date().isoformat()}],N)['effective'],0)
class Forward(unittest.TestCase):
    def test_starts_today_without_six_month_backfill(self):
        a=asset();s=snapshot(a);j=advance(None,s,[gate(a,s,N)],N);self.assertEqual(j['started_at'],N.isoformat());self.assertEqual(len(j['records']),1);self.assertEqual(j['records'][0]['entered_at'],N.isoformat());self.assertIsNone(j['metrics']['win_rate'])
    def test_no_duplicate_signal_and_post_entry_time_required(self):
        a=asset();s=snapshot(a);d=gate(a,s,N);j=advance(None,s,[d],N);j2=advance(j,s,[d],N);self.assertEqual(len(j2['records']),1);self.assertEqual(j2['records'][0]['fills'],[])
    def test_partial_tp_and_stop_are_observed_prices_with_cost(self):
        a=asset();s=snapshot(a);j=advance(None,s,[gate(a,s,N)],N);at=N+dt.timedelta(hours=1);s['ts_utc']=at.isoformat();a['timeframes']['1h'].update(price=121.,closed_at=at.isoformat());j=advance(j,s,[],at);r=j['records'][0];self.assertTrue(r['tp1_taken']);self.assertEqual(r['status'],'OPEN');self.assertGreater(r['realized_pnl'],0);self.assertAlmostEqual(j['metrics']['realized_pnl'],r['realized_pnl']);at+=dt.timedelta(hours=1);s['ts_utc']=at.isoformat();a['timeframes']['1h'].update(price=98.,closed_at=at.isoformat());j=advance(j,s,[],at);r=j['records'][0];self.assertEqual(r['status'],'CLOSED');self.assertEqual(r['exit'],98.);self.assertEqual(r['exit_reason'],'SL_REFERENCE');self.assertGreater(r['costs'],0)
    def test_risk_cap(self):
        a=asset();s=snapshot(a);j=advance(None,s,[gate(a,s,N)],N);self.assertLessEqual(j['portfolio_risk']['open_risk_fraction'],.045);self.assertLessEqual(j['records'][0]['leverage'],3)
class Stats(unittest.TestCase):
    def test_pnl_and_ratios_insufficient_samples(self):
        rows=[{'status':'CLOSED','realized_pnl':10.,'closed_at':N.isoformat(),'costs':1,'symbol':'ETH'},{'status':'CLOSED','realized_pnl':-5.,'closed_at':(N+dt.timedelta(hours=1)).isoformat(),'costs':1,'symbol':'ETH'}];m=performance(rows);self.assertEqual(m['profit_factor'],2);self.assertEqual(m['win_rate'],.5);self.assertEqual(m['expectancy'],2.5);self.assertIsNone(m['sharpe']);self.assertGreater(m['max_drawdown'],0)
    def test_alignment_not_zero_fill(self):
        one={'status':'OK','returns':[[i,float(i%3)] for i in range(90)]};two={'status':'OK','returns':[[i,float(i%3)] for i in range(40,100)]};m=correlations({'A':one,'B':two});ab=next(x for x in m['rows'] if x['a']=='A' and x['b']=='B');self.assertEqual(ab['samples'],50);self.assertIsNone(ab['correlation'])
class Oos(unittest.TestCase):
    def samples(self):return [{'id':str(i),'decision_at':(N+dt.timedelta(days=i)).isoformat(),'label_end':(N+dt.timedelta(days=i,hours=1)).isoformat(),'net_r':.1 if i%2 else -.05,'cost_r':.01,'kind':'FORWARD_PAPER'} for i in range(180)]
    def test_walk_forward_purges_and_never_approves_production(self):
        r=walk_forward(self.samples());self.assertGreaterEqual(len(r['folds']),3);self.assertTrue(all(stamp(f['train_until'])<stamp(f['test_from']) for f in r['folds']));self.assertFalse(r['production_approved'])
    def test_oos_labels_do_not_select_training_parameters(self):
        s=self.samples();r=walk_forward(s);v=copy.deepcopy(s)
        for row in v[65:85]:row['net_r']=-100
        b=walk_forward(v);self.assertEqual(r['folds'][0]['weight'],b['folds'][0]['weight'])
    def test_mixed_and_uncosted_rejected(self):
        s=self.samples();s[0]['kind']='BACKTEST';self.assertRaises(ValueError,walk_forward,s);s=self.samples();s[0]['cost_r']=None;self.assertRaises(ValueError,walk_forward,s)
class Translation(unittest.TestCase):
    def test_budget_cache_and_unreviewed_label(self):
        events=[{'title_original':'Market news','summary_original':'Rates changed','published_at':N.isoformat()}];calls=[]
        def read(*a):calls.append(a);return {'responseStatus':200,'responseData':{'translatedText':'خبر بازار'}}
        rows,cache=translate_events(events,None,N,read);self.assertIn('MACHINE',rows[0]['translation_status']);rows,c=translate_events(events,cache,N,read);self.assertEqual(len(calls),2);self.assertIn('CACHED',rows[0]['translation_status'])
    def test_exhaustion_cannot_be_reported_as_translation(self):
        rows,_=translate_events([{'title_original':'News'}],{'day':N.date().isoformat(),'used_chars':4500},N,lambda *a:None);self.assertIsNone(rows[0]['title_fa']);self.assertEqual(rows[0]['translation_status'],'FREE_DAILY_BUDGET_PENDING')
if __name__=='__main__':unittest.main()
