"""Candidate public RSS sources; registration does not imply availability."""
SOURCES = {
 "coindesk": ("crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
 "cointelegraph": ("crypto", "https://cointelegraph.com/rss"),
 "fed": ("macro", "https://www.federalreserve.gov/feeds/press_all.xml"),
 "bls": ("macro", "https://www.bls.gov/feed/news_release/rss.xml"),
 "ecb": ("macro", "https://www.ecb.europa.eu/rss/press.html"),
 "bea": ("macro", "https://www.bea.gov/rss/rss.xml"),
 "sec": ("equity", "https://www.sec.gov/news/pressreleases.rss"),
}
DEFERRED = ("x",)
REQUIRES_VALIDATION = ("cryptopanic","newsapi","gdelt","fred","nasdaq","whale_alert","dexscreener","geckoterminal","world_gold_council","cme","usgs","binance","okx","coinbase","codal","tsetmc","cbi","sena")
def initial_health():
    return {name: {"category": category, "status": "UNVERIFIED", "last_success": None} for name,(category,url) in SOURCES.items()}
