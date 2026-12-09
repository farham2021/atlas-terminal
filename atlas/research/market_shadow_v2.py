"""ATLAS V4 phase 2 research only. No orders, Telegram, Push or Supabase writes."""
import argparse
import collections
import concurrent.futures
import datetime as dt
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
from pathlib import Path
from atlas_core import cg_market_rows, CG_WATCH_IDS, WATCHLIST, get, perp_bars, iso, utc_now
from atlas.research.liquidity_feed import gate_packet, live_packet, gate, api, funding, num

from atlas.research.market_shadow_ext import catalog_all, micro, bars15, gate_aggregate_cvd, spot_catalog, spot_bars
VERSION="ATLAS_SHADOW_V2"
ROOT=Path(__file__).resolve().parents[2]
PERSONAL=set(WATCHLIST)|set("BTC ETH BNB XRP SOL TRX DOGE ADA LINK XLM SUI AVAX LTC SHIB HBAR DOT BCH XMR NEAR ONDO TAO ZEC".split())
EXTRA_IDS={**CG_WATCH_IDS,"XLM":"stellar","AVAX":"avalanche-2","LTC":"litecoin","SHIB":"shiba-inu","BCH":"bitcoin-cash","XMR":"monero","NEAR":"near","ONDO":"ondo-finance","TAO":"bittensor"}
STABLE_IDS={"tether","usd-coin","dai","ethena-usde","paypal-usd","first-digital-usd","true-usd","usds","usdd","frax","global-dollar","world-liberty-financial-usd","usd1-wlfi"}
def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def clamp(x):return max(-1,min(1,x))
def ema(values,n):
    if len(values)<n:raise ValueError("ema history")
    a=sum(values[:n])/n
    for v in values[n:]:a+=(v-a)*2/(n+1)
    return a
def series_ema(values,n):
    a=values[0];out=[a]
    for v in values[1:]:
        a+=(v-a)*2/(n+1);out.append(a)
    return out
def metrics(bars,step,now):
    if len(bars)<72 or bars[-1][0]+step!=int(now.timestamp()*1000)//step*step or any(b[0]-a[0]!=step for a,b in zip(bars,bars[1:])):raise ValueError("missing closed candle")
    close=[b[4] for b in bars]
    if not all(finite(v) and v>0 for v in close):raise ValueError("price")
    ranges=[max(b[2]-b[3],abs(b[2]-a[4]),abs(b[3]-a[4])) for a,b in zip(bars,bars[1:])]
    atr=statistics.mean(ranges[-14:])
    if atr<=0:raise ValueError("zero ATR")
    differences=[b-a for a,b in zip(close,close[1:])]
    g=statistics.mean(max(0,x) for x in differences[:14]);l=statistics.mean(max(0,-x) for x in differences[:14])
    for x in differences[14:]:g=(13*g+max(0,x))/14;l=(13*l+max(0,-x))/14
    rsi=50 if g==l==0 else 100 if l==0 else 100-100/(1+g/l)
    macd=[a-b for a,b in zip(series_ema(close,12),series_ema(close,26))]
    hist=macd[-1]-series_ema(macd,9)[-1]
    vol=statistics.mean(b[5] for b in bars[-21:-1])
    ma=ema(close,50)
    return {"closed_at":iso(dt.datetime.fromtimestamp((bars[-1][0]+step)/1000,dt.timezone.utc)),
      "price":close[-1],"change_pct":100*(close[-1]/close[-2]-1),"rsi14":rsi,"ema50":ma,
      "ema200":ema(close,200) if len(close)>=220 else None,"macd":macd[-1],"macd_hist":hist,
      "atr14_sma":atr,"rvol_quote":bars[-1][5]/vol if vol>0 else None,"trend":"UP" if close[-1]>ma else "DOWN" if close[-1]<ma else "FLAT",
      "momentum_atr":(close[-1]-close[-4])/atr,"compression":atr/statistics.mean(ranges[-50:]) if statistics.mean(ranges[-50:])>0 else None,
      "bars":len(bars),"volume_basis":"same venue quote turnover","method":"EMA50, RSI Wilder14, MACD 12/26/9, SMA true range14"}
