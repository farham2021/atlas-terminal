"""ATLAS research-only paper execution simulator. Never routes real orders."""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class PaperOrder:
    side: str
    entry: float
    stop: float
    target: float
    quantity: float
    leverage: float = 1
    equity: float = 10000
    risk_limit_pct: float = 1.5

    def validate(self):
        vals=(self.entry,self.stop,self.target,self.quantity,self.leverage,self.equity)
        if not all(isfinite(v) and v>0 for v in vals):
            raise ValueError("invalid positive finite inputs")
        if self.side not in ("LONG","SHORT") or not 1<=self.leverage<=3:
            raise ValueError("side/leverage out of bounds")
        if not (self.stop<self.entry<self.target if self.side=="LONG"
                else self.target<self.entry<self.stop):
            raise ValueError("invalid protective stop/target geometry")
        if self.quantity*abs(self.entry-self.stop)>self.equity*self.risk_limit_pct/100:
            raise ValueError("position exceeds 1.5% stop-risk cap")
        if self.quantity*self.entry>self.equity*self.leverage:
            raise ValueError("insufficient simulated margin")

def simulate_closed_candle(order:PaperOrder,high:float,low:float,
                           maker_bps:float=2,taker_bps:float=5,
                           spread_bps:float=2,slippage_bps:float=3,
                           signed_funding_rate:float=0):
    """Closed-candle conservative execution; same-candle TP+SL -> SL.
    Funding signed positive = paid by LONG, received by SHORT.
    Synthetic costs, not historical fill evidence.
    """
    order.validate()
    if not all(isfinite(v) for v in (high,low,maker_bps,taker_bps,spread_bps,slippage_bps,signed_funding_rate)):
        raise ValueError("nonfinite candle/cost")
    if high<low or low<=0 or min(maker_bps,taker_bps,spread_bps,slippage_bps)<0:
        raise ValueError("invalid candle/cost")
    stop_hit=low<=order.stop if order.side=="LONG" else high>=order.stop
    target_hit=high>=order.target if order.side=="LONG" else low<=order.target
    if not (stop_hit or target_hit):
        return {"status":"OPEN","exit":None,"net_pnl":None}
    exit_price=order.stop if stop_hit else order.target
    direction=1 if order.side=="LONG" else -1
    gross=direction*(exit_price-order.entry)*order.quantity
    notional=order.quantity*(order.entry+exit_price)
    execution_cost=notional*(taker_bps+spread_bps/2+slippage_bps)/10000
    funding_cost=direction*signed_funding_rate*order.quantity*order.entry
    net=gross-execution_cost-funding_cost
    return {"status":"STOP" if stop_hit else "TARGET","exit":exit_price,
            "gross_pnl":gross,"execution_cost":execution_cost,
            "funding_cost":funding_cost,"net_pnl":net,
            "net_r":net/(order.quantity*abs(order.entry-order.stop)),
            "cost_model":"SCENARIO_ONLY","real_order":False}


