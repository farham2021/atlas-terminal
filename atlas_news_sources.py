"""Exact 25-source inventory. X is deferred. No paid, authenticated, or scraping fallback."""
from urllib.parse import urlencode
# category, adapter, URL, maximum acceptable source age hours, origin
SOURCES={
"coindesk":("crypto","blocked","TERMS_PERMISSION_REQUIRED",0,"coindesk"),
"cointelegraph":("crypto","blocked","TERMS_PERMISSION_REQUIRED",0,"cointelegraph"),
"fed":("macro","rss","https://www.federalreserve.gov/feeds/press_all.xml",168,"federalreserve.gov"),
"bls":("macro","bls_data","https://api.bls.gov/publicAPI/v1/timeseries/data/CUUR0000SA0",0,"bls.gov"),
"ecb":("macro","rss","https://www.ecb.europa.eu/rss/press.html",168,"ecb.europa.eu"),
"bea":("macro","rss","https://apps.bea.gov/rss/rss.xml",168,"bea.gov"),
"sec":("equity","rss","https://www.sec.gov/news/pressreleases.rss",168,"sec.gov"),
"cryptopanic":("crypto","blocked","FREE_KEY_AND_TERMS_UNVERIFIED",0,"cryptopanic"),
"newsapi":("global","blocked","FREE_PRODUCTION_PROHIBITED",0,"newsapi"),
"gdelt":("global","gdelt","https://api.gdeltproject.org/api/v2/doc/doc?"+urlencode({"query":"(bitcoin OR ethereum OR gold OR copper OR stocks OR inflation)","mode":"ArtList","format":"json","maxrecords":30,"timespan":"24h"}),48,"gdeltproject.org"),
"fred":("macro","blocked","API_KEY_REQUIRED",0,"fred"),
"nasdaq":("equity","rss","https://nasdaqtrader.com/rss.aspx?categorylist=0&feed=currentheadlines",168,"nasdaqtrader.com"),
"whale_alert":("whale","blocked","NO_VERIFIED_FREE_LIVE_PLAN",0,"whale_alert"),
"dexscreener":("meme","dex","https://api.dexscreener.com/token-profiles/latest/v1",0,"dexscreener.com"),
"geckoterminal":("meme","gecko","https://api.geckoterminal.com/api/v2/networks/trending_pools",0,"geckoterminal.com"),
"world_gold_council":("metals","blocked","NO_VERIFIED_PERMITTED_FEED",0,"world_gold_council"),
"cme":("metals","rss","https://investor.cmegroup.com/rss/news-releases.xml",168,"cmegroup.com"),
"usgs":("metals","rss","https://www.usgs.gov/news/minerals/feed",2160,"usgs.gov"),
"binance":("crypto","binance_data","https://data-api.binance.vision/api/v3/ticker/24hr?symbol=BTCUSDT",0,"binance.com"),
"okx":("crypto","okx","https://www.okx.com/api/v5/support/announcements",168,"okx.com"),
"coinbase":("crypto","coinbase","https://status.coinbase.com/api/v2/incidents.json",168,"status.coinbase.com"),
"codal":("iran","blocked","NO_VERIFIED_PERMITTED_FEED",0,"codal"),
"tsetmc":("iran","tsetmc","https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch?"+urlencode([("market","0"),("withBestLimits","false"),("hEven","0"),("RefID","0")]+[(f"paperTypes[{i}]",str(i+1)) for i in range(9)]),0,"tsetmc.com"),
"cbi":("iran","rss","https://www.cbi.ir/NewsRss.aspx?ln=fa",168,"cbi.ir"),
"sena":("iran","blocked","NO_VERIFIED_PERMITTED_FEED",0,"sena"),
}
DEFERRED=("x",)
REQUIRES_VALIDATION=tuple(SOURCES)
def initial_health():
    return {k:{"category":v[0],"status":"UNVERIFIED","last_success":None} for k,v in SOURCES.items()}
