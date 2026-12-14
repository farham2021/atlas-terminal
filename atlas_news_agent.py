"""Isolated public-source agents, conservative evidence gate, public metadata only."""
import argparse, concurrent.futures, datetime as dt, email.utils, hashlib, json, math, re, os, pathlib, urllib.request, urllib.error, urllib.parse, xml.etree.ElementTree as ET
from atlas_news_sources import SOURCES
from atlas_news_consensus import consensus
from atlas.market_sessions import context as session_context
UTC=dt.timezone.utc
SCHEMA="ATLAS_NEWS_INTELLIGENCE_V1"
MAX_BYTES=8_000_000
UA="ATLAS public research RSS reader (+https://github.com/farham2021/atlas-terminal)"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
def utc():return dt.datetime.now(UTC)
def stamp(v):
    try:
        if isinstance(v,(int,float)) or isinstance(v,str) and re.fullmatch(r"\d{13}",v):
            d=dt.datetime.fromtimestamp(float(v)/1000,UTC)
        else:
            try:d=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
            except (ValueError,AttributeError):
                try:d=email.utils.parsedate_to_datetime(v)
                except (ValueError,TypeError,AttributeError):
                    d=dt.datetime.strptime(v,"%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if d.tzinfo is None:return None
        return d.astimezone(UTC)
    except (TypeError,ValueError,OverflowError,OSError):return None
def clean_url(u,origin=None):
    try:
        p=urllib.parse.urlsplit(u)
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443) or len(u)>1500 or any(c.isspace() for c in u):return None
        if origin and not (p.hostname==origin or p.hostname.endswith("."+origin)):return None
        return urllib.parse.urlunsplit((p.scheme,p.netloc,p.path,p.query,""))
    except (ValueError,TypeError,AttributeError):return None
def official_link(u,origin,base):
    if not isinstance(u,str):return None
    u=urllib.parse.urljoin(base,u.strip())
    parsed=urllib.parse.urlsplit(u)
    if parsed.scheme=="http" and parsed.hostname and (parsed.hostname==origin or parsed.hostname.endswith("."+origin)):
        u=urllib.parse.urlunsplit(("https",parsed.netloc,parsed.path,parsed.query,""))
    return clean_url(u,origin)
def read(url):
    if not clean_url(url):raise ValueError("INVALID_ENDPOINT")
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"application/rss+xml, application/atom+xml, application/json, text/xml;q=0.9","Accept-Language":"en-US"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as res:
            raw=res.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:raise ValueError("SIZE_LIMIT")
            return raw
    except urllib.error.HTTPError as e:raise ValueError("HTTP_"+str(e.code)) from None
    except (OSError,TimeoutError):raise ValueError("NETWORK_UNAVAILABLE") from None
