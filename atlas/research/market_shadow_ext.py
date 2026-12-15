"""Same-instrument public microstructure and alternate venue adapters; shadow only."""
import datetime as dt
import math
import time
from atlas_core import get, perp_bars, iso, utc_now
from atlas.research.liquidity_feed import num

G="https://api.gateio.ws/api/v4/futures/usdt/"
O="https://www.okx.com/api/v5/"
B="https://api.bybit.com/v5/market/"
F="https://fapi.binance.com/fapi/v1/"
VENUES=("GATE_USDT","OKX_SWAP","BYBIT_LINEAR","BINANCE_FAPI")
def catalog_all(read=get):
    result={};errors={}
    for v in VENUES:
        try:
            if v=="GATE_USDT":
                rows=read(G+"contracts",{})
                items={r["name"].replace("_",""):r for r in rows if r.get("name","").endswith("_USDT") and r.get("type")=="direct" and r.get("in_delisting") is False}
            elif v=="OKX_SWAP":
                d=read(O+"public/instruments",{"instType":"SWAP"})
                if d.get("code")!="0":raise ValueError("OKX catalog")
                items={r["instId"].replace("-USDT-SWAP","USDT"):r for r in d["data"] if r.get("instId","").endswith("-USDT-SWAP") and r.get("state")=="live" and r.get("settleCcy")=="USDT" and r.get("ctType")=="linear"}
            elif v=="BYBIT_LINEAR":
                items={};cursor="";seen=set()
                for _ in range(5):
                    params={"category":"linear","limit":1000}
                    if cursor:params["cursor"]=cursor
                    d=read(B+"instruments-info",params)
                    if d.get("retCode")!=0:raise ValueError("Bybit catalog")
                    res=d["result"]
                    items.update({r["symbol"]:r for r in res["list"] if r.get("status")=="Trading" and r.get("contractType")=="LinearPerpetual" and r.get("settleCoin")=="USDT" and r.get("quoteCoin")=="USDT"})
                    cursor=res.get("nextPageCursor")
                    if not cursor:break
                    if cursor in seen:raise ValueError("catalog cursor loop")
                    seen.add(cursor)
            else:
                d=read(F+"exchangeInfo",{})
                items={r["symbol"]:r for r in d["symbols"] if r.get("status")=="TRADING" and r.get("contractType")=="PERPETUAL" and r.get("quoteAsset")=="USDT"}
            if not items:raise ValueError("empty catalog")
            result[v]=items
        except Exception as e:errors[v]="HTTP_"+str(e.code) if hasattr(e,"code") else type(e).__name__
    return result,errors
def checked_trades(rows,now_ms):
    """Deduplicate exact trade IDs, reject conflicts and old/future observations."""
    unique={}
    for ident,t,p,s in rows:
        t,p,s=num(t),num(p),num(s)
        if not ident or p<=0 or s==0 or t>now_ms+2000:raise ValueError("trade geometry")
        v=(t,p,s)
        if ident in unique and unique[ident]!=v:raise ValueError("conflicting trade")
        unique[ident]=v
    sample=sorted(unique.values())
    if len(sample)<10 or now_ms-sample[-1][0]>120000:raise ValueError("stale or insufficient trades")
    delta=sum(s for _,_,s in sample);gross=sum(abs(s) for _,_,s in sample)
    if not math.isfinite(delta) or not math.isfinite(gross) or gross<=0:raise ValueError("trade quantity")
    return {"status":"OK","sample_trades":len(sample),"from_ms":int(sample[0][0]),"to_ms":int(sample[-1][0]),"signed_volume_base":delta,"gross_volume_base":gross,"delta_fraction":delta/gross,"method":"actual public taker-signed trade sample; not continuous session CVD"}
def book_metrics(bids,asks,t,now_ms):
    if not 0<=now_ms-t<=120000:raise ValueError("stale book")
    def levels(rows):
        if len(rows)<5:raise ValueError("thin book")
        values=[(num(p),abs(num(s))) for p,s in rows[:10]]
        if any(p<=0 or s<=0 for p,s in values) or len({p for p,s in values})!=len(values):raise ValueError("invalid level")
        return values
    b,a=levels(bids),levels(asks)
    if b[0][0]>=a[0][0] or any(y[0]>=x[0] for x,y in zip(b,b[1:])) or any(y[0]<=x[0] for x,y in zip(a,a[1:])):raise ValueError("crossed/unsorted book")
    bv=sum(p*s for p,s in b);av=sum(p*s for p,s in a);mid=(a[0][0]+b[0][0])/2
    return {"status":"OK","observed_ms":int(t),"bid_levels":len(b),"ask_levels":len(a),"imbalance":(bv-av)/(bv+av),"spread_bps":10000*(a[0][0]-b[0][0])/mid,"method":"top 10 visible notional depth snapshot; not order-flow event imbalance"}