def ranking(now,reader=cg_market_rows):
    params={"vs_currency":"usd","order":"market_cap_desc","per_page":100,"page":1,"sparkline":"false"}
    raw=reader(params);rows=[];ids=set();ranks=set()
    def add(x,personal=False):
        try:
            cid=x["id"];sym=str(x["symbol"]).upper();rank=x.get("market_cap_rank");p=x["current_price"];updated=dt.datetime.fromisoformat(x["last_updated"].replace("Z","+00:00"))
            if not isinstance(cid,str) or not re.fullmatch(r"[a-z0-9._-]{1,100}",cid) or cid in ids or not re.fullmatch(r"[A-Z0-9._-]{1,24}",sym) or not finite(p) or p<=0 or not -300<=(now-updated).total_seconds()<=3600:return
            if not personal and (type(rank)!=int or not 1<=rank<=100 or rank in ranks):return
            ids.add(cid)
            if not personal:ranks.add(rank)
            rows.append({"id":cid,"symbol":sym,"rank":rank if not personal else None,"price_usd":p,"price_at":iso(updated),"spot_change_24h":x.get("price_change_percentage_24h") if finite(x.get("price_change_percentage_24h")) else None,"scope":"PERSONAL" if personal else "TOP100","personal":sym in PERSONAL or cid in EXTRA_IDS.values()})
        except (KeyError,ValueError,TypeError,AttributeError):return
    for x in raw:add(x)
    extra={v for k,v in EXTRA_IDS.items() if k in PERSONAL}-ids
    if extra:
        try:
            for x in reader({"vs_currency":"usd","ids":",".join(sorted(extra)),"per_page":len(extra),"page":1,"sparkline":"false"}):
                if x.get("id") in extra:add(x,True)
        except Exception:pass
    return sorted(rows,key=lambda x:(x["rank"] is None,x["rank"] or 10000,x["id"]))
def catalog():
    # One exchange for every observation within a cycle; do not merge venues or scaled contracts.
    try:
        g=gate("contracts")
        out={x["name"].replace("_",""):x for x in g if x.get("name","").endswith("_USDT") and x.get("type")=="direct" and not x.get("in_delisting")}
        if out:return "GATE_USDT",out
    except Exception:pass
    try:
        data=api("/fapi/v1/exchangeInfo")["symbols"]
        out={x["symbol"]:x for x in data if x.get("status")=="TRADING" and x.get("contractType")=="PERPETUAL" and x.get("quoteAsset")=="USDT"}
        if out:return "BINANCE_FAPI",out
    except Exception:pass
    return None,{}
def observe(row,now,venue,contracts,collisions,bars_fn=perp_bars):
    r=dict(row,venue=venue,market="PERPETUAL_RESEARCH",status="UNAVAILABLE",identity="UNVERIFIED")
    sym=row["symbol"]
    if row["id"] in STABLE_IDS:return dict(r,status="STABLECOIN_EXCLUDED")
    if sym in collisions:return dict(r,status="AMBIGUOUS_SYMBOL")
    # Known selected aliases only; no multiplier guesses or fuzzy ticker matching.
    base="GRAM" if row["id"]=="the-open-network" and "GRAMUSDT" in contracts else sym
    if not venue or base+"USDT" not in contracts:return dict(r,status="NO_EXACT_CONTRACT")
    try:
        bars=bars_fn(base,"1H",now,get,venue,min_bars=72)
        m=metrics(bars,3600000,now)
        # Exact ticker and contemporaneous price sanity check is a heuristic, not authoritative token identity.
        if abs(m["price"]/row["price_usd"]-1)>.15:return dict(r,status="IDENTITY_PRICE_MISMATCH")
        return dict(r,status="OBSERVED",identity="TICKER_PRICE_CHECK_ONLY",contract=base+"USDT",technical=m)
    except Exception as e:return dict(r,status="CANDLE_UNAVAILABLE",reason=type(e).__name__)