def rss(raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():raise ValueError("XML_ENTITY_DENIED")
    root=ET.fromstring(raw)
    def tag(x):return x.tag.rsplit("}",1)[-1]
    if tag(root) not in ("rss","feed","RDF"):raise ValueError("RSS_ROOT_INVALID")
    for i in root.iter():
        if tag(i) not in ("item","entry"):continue
        d={tag(c):c for c in i}
        def value(*names):
            return next(("".join(d[k].itertext()).strip() for k in names if k in d and "".join(d[k].itertext()).strip()),"")
        link=value("link")
        if not link and "link" in d:link=d["link"].get("href","")
        yield value("title"),link,value("pubDate","published","date"),"PUBLISHED",False,value("description","summary")[:500]
def decode(kind,raw):
    if kind=="rss":return list(rss(raw)),None
    d=json.loads(raw)
    if kind=="okx":
        if d.get("code")!="0":raise ValueError("API_REJECTED")
        return [(x.get("title"),x.get("url"),x.get("pTime"),"PUBLISHED") for page in d["data"] for x in page["details"]],None
    if kind=="coinbase":
        return [(x.get("name"),"https://status.coinbase.com/incidents/"+x["id"],x.get("created_at"),"INCIDENT_CREATED",x.get("status") in ("investigating","identified","monitoring")) for x in d["incidents"] if isinstance(x.get("id"),str) and re.fullmatch(r"[a-zA-Z0-9_-]{4,80}",x["id"])],None
    if kind=="gdelt":
        return [(x.get("title"),x.get("url"),x.get("seendate"),"INDEXED_NOT_PUBLISHED") for x in d["articles"]],None
    if kind=="binance_data":
        try:ok=d.get("symbol")=="BTCUSDT" and math.isfinite(float(d["lastPrice"])) and float(d["lastPrice"])>0 and int(d["closeTime"])>0
        except (TypeError,ValueError,KeyError):ok=False
        return [],int(ok)
    if kind=="bls_data":
        if d.get("status")!="REQUEST_SUCCEEDED":raise ValueError("BLS_REJECTED")
        rows=[x for series in d["Results"]["series"] if series.get("seriesID")=="CUUR0000SA0" for x in series["data"] if re.fullmatch(r"M(0[1-9]|1[0-2])",x.get("period","")) and re.fullmatch(r"\d{4}",x.get("year","")) and re.fullmatch(r"\d+(?:\.\d+)?",x.get("value",""))]
        return [],len(rows)
    if kind=="dex":
        rows=[x for x in d if isinstance(x,dict) and x.get("chainId") and x.get("tokenAddress") and clean_url(x.get("url"))] if isinstance(d,list) else []
        return [],len(rows)
    if kind=="gecko":
        rows=[x for x in d["data"] if isinstance(x,dict) and x.get("type")=="pool" and isinstance(x.get("attributes"),dict) and x["attributes"].get("address")]
        return [],len(rows)
    if kind=="tsetmc":
        rows=[x for x in d["marketwatch"] if isinstance(x,dict) and x.get("insCode") and isinstance(x.get("pClosing"),(int,float)) and x["pClosing"]>0]
        return [],len(rows)
    raise ValueError("UNKNOWN_ADAPTER")
def source_agent(name,now,fetch=read):
    category,kind,url,age_limit,origin=SOURCES[name]
    h={"category":category,"adapter":kind,"status":"BLOCKED","last_success":None,"items":0,"fresh_items":0}
    if kind=="blocked":return name,{**h,"reason":url},[]
    try:
        raw=fetch(url);rows,count=decode(kind,raw)
        h["raw_sha256"]=hashlib.sha256(raw).hexdigest()
        if count is not None:
            if not count:raise ValueError("NO_VALID_DATA")
            return name,{**h,"status":"DATA_ONLY","last_success":now.isoformat(),"items":count,"reason":"NO_VERIFIED_NEWS_PUBLICATION_TIME"},[]
        valid=[];seen=set()
        for row in rows[:150]:
            title,link,t,clock=row[:4];active_incident=bool(len(row)>4 and row[4] is True)
            p=stamp(t)
            # Coinbase shortlink redirect is not trusted; allow its official Statuspage host only.
            safe=clean_url(link) if kind=="gdelt" else official_link(link,origin,url)
            if not safe or not p or not isinstance(title,str) or not title.strip() or p>now+dt.timedelta(seconds=120) or safe in seen:continue
            seen.add(safe)
            valid.append({"source":name,"origin_group":origin,"category":category,"url":safe,"published_at":p.isoformat(),"clock":clock,"_title":title[:500],"title_original":title[:500],"summary_original":re.sub(r"<[^>]+>"," ",str(row[5] if len(row)>5 else ""))[:450],"verified":clock=="PUBLISHED","active_incident":active_incident,"direction":"NEUTRAL","symbols":[]})
        if not valid:
            h["format_diagnostic"]={"parsed":len(rows),"valid_timestamp":sum(stamp(x[2]) is not None for x in rows),"official_link":sum(bool(clean_url(x[1]) if kind=="gdelt" else official_link(x[1],origin,url)) for x in rows)}
            raise ValueError("NO_VALID_DATED_RECORD")
        fresh=[x for x in valid if 0<=(now-stamp(x["published_at"])).total_seconds()<=age_limit*3600]
        h.update(status=("INDEX_ONLY" if kind=="gdelt" else "NEWS_OK") if fresh else "STALE",last_success=now.isoformat(),items=len(valid),fresh_items=len(fresh),latest=max(x["published_at"] for x in valid))
        return name,h,fresh[:30]
    except Exception as e:
        reason=str(e)
        return name,{**h,"status":"UNAVAILABLE","reason":reason if re.fullmatch(r"[A-Z0-9_]{1,70}",reason) else type(e).__name__},[]
def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
def sha(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def envelope(p):
    text=canonical(p);return {"schema":SCHEMA,"payload":text,"sha256":hashlib.sha256(text.encode()).hexdigest()}
def unpack(raw,schema):
    e=json.loads(raw);p=e.get("payload")
    if e.get("schema")!=schema or not isinstance(p,str) or hashlib.sha256(p.encode()).hexdigest()!=e.get("sha256"):raise ValueError("ENVELOPE_INVALID")
    data=json.loads(p)
    if data.get("schema")!=schema:raise ValueError("PAYLOAD_INVALID")
    return data
def market(now,fetch=read):
    try:
        p=unpack(fetch("https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-jev-feed/atlas_state.jev.json"),"ATLAS_JEV_V3")
        t=stamp(p["ts_utc"])
        if not t or not 0<=(now-t).total_seconds()<=4500 or p["status"] not in ("OK","PARTIAL"):return {}
        return p
    except Exception:return {}
def classify(e,symbols):
    # Restrict to clear, single-asset listing/delisting announcements.
    title=e["_title"]
    # Neutral subject labels from primary publisher metadata are not directional votes.
    lower=title.lower()
    if e["source"]=="fed" and ("monetary" in e["url"] or re.search(r"\b(?:fomc|monetary policy|federal funds)\b",lower)):e["event"]="MONETARY_POLICY"
    elif e["source"]=="ecb" and re.search(r"\b(?:monetary|interest rate|policy decision)\b",lower):e["event"]="MONETARY_POLICY"
    elif e["source"]=="bea" and re.search(r"\b(?:gross domestic product|gdp|personal income|outlays|international trade)\b",lower):e["event"]="ECONOMIC_RELEASE"
    elif e["source"]=="sec":e["event"]="REGULATORY_NOTICE"
    elif e["source"]=="coinbase":e["event"]="EXCHANGE_INCIDENT"
    elif e["source"]=="usgs":e["event"]="MINERALS_UPDATE"
    elif e["source"]=="cbi":e["event"]="IRAN_CENTRAL_BANK_RELEASE"
    elif e["source"]=="cme":e["event"]="EXCHANGE_NOTICE"
    elif e["source"]=="nasdaq":e["event"]="EXCHANGE_NOTICE"
    if re.search(r"\b(?:not|rumou?r|may|might|potential|consider|if|reopen|resum(?:e|ed|ing)|resolved)\b",title,re.I):return
    syms={s for s in re.findall(r"\(([A-Z0-9]{2,15})\)",title) if s in symbols}
    if len(syms)!=1:return
    source=e["source"]
    if source=="okx" and e["verified"]:
        if re.search(r"\b(?:delist|delisting)\b",title,re.I):kind,side="DELISTING","BEARISH"
        elif re.search(r"\b(?:to list|new listing)\b",title,re.I):kind,side="LISTING","BULLISH"
        elif re.search(r"\b(?:suspend(?:s|ed|ing)? trading|trading suspension)\b",title,re.I):kind,side="TRADING_SUSPENSION","BEARISH"
        else:return
    elif source=="coinbase" and e.get("active_incident") is True and re.search(r"\b(?:suspend(?:s|ed|ing)? trading|trading suspension|trading halt)\b",title,re.I):
        kind,side="TRADING_SUSPENSION","BEARISH";e["verified"]=True
    elif source=="sec" and e["verified"] and re.search(r"\b(?:crypto|digital asset|token)\b",title,re.I) and re.search(r"\b(?:suspend(?:s|ed|ing)? trading|trading suspension)\b",title,re.I):
        kind,side="TRADING_SUSPENSION","BEARISH"
    else:return
    e.update(symbols=sorted(syms),direction=side,event=kind)
def ranked_symbols(p,now,fetch):
    rows=[{"symbol":a.get("symbol"),"id":a.get("id"),"rank":a.get("rank")} for a in (p.get("top50") or {}).get("items",[])]
    coverage="JEV_TOP50_ONLY"
    try:
        q=unpack(fetch("https://raw.githubusercontent.com/farham2021/atlas-terminal/atlas-market-shadow/latest.json"),"ATLAS_SHADOW_V2")
        t=stamp(q.get("generated_at"))
        if t and 0<=(now-t).total_seconds()<=1800 and q.get("mode")=="SHADOW" and q.get("status") in ("OK","PARTIAL"):
            rows=[{"symbol":a.get("symbol"),"id":a.get("id"),"rank":a.get("rank")} for a in q.get("rows",[]) if type(a.get("rank")) is int and 1<=a["rank"]<=100]
            coverage="VERIFIED_TOP100_SNAPSHOT"
    except Exception:pass
    ranked=[a for a in rows if isinstance(a["symbol"],str) and re.fullmatch(r"[A-Z0-9]{2,15}",a["symbol"]) and type(a["rank"]) is int and 1<=a["rank"]<=100]
    by={}
    for x in ranked:by.setdefault(x["symbol"],set()).add(x["id"] or x["rank"])
    symbols={s for s,ids in by.items() if len(ids)==1}
    return symbols,{"status":coverage,"ranked":len({a["rank"] for a in ranked}),"unique_symbols":len(symbols)}
def market_evidence(p,s,now):
    # Existing research warning must be independently fresh, same instrument; no WAIT promotion.
    match=[]
    for x in (p.get("liquidity") or {}).get("items",[]):
        t=stamp(x.get("candle_close"))
        if x.get("symbol")!=s+"USDT" or x.get("alert") is not True or x.get("direction") not in ("LONG","SHORT") or not t:continue
        if not 0<=(now-t).total_seconds()<=3300:continue
        match.append(x)
    directions={x["direction"] for x in match}
    if len(directions)!=1:return {"verified":False,"fresh":False,"direction":"NEUTRAL"}
    return {"verified":True,"fresh":True,"direction":"BULLISH" if directions=={"LONG"} else "BEARISH","observed_at":max(x["candle_close"] for x in match)}
def quote(p,s,now):
    for a in p.get("assets",[]):
        if a.get("symbol")!=s:continue
        x=(a.get("timeframes") or {}).get("1h") or {}
        t=stamp(x.get("closed_at"));v=x.get("price")
        if t and 0<=(now-t).total_seconds()<=4500 and type(v) in (float,int) and math.isfinite(v) and v>0 and x.get("status")=="OK":
            return {"at":t.isoformat(),"price":v,"venue":x.get("source")}
    return None
def learning(prior,events,warnings,p,now):
    """Prospective samples. First quote at/after observation; 24h outcome, never backfill."""
    old={x["id"]:dict(x) for x in prior.get("learning",{}).get("records",[]) if isinstance(x,dict) and isinstance(x.get("id"),str)}
    for x in old.values():
        t=stamp(x.get("created_at"));state=x.get("outcome")
        if not t or state not in ("AWAITING_ENTRY","PENDING"):continue
        q=quote(p,x["symbol"],now);qt=stamp(q["at"]) if q else None
        if state=="AWAITING_ENTRY":
            if qt and t<=qt<=t+dt.timedelta(hours=2):
                x.update(entry=q,outcome="PENDING")
            elif now>t+dt.timedelta(hours=3):x["outcome"]="MISSED_ENTRY_WINDOW"
            continue
        start=x.get("entry");entry=stamp(start.get("at")) if start else None
        if not entry or now<entry+dt.timedelta(hours=24):continue
        if qt and q["venue"]==start["venue"] and entry+dt.timedelta(hours=24)<=qt<=entry+dt.timedelta(hours=26):
            ret=q["price"]/start["price"]-1
            x.update(outcome="OBSERVED",exit=q,absolute_return=abs(ret),signed_return=ret*(1 if x["direction"]=="BULLISH" else -1) if x["direction"] in ("BULLISH","BEARISH") else None)
        elif now>entry+dt.timedelta(hours=27):x["outcome"]="MISSED_OUTCOME_WINDOW"
    # Classify only prospective direction hypotheses or neutral event study.
    samples=[]
    for w in warnings:
        if w["status"]=="RESEARCH_WARNING":samples.append((w["id"],w["symbol"],w["direction"],w["trigger"]))
    for e in events:
        if e.get("source") not in ("fed","ecb","bea","cbi") or e.get("event") not in ("MONETARY_POLICY","ECONOMIC_RELEASE","IRAN_CENTRAL_BANK_RELEASE") or e["clock"]!="PUBLISHED":continue
        if not 0<=(now-stamp(e["published_at"])).total_seconds()<=86400:continue
        # Neutral BTC/ETH context study only; not a claim that an Iranian or macro release moves crypto.
        for s in ("BTC","ETH"):
            if quote(p,s,now):samples.append((sha([e["source"],e["url"],s]),s,"NEUTRAL",e["event"]))
    for key,s,d,trigger in samples:
        if key not in old and quote(p,s,now):
            old[key]={"id":key,"created_at":now.isoformat(),"symbol":s,"direction":d,"trigger":trigger,"entry":None,"outcome":"AWAITING_ENTRY"}
    records=sorted(old.values(),key=lambda x:x["created_at"])[-500:]
    observed=[x for x in records if x.get("outcome")=="OBSERVED"]
    directional=[x for x in observed if type(x.get("signed_return")) in (int,float)]
    return {"mode":"OBSERVATION_ONLY","records":records,"evaluated":len(observed),"directional_evaluated":len(directional),"pending":sum(x.get("outcome") in ("AWAITING_ENTRY","PENDING") for x in records),"hit_rate":sum(x["signed_return"]>0 for x in directional)/len(directional) if directional else None,"weights_changed":False,"reason":"INDEPENDENT_OOS_NOT_ESTABLISHED"}
def run(now,prior=None,fetch=read):
    prior=prior or {};p=market(now,fetch)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(lambda n:source_agent(n,now,fetch),SOURCES))
    health={n:h for n,h,e in results}
    events=[x for n,h,e in results for x in e]
    symbols,universe=ranked_symbols(p,now,fetch)
    symbols.update(x.get("symbol") for x in p.get("assets",[]) if isinstance(x.get("symbol"),str))
    for e in events:
        classify(e,symbols)
        e["impact_score"]=60 if e.get("event") in ("MONETARY_POLICY","TRADING_SUSPENSION","DELISTING") else 40 if e.get("event") else 0
        e["score_type"]="UNVALIDATED_EVENT_PRIORITY"
    warnings=[]
    for s in sorted(symbols):
        es=[e for e in events if s in e["symbols"]]
        if not es:continue
        m=market_evidence(p,s,now)
        c=consensus(es,s,m,now=now)
        # The current conservative classifier supports only primary exchange events.
        # Two independent origins are not fabricated; status remains WATCH when one.
        if c["status"]=="WAIT":continue
        same=[e for e in es if 0<=(now-stamp(e["published_at"])).total_seconds()<=3600]
        if not same:continue
        trigger=same[0].get("event","UNCLASSIFIED")
        warnings.append({**c,"id":sha([s,trigger,sorted(e["url"] for e in same)]),"trigger":trigger,"impact_score":min(100,25*max(c["independent_bullish"],c["independent_bearish"])+25*int(m["verified"])),"score_type":"EVIDENCE_HEURISTIC","urgency":"watch","action":"REVIEW_ONLY","observed_at":now.isoformat(),"timeframe":"1h","sources":[e["url"] for e in same],"market_session":session_context(now)})
    # Public-source short headline/summary excerpts retain original links; translations are separately labeled.
    public=[{k:v for k,v in e.items() if k not in ("_title","verified","origin_group","active_incident")} for e in events]
    counts={s:sum(h["status"]==s for h in health.values()) for s in ("NEWS_OK","DATA_ONLY","INDEX_ONLY","STALE","BLOCKED","UNAVAILABLE")}
    agents={category:{"sources":len([h for h in health.values() if h["category"]==category]),"verified_news":sum(h["category"]==category and h["status"]=="NEWS_OK" for h in health.values()),"data_only":sum(h["category"]==category and h["status"]=="DATA_ONLY" for h in health.values())} for category in sorted({h["category"] for h in health.values()})}
    return {"agents":agents,"universe":universe,"schema":SCHEMA,"generated_at":now.isoformat(),"status":"PARTIAL" if counts["NEWS_OK"] else "UNAVAILABLE","mode":"RESEARCH_ONLY","x":"DEFERRED","source_count":len(health),"counts":counts,"health":health,"events":public[:400],"warnings":warnings,"market_verified":bool(p),"learning":learning(prior,events,warnings,p,now),"execution_authorized":False}
def main():
    a=argparse.ArgumentParser();a.add_argument("--previous");a.add_argument("--output",required=True);a=a.parse_args()
    prior={}
    if a.previous and pathlib.Path(a.previous).exists():prior=unpack(pathlib.Path(a.previous).read_bytes(),SCHEMA)
    now=utc();p=run(now,prior);pathlib.Path(a.output).write_text(canonical(envelope(p)),encoding="utf-8")
    print("NEWS_RECEIPT "+canonical({"counts":p["counts"],"health":p["health"],"events":len(p["events"]),"warnings":len(p["warnings"]),"market_verified":p["market_verified"],"learning":{k:v for k,v in p["learning"].items() if k!="records"}}))
    if not p["counts"]["NEWS_OK"]:raise SystemExit("NO_FRESH_NEWS")
if __name__=="__main__":main()
