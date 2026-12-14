import unittest,datetime as d,json
from atlas_news_sources import SOURCES
from atlas_news_agent import *
NOW=d.datetime(2026,12,11,20,tzinfo=d.timezone.utc)
class NewsAgentTests(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(SOURCES),25);self.assertNotIn("x",SOURCES)
    def test_block_no_network(self):
        def no(url):self.fail("blocked source invoked network")
        self.assertEqual(source_agent("newsapi",NOW,no)[1]["status"],"BLOCKED")
    def test_rss_actual_publication(self):
        body=b'<rss><channel><item><title>Release</title><link>https://www.federalreserve.gov/release</link><pubDate>Fri, 11 Dec 2026 19:00:00 GMT</pubDate></item></channel></rss>'
        _,h,ev=source_agent("fed",NOW,lambda u:body)
        self.assertEqual(h["status"],"NEWS_OK");self.assertEqual(len(ev),1)
        self.assertEqual(source_agent("fed",NOW+d.timedelta(days=8),lambda u:body)[1]["status"],"STALE")
    def test_invalid_and_unsafe(self):
        for b in [b"<html>blocked</html>",b'<!DOCTYPE rss [<!ENTITY a "test">]><rss/>',b'<rss><channel><item><title>Fake</title><link>https://fake.example/x</link><pubDate>Fri, 11 Dec 2026 19:00:00 GMT</pubDate></item></channel></rss>']:
            self.assertEqual(source_agent("fed",NOW,lambda u:b)[1]["status"],"UNAVAILABLE")
    def test_official_http_and_relative_links(self):
        self.assertEqual(official_link("http://www.nasdaqtrader.com/a","nasdaqtrader.com","https://nasdaqtrader.com/rss"),"https://www.nasdaqtrader.com/a")
        self.assertEqual(official_link("/news/a","usgs.gov","https://www.usgs.gov/news/feed"),"https://www.usgs.gov/news/a")
        self.assertIsNone(official_link("https://evil.example/a","usgs.gov","https://www.usgs.gov/news/feed"))
    def test_data_not_news(self):
        _,h,e=source_agent("dexscreener",NOW,lambda u:b'[{"chainId":"solana","tokenAddress":"abc","url":"https://dexscreener.com/solana/abc"}]')
        self.assertEqual(h["status"],"DATA_ONLY");self.assertEqual(e,[])
    def test_no_independence_invention(self):
        e={"source":"okx","origin_group":"okx.com","_title":"OKX to list Token (BTC) for spot trading","symbols":[],"direction":"NEUTRAL","url":"https://www.okx.com/help/a","published_at":NOW.isoformat(),"verified":True}
        classify(e,{"BTC"});self.assertEqual(e["direction"],"BULLISH")
        c=consensus([e,e],"BTC",{"verified":True,"fresh":True,"direction":"BULLISH"},now=NOW)
        self.assertEqual(c["status"],"WATCH");self.assertFalse(c["execution_authorized"])
    def test_independent_primary_consensus_and_conflict(self):
        base={"verified":True,"symbols":["BTC"],"direction":"BEARISH","published_at":NOW.isoformat(),"event":"TRADING_SUSPENSION"}
        a={**base,"source":"okx","origin_group":"okx.com","url":"https://www.okx.com/help/test"}
        b={**base,"source":"coinbase","origin_group":"status.coinbase.com","url":"https://status.coinbase.com/incidents/test"}
        m={"verified":True,"fresh":True,"direction":"BEARISH"}
        self.assertEqual(consensus([a,b],"BTC",m,now=NOW)["status"],"RESEARCH_WARNING")
        self.assertEqual(consensus([a,a],"BTC",m,now=NOW)["status"],"WATCH")
        self.assertEqual(consensus([a,{**b,"direction":"BULLISH"}],"BTC",m,now=NOW)["status"],"WATCH")
        self.assertEqual(consensus([a,b],"BTC",{**m,"fresh":False},now=NOW)["status"],"WATCH")
    def test_learning_first_quote_after_observation(self):
        e={"source":"fed","event":"MONETARY_POLICY","clock":"PUBLISHED","published_at":NOW.isoformat(),"url":"https://www.federalreserve.gov/release"}
        def snap(at,price):return {"assets":[{"symbol":"BTC","timeframes":{"1h":{"closed_at":at.isoformat(),"price":price,"source":"OKX_SWAP","status":"OK"}}}]}
        first=learning({},[e],[],snap(NOW-d.timedelta(minutes=5),100),NOW)
        self.assertEqual(first["pending"],1);self.assertIsNone(first["records"][0]["entry"])
        second=learning({"learning":first},[],[],snap(NOW+d.timedelta(hours=1),101),NOW+d.timedelta(hours=1))
        self.assertEqual(second["records"][0]["entry"]["price"],101)
        third=learning({"learning":second},[],[],snap(NOW+d.timedelta(hours=25),103),NOW+d.timedelta(hours=25))
        self.assertEqual(third["evaluated"],1);self.assertIsNone(third["hit_rate"]);self.assertFalse(third["weights_changed"])
    def test_hash_tamper(self):
        e=envelope({"schema":SCHEMA});self.assertEqual(unpack(json.dumps(e),SCHEMA)["schema"],SCHEMA)
        e["payload"]+=" ";self.assertRaises(ValueError,unpack,json.dumps(e),SCHEMA)
    def test_learning_no_fake_samples(self):
        q=learning({},[],[],{},NOW);self.assertEqual(q["evaluated"],0);self.assertFalse(q["weights_changed"])
