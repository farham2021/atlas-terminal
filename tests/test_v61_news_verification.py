import datetime as dt,unittest
from atlas.v61.news import verification,translate_events
N=dt.datetime(2026,12,16,tzinfo=dt.timezone.utc)
class NewsVerification(unittest.TestCase):
    def event(self):return {'source':'fed','url':'https://www.federalreserve.gov/newsevents/a.htm','published_at':N.isoformat(),'clock':'PUBLISHED','verified':True,'title_original':'Policy statement'}
    def test_official_publication_does_not_claim_forecast_accuracy(self):
        r=verification(self.event(),N);self.assertEqual(r['verification_status'],'CONFIRMED');self.assertIn('not independently proven',r['verification_scope'])
    def test_public_agent_contract_omits_redundant_verified_field(self):
        e=self.event();e.pop('verified')
        self.assertEqual(verification(e,N)['verification_status'],'CONFIRMED')
        e['verified']=False
        self.assertNotEqual(verification(e,N)['verification_status'],'CONFIRMED')
    def test_aggregated_clock_is_not_primary_publisher(self):
        e=self.event();e.update(source='gdelt',url='https://news.example/story')
        r=verification(e,N);self.assertEqual(r['verification_status'],'UNVERIFIED');self.assertNotEqual(r['credibility'],'PRIMARY_PUBLISHER_METADATA')
    def test_lookalike_credentials_and_future_clock_cannot_confirm(self):
        for url in ['https://federalreserve.gov.example/story','https://user@www.federalreserve.gov/story','http://www.federalreserve.gov/story']:
            e=self.event();e['url']=url;self.assertNotEqual(verification(e,N)['verification_status'],'CONFIRMED')
        e=self.event();e['published_at']=(N+dt.timedelta(seconds=1)).isoformat();self.assertNotEqual(verification(e,N)['verification_status'],'CONFIRMED')
    def test_explicit_speculation_is_not_sold_as_fact(self):
        e=self.event();e['title_original']='Rates could fall next year'
        self.assertEqual(verification(e,N)['verification_status'],'SPECULATIVE')
    def test_old_publication_is_never_marked_fresh(self):
        e=self.event();e['published_at']=(N-dt.timedelta(hours=3)).isoformat()
        self.assertEqual(verification(e,N)['news_freshness'],'STALE_OR_UNKNOWN')
    def test_mixed_english_title_is_not_claimed_original_persian(self):
        calls=[]
        def read(*args):calls.append(1);return {'responseStatus':200,'responseData':{'translatedText':'عنوان ترجمه شده'}}
        r,_=translate_events([{'title_original':'Latest market news from ایران about rates'}],None,N,read)
        self.assertEqual(len(calls),1);self.assertNotEqual(r[0]['translation_status'],'ORIGINAL_PERSIAN')
if __name__=='__main__':unittest.main()
