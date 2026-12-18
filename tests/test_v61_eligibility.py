import copy,datetime as dt,unittest
from atlas.v61.eligibility import collect,valid_groups,CATEGORIES
from atlas.v61.analytics import universe
N=dt.datetime(2026,12,18,tzinfo=dt.timezone.utc)
class Eligibility(unittest.TestCase):
    def evidence(self):return {'groups':{k:{'ids':['1' if k=='stablecoins' else '2'],'received_at':N.isoformat()} for k in CATEGORIES}}
    def rows(self):return [{'id':str(i),'symbol':'C'+str(i),'market_cap_rank':i,'current_price':100,'last_updated':N.isoformat()} for i in range(1,101)]
    def test_filter_backfills_without_changing_global_rank_or_membership(self):
        rows=self.rows();spot={r['symbol']+'_USDT':{'trade_status':'tradable'} for r in rows}
        u=universe(rows,spot,{},[],N,self.evidence())
        self.assertEqual([r['global_rank'] for r in u['tradable_top50']],list(range(3,53)))
        self.assertEqual([r['global_rank'] for r in u['global_top50']],list(range(1,51)))
        self.assertEqual(u['category_decisions'][0]['reasons'],['stablecoins'])
        self.assertEqual(u['category_decisions'][1]['reasons'],['wrapped-tokens'])
    def test_unknown_and_stale_classification_fail_closed_for_tradable(self):
        rows=self.rows();spot={r['symbol']+'_USDT':{'trade_status':'tradable'} for r in rows}
        for state in (None,{},self.evidence()):
            at=N+dt.timedelta(days=2) if state else N
            # Keep quote timestamps current so classification, not quote age, rejects.
            for r in rows:r['last_updated']=at.isoformat()
            u=universe(rows,spot,{},[],at,state)
            self.assertEqual(u['tradable_top50'],[]);self.assertEqual(len(u['global_top50']),50)
            self.assertEqual(u['category_filter_status'],'UNAVAILABLE')
    def test_cached_membership_does_not_spend_requests_or_renew_clock(self):
        state=self.evidence();before=copy.deepcopy(state)
        def unexpected(_):raise AssertionError('Network must not be used')
        out=collect(state,N+dt.timedelta(hours=23),unexpected)
        self.assertTrue(out['cache_used']);self.assertEqual(out['groups'],before['groups']);self.assertEqual(state,before)
    def test_two_bounded_category_queries_and_exact_ids(self):
        calls=[]
        def read(params):calls.append(params);return [{'id':params['category']+'-fixture'}]
        out=collect({},N,read)
        self.assertEqual(len(calls),2);self.assertTrue(valid_groups(out,N))
        self.assertTrue(all(c['page']==1 and c['per_page']==250 and c['order']=='market_cap_desc' for c in calls))
    def test_failed_refresh_preserves_old_clock_and_backs_off(self):
        state=self.evidence();at=N+dt.timedelta(days=2);calls=[]
        def read(params):calls.append(params);raise ValueError('fixture outage')
        out=collect(state,at,read);again=collect(out,at+dt.timedelta(minutes=59),read)
        self.assertEqual(len(calls),2);self.assertEqual(out['groups'],state['groups'])
        self.assertEqual(again['status'],'UNAVAILABLE');self.assertFalse(valid_groups(again,at))
    def test_partial_category_response_is_not_verified(self):
        def read(params):return [{'id':'fixture'}] if params['category']=='stablecoins' else []
        out=collect({},N,read);self.assertFalse(valid_groups(out,N));self.assertEqual(out['status'],'UNAVAILABLE')
    def test_invalid_or_duplicate_identity_and_future_clock_are_rejected(self):
        for rows in ([{'id':'same'},{'id':'same'}],[{'symbol':'USDT'}],[{'id':1}]):
            self.assertFalse(valid_groups(collect({},N,lambda _:rows),N))
        self.assertFalse(valid_groups(self.evidence(),N-dt.timedelta(seconds=1)))
        for state in ([],{'groups':[]},{'groups':{'stablecoins':None}}):self.assertFalse(valid_groups(state,N))
if __name__=='__main__':unittest.main()