def observe_multi(row,now,catalogs,collisions,bars_fn=perp_bars):
    attempts={}
    for venue,contracts in catalogs.items():
        r=observe(row,now,venue,contracts,collisions,bars_fn)
        attempts[venue]=r["status"]
        if r["status"] in ("OBSERVED","STABLECOIN_EXCLUDED","AMBIGUOUS_SYMBOL"):
            return dict(r,venue_attempts=attempts)
    if not attempts:return dict(row,status="CATALOG_UNAVAILABLE",venue=None,market="PERPETUAL_RESEARCH",venue_attempts=attempts)
    # Keep unsuccessful matching explicit, not disguised as a price observation.
    priority=("IDENTITY_PRICE_MISMATCH","CANDLE_UNAVAILABLE","NO_EXACT_CONTRACT")
    return dict(row,status=next((x for x in priority if x in attempts.values()),"UNAVAILABLE"),venue=None,market="PERPETUAL_RESEARCH",venue_attempts=attempts)
def market_regime(rows):
    usable=[r for r in rows if r["scope"]=="TOP100" and r["status"]=="OBSERVED"]
    n=len(usable);up=sum(r["technical"]["trend"]=="UP" for r in usable)
    positive=sum(r["technical"]["change_pct"]>0 for r in usable)
    coverage=n/100
    med=statistics.median(r["technical"]["change_pct"] for r in usable) if n else None
    if n<40:label="INSUFFICIENT_COVERAGE"
    elif up/n>=.65 and positive/n>=.55:label="BULLISH"
    elif up/n<=.35 and positive/n<=.45:label="BEARISH"
    elif up/n<=.35 and positive/n>=.6:label="RELIEF_RALLY"
    elif up/n>=.65 and positive/n<=.4:label="PULLBACK"
    else:label="MIXED"
    return {"label":label,"observed":n,"coverage_of_top100":coverage,"above_ema50":up,"positive_last_hour":positive,"median_1h_pct":med,"method":"unweighted observed perpetual subset; not full-market estimate"}
def deep_select(rows):
    # Rank by absolute ATR-normalized momentum and observed turnover; no hindsight.
    good=[r for r in rows if r["status"]=="OBSERVED"]
    return sorted(good,key=lambda r:(-abs(r["technical"]["momentum_atr"])*min(3,r["technical"]["rvol_quote"] or 0),r["rank"] or 10000,r["id"]))[:30]
def deep_one(row,now,venue,contracts):
    sym=row["contract"];ms=int(now.timestamp()*1000);out=[]
    if venue not in ("GATE_USDT","BINANCE_FAPI"):
        for tf,bar,step in (("1h","1H",3600000),("4h","4H",14400000)):
            try:out.append({"timeframe":tf,"status":"OBSERVATION_ONLY","technical":metrics(perp_bars(sym.removesuffix("USDT"),bar,now,get,venue,min_bars=72),step,now),"reason":"full same-venue historical derivatives not integrated"})
            except Exception as e:out.append({"timeframe":tf,"status":"UNAVAILABLE","reason":type(e).__name__})
        return out
    try:
        if venue=="GATE_USDT":
            rates=[{"t":int(v["t"])*1000,"rate":num(v["r"]),"mark":None} for v in gate("funding_rate",contract=contracts[sym]["name"],limit=12)]
        else:rates=funding(sym,ms-86400000,ms)
    except Exception:rates=[]
    for tf in ("1h","4h"):
        try:
            p=gate_packet(sym,tf,ms,contracts,rates) if venue=="GATE_USDT" else live_packet(sym,tf,ms,rates)
            proc=subprocess.run(["node",str(ROOT/"research/atlas-liquidity.cjs")],input=json.dumps([p],allow_nan=False),text=True,capture_output=True,timeout=10,check=True)
            result=json.loads(proc.stdout)[0]
            # Binance taker buy base volume yields a candle-based signed-volume proxy, not tick CVD.
            closed=[b for b in p["candles"] if dt.datetime.fromisoformat(b["time"].replace("Z","+00:00")).timestamp()*1000<=ms]
            tail=closed[-24:]
            valid=len(tail)==24 and all(finite(b.get("takerBuyVolume")) and finite(b.get("volume")) and 0<=b["takerBuyVolume"]<=b["volume"] for b in tail)
            result["cvd_proxy_24bar_base"]=sum(2*b["takerBuyVolume"]-b["volume"] for b in tail) if valid else None
            result["cvd_basis"]="signed taker base volume, 24 closed bars" if valid else "UNAVAILABLE"
            if venue=="GATE_USDT":
                try:
                    c=gate_aggregate_cvd(sym,contracts[sym],tf,ms)
                    result["cvd_aggregate"]=c
                    result["cvd_proxy_24bar_base"]=c["signed_volume_base"]
                    result["cvd_basis"]="venue-reported closed-window taker delta, 24 bars"
                except Exception as e:result["cvd_aggregate"]={"status":"UNAVAILABLE","reason":type(e).__name__}
            out.append(result)
        except Exception as e:out.append({"timeframe":tf,"status":"UNAVAILABLE","reason":type(e).__name__})
    return out