def gate_trade_rows(raw,inst,m):
    if not isinstance(raw,list) or m<=0:raise ValueError("invalid trade response")
    out=[]
    for x in raw:
        # Gate documents contract as optional; the requested URL is contract-scoped.
        # An explicit mismatched contract is never accepted.
        if x.get("contract") not in (None,inst):raise ValueError("contract mismatch")
        if x.get("id") is None:raise ValueError("missing trade id")
        seconds=num(x["create_time"]) if x.get("create_time") is not None else None
        ts=num(x["create_time_ms"]) if x.get("create_time_ms") is not None else seconds*1000 if seconds is not None else None
        # Some public responses repeat epoch seconds in the *_ms field.
        # Accept only agreeing dual fields in the seconds epoch range; never guess a lone unit.
        if seconds is not None and ts is not None and 1e9<=seconds<1e11 and ts==seconds:
            ts=seconds*1000
        if ts is None or seconds is not None and abs(ts-seconds*1000)>1000:raise ValueError("trade timestamp disagreement")
        out.append((str(x["id"]),ts,x["price"],num(x["size"])*m))
    return out
def safe_reason(e):
    allowed={"trade geometry","conflicting trade","stale or insufficient trades","trade quantity","invalid trade response","contract mismatch","missing trade id","trade timestamp disagreement","Missing numeric observation","Non-finite observation","stale book","thin book","invalid level","crossed/unsorted book"}
    return str(e) if str(e) in allowed else ("HTTP_"+str(e.code) if hasattr(e,"code") else type(e).__name__)
def gate_aggregate_cvd(contract,meta,tf,now_ms,read=get):
    """Actual reported signed taker quantities, conservative timestamp+interval convention."""
    step={"1h":3600000,"4h":14400000}[tf];end=now_ms//step*step
    mult=num(meta["quanto_multiplier"])
    if mult<=0:raise ValueError("contract multiplier")
    raw=read(G+"contract_stats",{"contract":meta["name"],"interval":tf,"limit":30})
    values={}
    for r in raw:
        if r.get("contract") not in (None,meta["name"]):raise ValueError("contract mismatch")
        t=int(num(r["time"])*1000)+step
        if t%step or t>end:continue
        buy,sell=num(r["long_taker_size"]),num(r["short_taker_size"])
        if buy<0 or sell<0:raise ValueError("invalid taker volume")
        v=(buy*mult,sell*mult)
        if t in values and values[t]!=v:raise ValueError("conflicting taker window")
        values[t]=v
    required=list(range(end-23*step,end+1,step))
    if not all(t in values for t in required):raise ValueError("incomplete aggregate taker windows")
    buy=sum(values[t][0] for t in required);sell=sum(values[t][1] for t in required)
    if not math.isfinite(buy+sell) or buy+sell<=0:raise ValueError("invalid aggregate volume")
    return {"status":"OK","window_bars":24,"signed_volume_base":buy-sell,"delta_fraction":(buy-sell)/(buy+sell),"from_ms":end-24*step,"to_ms":end,"method":"actual venue-reported taker buy minus sell per closed interval; conservative stats timestamp + interval; not continuous tick CVD"}
def spot_catalog(read=get):
    raw=read("https://api.gateio.ws/api/v4/spot/currency_pairs",{})
    return {r["base"]:r["id"] for r in raw if r.get("quote")=="USDT" and r.get("trade_status")=="tradable" and r.get("id")==r.get("base","")+"_USDT"}
def spot_bars(pair,now,read=get):
    step=3600000;end=int(now.timestamp()*1000)//step*step
    raw=read("https://api.gateio.ws/api/v4/spot/candlesticks",{"currency_pair":pair,"interval":"1h","limit":250})
    by={}
    for r in raw:
        if len(r)<6:raise ValueError("spot candle shape")
        t,v,c,h,l,o=map(num,r[:6]);t*=1000
        if t%step or t+step>end:continue
        # The REST window-closed field is optional. Time boundary is mandatory.
        if len(r)>=8 and str(r[7]).lower()!="true":continue
        if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:raise ValueError("spot candle")
        row=(int(t),o,h,l,c,v)
        if t in by and by[t]!=row:raise ValueError("spot duplicate")
        by[t]=row
    out=sorted(by.values())
    if len(out)<72 or out[-1][0]+step!=end or any(y[0]-x[0]!=step for x,y in zip(out,out[1:])):raise ValueError("spot closed coverage")
    return out
