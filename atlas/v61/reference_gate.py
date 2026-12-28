"""Additional prospective checks for the observed hourly reference, never retroactive."""
import math
from atlas.v61.analytics import POLICY, boundary, gate, stamp
from atlas.v61.explain import explain


def positive_real(x):
    return type(x) in (int, float) and math.isfinite(x) and x > 0


def check(asset, snapshot, now):
    frames = asset.get('timeframes') or {}
    daily, hour = frames.get('1d') or {}, frames.get('1h') or {}
    if type(daily.get('bars')) is not int:
        daily = {**daily, 'bars':0}
        asset = {**asset, 'timeframes':{**frames, '1d':daily}}
    original = gate(asset, snapshot, now)
    checks = original['checks'].copy()
    checks['daily_220'] = checks['daily_220'] and stamp(daily.get('closed_at')) == boundary(now,'1D')
    checks['unique_asset'] = sum(isinstance(row,dict) and row.get('symbol')==asset.get('symbol')
                                 for row in snapshot.get('assets',[])) == 1
    checks['reference_clock'] = bool(stamp(snapshot.get('ts_utc')) and
                                     stamp(snapshot['ts_utc']) >= boundary(now,'1H'))
    # A permitted difference from a planned entry cannot waive the 2R floor
    # at the actual price used for position sizing and virtual fills.
    entry, side = hour.get('price'), asset.get('side')
    stop, first, second = (asset.get(k) for k in ('sl','tp1','tp2'))
    geometry = all(positive_real(x) for x in (entry,stop,first,second)) and (
        (side=='LONG' and stop<entry<first<second) or
        (side=='SHORT' and second<first<entry<stop))
    gross = net = None
    if geometry:
        risk, reward = abs(entry-stop), abs(second-entry)
        cost = POLICY['roundtrip_bps']/20000
        gross = reward/risk
        net = (reward-(entry+second)*cost)/(risk+(entry+stop)*cost)
        if not positive_real(gross) or not math.isfinite(net):
            gross = net = None
    checks['reference_rr'] = bool(gross is not None and gross>=POLICY['rr_min'] and net>=POLICY['rr_min'])
    blocked = [k for k,passed in checks.items() if not passed]
    readiness = min(original['readiness_score'],round(100*sum(checks.values())/len(checks),1))
    return {**original, **explain(asset,checks), 'checks':checks, 'reasons':blocked,
            'remaining':blocked, 'state':'WAIT' if blocked else 'REVIEW',
            'reference_rr_gross':gross, 'reference_rr_net':net,
            'reference_price':entry if positive_real(entry) else None,
            'reference_at':hour.get('closed_at'), 'readiness_score':readiness,
            'source_at':snapshot.get('ts_utc'),'execution_authorized':False}


REQUIRED_CHECKS = ('daily_220','current_4h','current_1h','rr_after_cost','rr_gross',
                'snapshot_fresh','canonical_research','side','entry_distance',
                'alignment','geometry','reference_rr','reference_clock','unique_asset')


def review_current(diagnostic, snapshot, now):
    """Revalidate pending notifications against the current candle at delivery time."""
    from atlas.v61.analytics import recent
    source = diagnostic.get('source_at')
    health = (snapshot.get('health') or {}).get('market') or {}
    policy = snapshot.get('policy') or {}
    checks = diagnostic.get('checks') or {}
    return (diagnostic.get('state') == 'REVIEW' and diagnostic.get('execution_authorized') is False
            and snapshot.get('execution_authorized') is False
            and policy.get('daily_min_bars') == 220 and positive_real(policy.get('rr_min'))
            and policy['rr_min'] >= 2 and policy.get('production_parameter_changes') is False
            and diagnostic.get('reasons') == [] and all(checks.get(k) is True for k in REQUIRED_CHECKS)
            and all(v is True for v in checks.values())
            and all(positive_real(diagnostic.get(k)) and diagnostic[k]>=policy['rr_min']
                    for k in ('rr_net_scenario','reference_rr_net'))
            and health.get('status')=='VERIFIED' and recent(snapshot.get('generated_at'),now,1800)
            and recent(source,now,4500) and stamp(source)==stamp(health.get('at'))
            and boundary(now,'1H') <= stamp(source) <= stamp(snapshot['generated_at'])
            and stamp(diagnostic.get('reference_at'))==boundary(now,'1H'))


def near_entries(snapshot, now):
    """Show a WAIT only when the measured entry distance is its sole blocker.

    Keep the entire diagnostic table. Do not rank an absent setup by the
    number of checks that happen to be true. Never synthesize a review.
    """
    from collections import Counter
    from atlas.v61.analytics import recent
    health=(snapshot.get('health') or {}).get('market') or {}
    policy=snapshot.get('policy') or {}
    source=health.get('at')
    generated=snapshot.get('generated_at')
    if not (snapshot.get('execution_authorized') is False
            and policy.get('daily_min_bars')==220 and positive_real(policy.get('rr_min'))
            and policy['rr_min']>=2 and policy.get('production_parameter_changes') is False
            and health.get('status')=='VERIFIED' and recent(generated,now,1800)
            and recent(source,now,4500) and boundary(now,'1H')<=stamp(source)<=stamp(generated)):
        return []
    rows=snapshot.get('diagnostics') or []
    names=Counter(r['symbol'] for r in rows if isinstance(r,dict) and isinstance(r.get('symbol'),str))
    def only_distance(r):
        checks=r.get('checks') or {}
        distance=r.get('entry_distance_pct')
        return (isinstance(r.get('symbol'),str) and r['symbol'] and names[r['symbol']]==1
                and r.get('state')=='WAIT' and r.get('execution_authorized') is False
                and stamp(r.get('source_at'))==stamp(source)
                and stamp(r.get('reference_at'))==boundary(now,'1H')
                and positive_real(r.get('reference_price')) and positive_real(distance) and distance>.25
                and r.get('reasons')==r.get('remaining')==['entry_distance']
                and isinstance(checks,dict) and all(k in checks for k in REQUIRED_CHECKS)
                and all(v is (k!='entry_distance') for k,v in checks.items())
                and all(positive_real(r.get(k)) and r[k]>=policy['rr_min']
                        for k in ('rr_net_scenario','reference_rr_net')))
    return sorted([r for r in rows if isinstance(r,dict) and only_distance(r)],
                  key=lambda r:(r['entry_distance_pct'],r['symbol']))[:20]