def score(row,deep,regime):
    a=next((x for x in deep if x["timeframe"]=="1h"),{})
    b=next((x for x in deep if x["timeframe"]=="4h"),{})
    d=a.get("details",{});f=d.get("factors",{})
    required=("structure","vwap","momentum","taker_flow","open_interest","funding")
    if not all(finite(f.get(k)) for k in required) or not finite(a.get("quant_score")) or not finite(b.get("quant_score")) or regime["label"]=="INSUFFICIENT_COVERAGE":return {"status":"INSUFFICIENT_EVIDENCE","score":None,"direction":None,"probability":None}
    m=row["technical"];side=a.get("direction")
    if side not in ("LONG","SHORT"):return {"status":"WATCH","score":None,"direction":None,"probability":None}
    sign=1 if side=="LONG" else -1
    align=clamp((b["quant_score"]-50)/25)
    breadth=2*regime["above_ema50"]/regime["observed"]-1
    # Fixed research hypothesis, not a calibrated probability. No renormalization on missing data.
    factors={"structure":f["structure"],"vwap":f["vwap"],"flow":f["taker_flow"],"oi":f["open_interest"],"funding":f["funding"],"momentum":clamp(m["momentum_atr"]/2),"mtf":align,"breadth":breadth}
    weights={"structure":20,"vwap":10,"flow":20,"oi":15,"funding":5,"momentum":10,"mtf":10,"breadth":10}
    direction_score=round(50+sum(weights[k]*clamp(v) for k,v in factors.items())/2,2)
    conviction=direction_score if sign==1 else 100-direction_score
    # Existing engine signal may become a research candidate only; never publish an executable setup.
    status="SHADOW_EARLY_WARNING" if a.get("alert") is True and conviction>=65 and sign*align>0 else "WATCH"
    return {"status":status,"score":round(conviction,2),"direction":side,"probability":None,"factors":factors,"weights":weights,"trigger":d.get("event"),"invalidation":d.get("invalidation"),"urgency":"research_high" if status=="SHADOW_EARLY_WARNING" and conviction>=75 else "routine","source_event_id":hashlib.sha256("|".join(map(str,[VERSION,row["id"],a.get("venue"),a.get("timeframe"),a.get("candle_close"),side])).encode()).hexdigest()[:32]}