def simulate_bracket_path(record, bars, as_of, *, evidence_kind="FORWARD_PAPER"):
    """Counterfactual closed-hour bracket scenario; never replaces a journal fill.

    Assumes the recorded entry was attainable (OHLC cannot prove this).
    Unknown same-hour sequences use explicitly flagged conservative assumptions.
    Missing funding remains unknown; results exclude funding, never imply zero.
    """
    import datetime as dt
    from atlas.v61.analytics import number, positive, stamp
    entered=stamp(record.get('entered_at'))
    if not entered or not isinstance(as_of,dt.datetime) or not as_of.tzinfo or entered>as_of:
        raise ValueError('SCENARIO_CLOCK')
    if evidence_kind not in ('FORWARD_PAPER','BACKTEST_SCENARIO') or record.get('kind')!=evidence_kind or record.get('status') not in ('OPEN','CLOSED'):raise ValueError('SCENARIO_EVIDENCE_PLANE')
    plane_metadata={'evidence_kind':evidence_kind} if evidence_kind=='BACKTEST_SCENARIO' else {}
    e,sl,tp1,tp2,qty=[number(record.get(k)) for k in ('entry','initial_sl','tp1','tp2','qty')]
    side=record.get('side');cost=record.get('cost_model') or {}
    if not all(positive(v) for v in (e,sl,tp1,tp2,qty)) or side not in ('LONG','SHORT'):
        raise ValueError('SCENARIO_RECORD_VALUES')
    if not (sl<e<tp1<tp2 if side=='LONG' else tp2<tp1<e<sl):raise ValueError('SCENARIO_BRACKET_GEOMETRY')
    if cost.get('roundtrip_bps')!=18 or cost.get('not_actual_fills') is not True:
        raise ValueError('SCENARIO_COST_PROVENANCE')
    end=stamp(record.get('closed_at')) if record.get('status')=='CLOSED' else as_of
    if not end or end>as_of or end<=entered:raise ValueError('SCENARIO_EXIT_CLOCK')
    hour=3600000;start=int(entered.timestamp()*1000)//hour*hour;until=int(end.timestamp()*1000)//hour*hour
    if record.get('status')=='CLOSED' and int(end.timestamp()*1000)!=until:raise ValueError('SCENARIO_EXIT_NOT_HOURLY')
    if not isinstance(bars,list) or len(bars)>300 or (until-start)//hour>300:raise ValueError('SCENARIO_BAR_LIMIT')
    if [r[0] for r in bars if isinstance(r,list) and len(r)==5]!=list(range(start,until,hour)):
        raise ValueError('SCENARIO_GAP_OR_REVERSED')
    for t,o,h,l,c in bars:
        if type(t) is not int or t%hour or t+hour>as_of.timestamp()*1000 or not all(positive(v) for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:
            raise ValueError('SCENARIO_INVALID_OR_FUTURE_BAR')
    sign=1 if side=='LONG' else -1;remaining=qty;taken=False;fills=[];flags=[]
    initial_sl=sl;oneway=18/20000;realized=costs=0.;last=None;closed=None
    def fill(t,price,amount,reason,basis):
        nonlocal remaining,realized,costs,closed
        fee=amount*(e+price)*oneway;pnl=sign*(price-e)*amount-fee
        if not all(isfinite(x) for x in (fee,pnl)):raise ValueError('SCENARIO_NONFINITE_RESULT')
        remaining=max(0.,remaining-amount);realized+=pnl;costs+=fee
        fills.append({'bar_open_ms':t,'bar_closed_at':dt.datetime.fromtimestamp((t+hour)/1000,dt.timezone.utc).isoformat(),'price':price,'qty':amount,'reason':reason,'ordering_basis':basis,'cost_scenario':fee,'pnl_excluding_funding':pnl})
        if remaining<=qty*1e-12:remaining=0.;closed=fills[-1]['bar_closed_at']
    for t,o,h,l,c in bars:
        if not remaining:break
        if t==start and t==entered.timestamp()*1000 and o!=e:
            return {'status':'ENTRY_WINDOW_UNRESOLVED','model':'CONSERVATIVE_OHLC_BRACKET_V1',**plane_metadata,'reason':'Reference entry differs from the observed entry-time open','execution_authorized':False,'funding_status':'NOT_OBSERVED','original_journal_mutated':False}
        if t<entered.timestamp()*1000:
            if not l<=e<=h or (l<=sl if sign==1 else h>=sl) or (h>=tp1 if sign==1 else l<=tp1):
                return {'status':'ENTRY_WINDOW_UNRESOLVED','model':'CONSERVATIVE_OHLC_BRACKET_V1',**plane_metadata,'reason':'Entry-hour pre/post-entry sequence or reference attainability is unknown','execution_authorized':False,'funding_status':'NOT_OBSERVED','original_journal_mutated':False}
            continue
        last=c
        # Open is observed before the remaining range: a protective stop gapped through
        # cannot be filled at its old, better level. TP limits get no price improvement.
        if sign*(o-sl)<=0:
            fill(t,o,remaining,'GAP_STOP_AT_OPEN','OPEN_PRECEDES_RANGE');continue
        tp1_at_open=not taken and sign*(o-tp1)>=0
        if tp1_at_open:
            fill(t,tp1,qty/2,'TP1_LIMIT_AT_OPEN','LIMIT_AT_OR_THROUGH_OPEN');taken=True;sl=e
        if remaining and sign*(o-tp2)>=0:
            fill(t,tp2,remaining,'TP2_LIMIT_AT_OPEN','LIMIT_AT_OR_THROUGH_OPEN');continue
        stop_hit=l<=sl if sign==1 else h>=sl
        target_hit=h>=tp1 if sign==1 else l<=tp1
        second_hit=h>=tp2 if sign==1 else l<=tp2
        if stop_hit:
            if second_hit or (not taken and target_hit):flags.append({'bar_open_ms':t,'code':'SL_TP_ORDER_UNKNOWN_STOP_FIRST'})
            fill(t,sl,remaining,'BE_STOP' if taken else 'SL_STOP','CONSERVATIVE_STOP_FIRST' if flags and flags[-1]['bar_open_ms']==t else 'ONLY_ACTIVE_EXIT_LEVEL');continue
        if not taken and target_hit:
            fill(t,tp1,qty/2,'TP1_LIMIT','RANGE_TOUCH_SCENARIO');taken=True;sl=e
            # The low/high may precede TP1, or follow it. Assume the new BE stop
            # follows TP1 conservatively; do not pretend this order was observed.
            if l<=e if sign==1 else h>=e:
                flags.append({'bar_open_ms':t,'code':'TP1_BE_ORDER_UNKNOWN_BE_ASSUMED'})
                fill(t,e,remaining,'BE_STOP_ASSUMED','CONSERVATIVE_NEW_BE_STOP');continue
        if taken and remaining and second_hit:fill(t,tp2,remaining,'TP2_LIMIT','RANGE_TOUCH_SCENARIO')
    unrealized=sign*(last-e)*remaining-remaining*(e+last)*oneway if last is not None and remaining else 0. if not remaining else None
    if unrealized is not None and not isfinite(unrealized):raise ValueError('SCENARIO_NONFINITE_RESULT')
    return {'status':'CLOSED_SCENARIO' if not remaining else 'OPEN_SCENARIO','model':'CONSERVATIVE_OHLC_BRACKET_V1',**plane_metadata,'assumption':'Recorded entry assumed attainable; closed-hour OHLC is not tick order or actual execution','funding_status':'NOT_OBSERVED; PnL explicitly excludes funding','execution_authorized':False,'original_journal_mutated':False,'roundtrip_bps':18,'initial_sl':initial_sl,'remaining_qty':remaining,'tp1_taken':taken,'fills':fills,'ambiguities':flags,'scenario_realized_pnl_excluding_funding':realized,'scenario_unrealized_pnl_excluding_funding':unrealized,'realized_costs_scenario':costs,'closed_bar_at':closed,'mark_basis':'Last complete post-entry hour before simulated closure; no post-exit mark','initial_partial_hour_excluded':entered.timestamp()*1000>start}
