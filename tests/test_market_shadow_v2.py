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

def test_prospective_ledger_never_reuses_preissuance_bar():
    import json
    from atlas.research.market_shadow_ledger import new_ledger, add_events, evaluate_event, encode_ledger, decode_ledger, stamp,HOUR
    d=new_ledger()
    r={"id":"bitcoin","symbol":"BTC","contract":"BTCUSDT","venue":"GATE_USDT","quant_v2":{"status":"SHADOW_EARLY_WARNING","direction":"LONG","score":75,"source_event_id":"fixture"},"deep":[{"timeframe":"1h","candle_close":"2026-01-01T08:00:00+00:00"}]}
    assert add_events(d,{"rows":[r]},"2026-01-01T08:12:00+00:00")==1
    assert add_events(d,{"rows":[r]},"2026-01-01T08:15:00+00:00")==0
    e=d["events"][0];o=stamp("2026-01-01T09:00:00+00:00")
    assert e["first_open_ms"]==o
    b=[(o-HOUR,80,100,79,100,1),(o,100,102,99,101,1)]
    evaluate_event(e,b,o+HOUR-1);assert not e["results"]
    evaluate_event(e,b,o+HOUR);assert e["results"]["1"]["reference_open"]==100
    assert e["results"]["1"]["direction_correct"]
    assert decode_ledger(json.dumps(encode_ledger(d)))==d
def test_fast_candidate_requires_flow_and_depth():
    from atlas.research.market_shadow_fast import candidate
    b=bars();b[-1]=(b[-1][0],124,132,123,131,3000)
    m={"rvol_quote":1.5}
    assert candidate(b,{},m)["status"]=="INSUFFICIENT_EVIDENCE"
    x={"book":{"status":"OK","imbalance":.3},"trade_flow":{"status":"OK","delta_fraction":.4}}
    assert candidate(b,x,m)["status"]=="SHADOW_FAST_CANDIDATE"

def test_gate_trade_optional_contract_and_aggregate_cvd():
    from atlas.research.market_shadow_ext import gate_trade_rows,gate_aggregate_cvd
    x={"id":1,"create_time":100,"create_time_ms":100100,"price":"100","size":"-3"}
    assert gate_trade_rows([x],"BTC_USDT",.1)[0][3]==pytest.approx(-.3)
    with pytest.raises(ValueError):gate_trade_rows([dict(x,contract="ETH_USDT")],"BTC_USDT",.1)
    with pytest.raises(ValueError):gate_trade_rows([dict(x,create_time_ms=1)],"BTC_USDT",.1)
    end=int(NOW.timestamp()*1000);step=3600000
    data=[{"time":(end-i*step)//1000,"long_taker_size":"5","short_taker_size":"2"} for i in range(1,25)]
    r=gate_aggregate_cvd("BTCUSDT",{"name":"BTC_USDT","quanto_multiplier":"0.1"},"1h",end,lambda *a,**k:data)
    assert r["signed_volume_base"]==pytest.approx(7.2)
    with pytest.raises(ValueError):gate_aggregate_cvd("BTCUSDT",{"name":"BTC_USDT","quanto_multiplier":"0.1"},"1h",end,lambda *a,**k:data[:-1])