def build(now=None):
    now=now or utc_now()
    try:ranked=ranking(now)
    except Exception as e:return {"schema":VERSION,"mode":"SHADOW","status":"UNAVAILABLE","generated_at":iso(now),"reason":type(e).__name__,"rows":[]}
    catalogs,catalog_errors=catalog_all()
    duplicates={k for k,v in collections.Counter(r["symbol"] for r in ranked).items() if v>1}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        rows=list(pool.map(lambda r:observe_multi(r,now,catalogs,duplicates),ranked))
    # Spot coverage is displayed separately and never used to fill derivative or regime gaps.
    try:spots=spot_catalog()
    except Exception:spots={}
    def add_spot(r):
        if r["status"] in ("OBSERVED","AMBIGUOUS_SYMBOL","STABLECOIN_EXCLUDED") or r["symbol"] not in spots:return r
        try:
            m=metrics(spot_bars(spots[r["symbol"]],now),3600000,now)
            if abs(m["price"]/r["price_usd"]-1)>.15:return dict(r,spot_status="IDENTITY_PRICE_MISMATCH")
            return dict(r,spot_status="OBSERVED",spot_venue="GATE_SPOT",spot_technical=m,spot_pair=spots[r["symbol"]])
        except Exception as e:return dict(r,spot_status="UNAVAILABLE",spot_reason=type(e).__name__)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(add_spot,rows))
    regime=market_regime(rows)
    selected=deep_select(rows)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        deep=list(pool.map(lambda r:deep_one(r,now,r["venue"],catalogs[r["venue"]]),selected))
    for r,obs in zip(selected,deep):
        r["deep"]=obs;r["quant_v2"]=score(r,obs,regime)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        flow=list(pool.map(lambda r:micro(r,catalogs[r["venue"]]),selected))
    for r,x in zip(selected,flow):r["microstructure"]=x
    rank_count=sum(r["scope"]=="TOP100" for r in rows)
    top_observed=sum(r["scope"]=="TOP100" and r["status"]=="OBSERVED" for r in rows)
    return {"schema":VERSION,"mode":"SHADOW","status":"PARTIAL" if rank_count and top_observed else "UNAVAILABLE",
      "generated_at":iso(now),"completed_at":iso(utc_now()),"venue":"MULTI_VENUE_PER_INSTRUMENT","catalog_errors":catalog_errors,"coverage":{"top100_ranked":rank_count,"top100_observed":top_observed,"personal_requested":len(PERSONAL),"personal_observed":len(PERSONAL & ({r["symbol"] for r in rows if r["status"]=="OBSERVED"}|({"GRAM"} if any(r["id"]=="the-open-network" and r["status"]=="OBSERVED" for r in rows) else set()))),"personal_unresolved":sorted(PERSONAL-{r["symbol"] for r in rows if r["status"]=="OBSERVED"}-({"GRAM"} if any(r["id"]=="the-open-network" and r["status"]=="OBSERVED" for r in rows) else set())),"deep_selected":len(selected),"deep_complete":sum(all(finite(x.get("quant_score")) for x in obs) and len(obs)==2 for obs in deep),"shadow_warnings":sum(r.get("quant_v2",{}).get("status")=="SHADOW_EARLY_WARNING" for r in rows),"trade_samples":sum(x["trade_flow"]["status"]=="OK" for x in flow),"cvd_intervals":sum(x.get("cvd_proxy_24bar_base") is not None for obs in deep for x in obs),"top100_spot_only_observed":sum(r["scope"]=="TOP100" and r.get("spot_status")=="OBSERVED" for r in rows),"book_snapshots":sum(x["book"]["status"]=="OK" for x in flow),"venue_counts":dict(collections.Counter(r["venue"] for r in rows if r["status"]=="OBSERVED"))},
      "regime":regime,"rows":rows,"limitations":["Ticker/price sanity only; not verified token mapping.","Actual signed recent-trade samples and top-depth imbalance are snapshot research, not continuous CVD or event-level OFI.","Alternate venues may lack complete historical derivatives; do not score them with another venue.","No calibrated probability or executable trade levels.","Shadow warnings not sent to production notification channels."]}
def encode(state):
    payload=json.dumps(state,sort_keys=True,separators=(",",":"),allow_nan=False)
    return {"schema":VERSION,"sha256":hashlib.sha256(payload.encode()).hexdigest(),"payload":payload}
if __name__=="__main__":
    from atlas.research.market_shadow_ledger import new_ledger,decode_ledger,encode_ledger,advance,add_events,summary
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True);p.add_argument("--previous-ledger",type=Path);p.add_argument("--ledger-output",type=Path);a=p.parse_args()
    state=build()
    if a.ledger_output:
        ledger=decode_ledger(a.previous_ledger.read_bytes()) if a.previous_ledger and a.previous_ledger.exists() else new_ledger()
        advance(ledger);add_events(ledger,state,iso(utc_now()));state["evaluation"]=summary(ledger)
        a.ledger_output.write_text(json.dumps(encode_ledger(ledger),separators=(",",":")))
    a.output.write_text(json.dumps(encode(state),separators=(",",":")))
    print("SHADOW_COVERAGE:",json.dumps(state.get("coverage",{})), "REGIME:",state.get("regime",{}).get("label"),"STATUS:",state["status"])
    if state["status"]=="UNAVAILABLE":raise SystemExit(2)
