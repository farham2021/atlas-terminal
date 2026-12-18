import copy,datetime as dt,unittest
from atlas.v61.analytics import universe
N=dt.datetime(2026,12,15,tzinfo=dt.timezone.utc)
class CatalogValidation(unittest.TestCase):
    def row(self,i=1):return {'id':str(i),'symbol':'C'+str(i),'market_cap_rank':i,'current_price':100,'last_updated':N.isoformat()}
    def test_conflicting_rank_quarantines_all_contenders(self):
        a=self.row();b=self.row(2);b['market_cap_rank']=1
        u=universe([a,b],{},{},[],N)
        self.assertEqual(u['global_top50'],[]);self.assertEqual(u['quarantined_ranks'],[1])
    def test_conflicting_identity_rejected_but_exact_duplicate_deduplicated(self):
        a=self.row();b=copy.deepcopy(a);b['current_price']=200
        self.assertEqual(universe([a,b],{},{},[],N)['quarantined_ids'],['1'])
        self.assertEqual(len(universe([a,copy.deepcopy(a)],{},{},[],N)['global_top50']),1)
    def test_stale_perpetual_price_is_not_tradable(self):
        a=self.row();meta={'C1_USDT':{'type':'direct','in_delisting':False,'status':'trading'}}
        self.assertEqual(len(universe([a],{},meta,[],N)['perpetual_top50']),1)
        self.assertEqual(universe([a],{},meta,[],N+dt.timedelta(seconds=3601))['perpetual_top50'],[])
    def test_invalid_price_is_not_merely_old(self):
        a=self.row();a['current_price']=-1
        self.assertEqual(universe([a],{},{},[],N)['global_top50'][0]['price_status'],'INVALID')
    def test_subsets_backfill_but_global_rank_is_preserved(self):
        rows=[self.row(i) for i in range(1,80)]
        spot={r['symbol']+'_USDT':{'trade_status':'tradable'} for r in rows if r['market_cap_rank']>20}
        categories={'groups':{k:{'ids':['test-only-unranked'],'received_at':N.isoformat()} for k in ('stablecoins','wrapped-tokens')}}
        u=universe(rows,spot,{},[],N,categories)
        self.assertEqual([r['global_rank'] for r in u['tradable_top50']],list(range(21,71)))
        self.assertEqual(u['global_top50'][-1]['global_rank'],50)
    def test_expired_price_cannot_enter_opportunity_list(self):
        d={'state':'REVIEW','symbol':'C1','readiness_score':100}
        self.assertEqual(universe([self.row()],{},{},[d],N+dt.timedelta(seconds=3601))['opportunity_top50'],[])
if __name__=='__main__':unittest.main()
