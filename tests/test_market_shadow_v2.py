import datetime as dt
import pytest
from atlas.research.market_shadow_v2 import metrics, market_regime, observe, score, encode, deep_select
NOW=dt.datetime(2026,1,1,8,tzinfo=dt.timezone.utc)
def bars():
    end=int(NOW.timestamp()*1000)
    return [(end-(250-i)*3600000,100+i*.1,101+i*.1,99+i*.1,100+i*.1,1000+i) for i in range(250)]
def test_metrics_reject_stale_and_gapped():
    m=metrics(bars(),3600000,NOW)
    assert m["trend"]=="UP" and m["rsi14"]==100 and m["rvol_quote"]>0
    with pytest.raises(ValueError):metrics(bars()[:-1],3600000,NOW)
    with pytest.raises(ValueError):metrics(bars()[:20]+bars()[21:],3600000,NOW)
def test_missing_identity_fail_closed():
    r={"symbol":"BTC","id":"bitcoin","price_usd":100,"scope":"TOP100","rank":1}
    assert observe(r,NOW,"GATE_USDT",{},set())["status"]=="NO_EXACT_CONTRACT"
    assert observe(r,NOW,"GATE_USDT",{"BTCUSDT":{}},{"BTC"})["status"]=="AMBIGUOUS_SYMBOL"
    assert observe(r,NOW,"GATE_USDT",{"BTCUSDT":{}},set(),lambda *a,**k:bars())["status"]=="IDENTITY_PRICE_MISMATCH"
def test_partial_breadth_and_missing_quant():
    row={"scope":"TOP100","status":"OBSERVED","technical":{"trend":"UP","change_pct":1}}
    reg=market_regime([row])
    assert reg["label"]=="INSUFFICIENT_COVERAGE" and reg["observed"]==1
    assert score(row,[],reg)["status"]=="INSUFFICIENT_EVIDENCE"
    assert len(encode({"mode":"SHADOW"})["sha256"])==64
def test_shadow_warning_not_trade():
    row={"id":"bitcoin","technical":{"momentum_atr":2}}
    factors={k:1 for k in ("structure","vwap","momentum","taker_flow","open_interest","funding")}
    a={"timeframe":"1h","direction":"LONG","alert":True,"quant_score":90,"details":{"factors":factors}}
    b={"timeframe":"4h","quant_score":90}
    reg={"label":"BULLISH","observed":60,"above_ema50":60}
    s=score(row,[a,b],reg)
    assert s["status"]=="SHADOW_EARLY_WARNING" and s["probability"] is None and "entry" not in s

def test_venue_fallback_and_microstructure():
    from atlas.research.market_shadow_v2 import observe_multi
    from atlas.research.market_shadow_ext import checked_trades, book_metrics
    r={"symbol":"BTC","id":"bitcoin","price_usd":125,"scope":"TOP100","rank":1}
    out=observe_multi(r,NOW,{"GATE_USDT":{},"OKX_SWAP":{"BTCUSDT":{}}},set(),lambda *a,**k:bars())
    assert out["venue"]=="OKX_SWAP" and out["venue_attempts"]["GATE_USDT"]=="NO_EXACT_CONTRACT"
    trades=[(str(i),100000+i,100,2 if i<8 else -1) for i in range(10)]
    assert checked_trades(trades,100020)["signed_volume_base"]==14
    with pytest.raises(ValueError):checked_trades(trades+[(str(0),100000,100,9)],100020)
    with pytest.raises(ValueError):checked_trades(trades,500000)
    b=[(100-i,2) for i in range(10)];a=[(101+i,1) for i in range(10)]
    assert book_metrics(b,a,100000,100020)["imbalance"]>0
    with pytest.raises(ValueError):book_metrics(a,b,100000,100020)
