"""Reconcile realized cash events, including partial exits; no synthetic history."""
import math
import statistics
from atlas.v61.analytics import number, stamp

def reconcile(records, capital):
    planes={r.get('kind') for r in records if r.get('kind')}
    if len(planes)>1:raise ValueError('MIXED_PERFORMANCE_PLANES')
    if number(capital) is None or capital<=0:raise ValueError('INVALID_CAPITAL')
    events=[];r_values=[];closed=0
    for index,row in enumerate(records):
        value=number(row.get('realized_pnl',0))
        if value is None:raise ValueError('INVALID_REALIZED_PNL')
        fills=row.get('fills') or []
        if fills:
            total=0;costs=0
            for fill in fills:
                pnl=number(fill.get('net_scenario_pnl'));at=stamp(fill.get('at'))
                if pnl is None or not at:raise ValueError('INVALID_FILL_EVENT')
                fee=number(fill.get('cost_scenario'))
                if fee is None or fee<0:raise ValueError('INVALID_FILL_COST')
                costs+=fee
                entered=stamp(row.get('entered_at'));closed_at=stamp(row.get('closed_at'))
                if entered and at<=entered or closed_at and at>closed_at:raise ValueError('INVALID_EVENT_ORDER')
                total+=pnl;events.append((at,index,pnl))
            if not math.isclose(total,value,rel_tol=1e-9,abs_tol=1e-8):raise ValueError('FILL_LEDGER_MISMATCH')
            recorded_cost=number(row.get('costs'))
            if recorded_cost is None or not math.isclose(costs,recorded_cost,rel_tol=1e-9,abs_tol=1e-8):raise ValueError('COST_LEDGER_MISMATCH')
        elif row.get('status')=='CLOSED':
            at=stamp(row.get('closed_at'))
            if not at:raise ValueError('INVALID_CLOSE_TIME')
            events.append((at,index,value))
        elif value!=0:raise ValueError('MISSING_REALIZED_EVENTS')
        if row.get('status')=='CLOSED':
            closed+=1
            entry,sl,qty=(number(row.get(k)) for k in ('entry','initial_sl','qty'))
            if entry is not None and sl is not None and qty is not None and qty>0 and abs(entry-sl)>0:
                r_values.append(value/(qty*abs(entry-sl)))
    grouped={}
    for at,_,pnl in events:grouped[at]=grouped.get(at,0)+pnl
    equity=peak=capital;curve=[];drawdown=[]
    for at,value in sorted(grouped.items()):
        equity+=value;peak=max(peak,equity);dd=(peak-equity)/peak
        curve.append({'at':at.isoformat(),'equity':equity})
        drawdown.append({'at':at.isoformat(),'drawdown':dd})
    expected=capital+sum(r.get('realized_pnl',0) for r in records)
    if not math.isclose(equity,expected,rel_tol=1e-9,abs_tol=1e-8):raise ValueError('EQUITY_RECONCILIATION')
    excursions=[r for r in records if r.get('last_mark_at') or r.get('fills')]
    def mean(field):
        values=[number(r.get(field)) for r in excursions if number(r.get(field)) is not None]
        return statistics.mean(values) if values else None
    return {'equity_curve':curve,'drawdown_curve':drawdown,'max_drawdown':max((r['drawdown'] for r in drawdown),default=None),
            'average_r':statistics.mean(r_values) if closed and len(r_values)==closed else None,
            'average_r_coverage':{'known':len(r_values),'closed':closed},'mfe_mean':mean('mfe_pct'),'mae_mean':mean('mae_pct'),
            'excursion_samples':len(excursions),'sample_status':'INSUFFICIENT_SAMPLE' if closed<30 else 'DESCRIPTIVE_SAMPLE_AVAILABLE_NOT_OOS_APPROVAL',
            'curve_basis':'Realized scenario cash events including partial exits; not continuous mark-to-market equity. Funding is not inferred.',
            'reconciliation':'PASS','kind':next(iter(planes),'UNSPECIFIED')}