def micro(row,contracts,read=get,clock=lambda:int(time.time()*1000)):
    venue=row["venue"];sym=row["contract"];meta=contracts[sym];out={"venue":venue,"contract":sym}
    def fetch_trades():
        if venue=="GATE_USDT":
            m=num(meta["quanto_multiplier"]);inst=meta["name"]
            raw=read(G+"trades",{"contract":inst,"limit":100})
            return gate_trade_rows(raw,inst,m)
        if venue=="OKX_SWAP":
            inst=meta["instId"];m=num(meta["ctVal"])
            if meta.get("ctValCcy")!=inst.split("-")[0] or m<=0:raise ValueError("contract units")
            raw=read(O+"market/trades",{"instId":inst,"limit":100})
            if raw.get("code")!="0" or any(x.get("instId")!=inst or x.get("side") not in ("buy","sell") for x in raw["data"]):raise ValueError("contract")
            return [(str(x["tradeId"]),x["ts"],x["px"],num(x["sz"])*m*(1 if x["side"]=="buy" else -1)) for x in raw["data"]]
        if venue=="BYBIT_LINEAR":
            raw=read(B+"recent-trade",{"category":"linear","symbol":sym,"limit":100})
            if raw.get("retCode")!=0 or any(x.get("symbol")!=sym or x.get("side") not in ("Buy","Sell") for x in raw["result"]["list"]):raise ValueError("contract")
            return [(str(x["execId"]),x["time"],x["price"],num(x["size"])*(1 if x["side"]=="Buy" else -1)) for x in raw["result"]["list"]]
        raw=read(F+"trades",{"symbol":sym,"limit":100})
        if any(type(x.get("isBuyerMaker")) is not bool for x in raw):raise ValueError("side")
        return [(str(x["id"]),x["time"],x["price"],num(x["qty"])*(-1 if x["isBuyerMaker"] else 1)) for x in raw]
    def fetch_book():
        if venue=="GATE_USDT":
            raw=read(G+"order_book",{"contract":meta["name"],"limit":10})
            return [(x["p"],x["s"]) for x in raw["bids"]],[(x["p"],x["s"]) for x in raw["asks"]],num(raw["update"])*1000
        if venue=="OKX_SWAP":
            r=read(O+"market/books",{"instId":meta["instId"],"sz":10})
            if r.get("code")!="0":raise ValueError("book")
            raw=r["data"][0];return [x[:2] for x in raw["bids"]],[x[:2] for x in raw["asks"]],num(raw["ts"])
        if venue=="BYBIT_LINEAR":
            r=read(B+"orderbook",{"category":"linear","symbol":sym,"limit":10})
            if r.get("retCode")!=0 or r["result"].get("s")!=sym:raise ValueError("book")
            raw=r["result"];return raw["b"],raw["a"],num(raw["ts"])
        raw=read(F+"depth",{"symbol":sym,"limit":10})
        return raw["bids"],raw["asks"],num(raw["T"])
    try:out["trade_flow"]=checked_trades(fetch_trades(),clock())
    except Exception as e:out["trade_flow"]={"status":"UNAVAILABLE","reason":safe_reason(e)}
    try:
        b,a,t=fetch_book();out["book"]=book_metrics(b,a,t,clock())
    except Exception as e:out["book"]={"status":"UNAVAILABLE","reason":safe_reason(e)}
    return out
def bars15(base,venue,now,read=get):
    step=900000;end=int(now.timestamp()*1000)//step*step
    if venue=="GATE_USDT":
        raw=read(G+"candlesticks",{"contract":base+"_USDT","interval":"15m","limit":100})
        data=[[num(r["t"])*1000,r["o"],r["h"],r["l"],r["c"],r["sum"]] for r in raw]
    elif venue=="OKX_SWAP":
        raw=read(O+"market/candles",{"instId":base+"-USDT-SWAP","bar":"15m","limit":100})
        if raw.get("code")!="0":raise ValueError("bars")
        data=[[*r[:5],r[7]] for r in raw["data"] if str(r[8])=="1"]
    elif venue=="BYBIT_LINEAR":
        raw=read(B+"kline",{"category":"linear","symbol":base+"USDT","interval":"15","limit":100})
        if raw.get("retCode")!=0 or raw["result"].get("symbol")!=base+"USDT":raise ValueError("bars")
        data=[[*r[:5],r[6]] for r in raw["result"]["list"]]
    else:
        raw=read(F+"klines",{"symbol":base+"USDT","interval":"15m","limit":100})
        data=[[*r[:5],r[7]] for r in raw if int(r[6])==int(r[0])+step-1]
    result={}
    for r in data:
        t,o,h,l,c,v=map(num,r)
        if t!=int(t) or t%step or t+step>end:continue
        if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:raise ValueError("bar")
        value=(int(t),o,h,l,c,v)
        if t in result and result[t]!=value:raise ValueError("duplicate")
        result[t]=value
    bars=sorted(result.values())
    if len(bars)<72 or bars[-1][0]+step!=end or any(y[0]-x[0]!=step for x,y in zip(bars,bars[1:])):raise ValueError("closed 15m coverage")
    return bars
