"""Same-instrument checks of the canonical JEV snapshot against a separate OHLC read.

A successful comparison never authorizes a trade. Market snapshots and technical
frames have different seeds and volume units. Only price-derived quantities
from the same 250-bar window on the same contract are comparable here.
"""
from decimal import Decimal, localcontext
import hashlib
import math

from atlas.v61.analytics import boundary, canonical, stamp, validate_bars, recent
from atlas.v61.indicator_audit import reference
from atlas.v61.reference_gate import check

INTERVALS = ('1H', '4H', '1D')


def anchor(raw, frame, tf, now):
    """Called on the existing public swap response. No new HTTP or database reads."""
    if tf not in INTERVALS or frame.get('source') != 'OKX_PERPETUAL':
        return None
    audit = frame.get('indicator_audit') or {}
    if (frame.get('status') != 'OK' or audit.get('status') != 'PASS'
            or frame.get('instrument') != audit.get('instrument')
            or frame.get('closed_at') != audit.get('closed_at')
            or tf != audit.get('timeframe') or audit.get('source') != frame['source']):
        return None
    rows = validate_bars(raw, tf, now)[-250:]
    if len(rows) != 250:
        return None
    values = reference(rows, tf, now)
    numbers = {k: values[k] for k in ('price', 'ema200', 'rsi14')}
    if tf == '4H':
        numbers['atr14'] = values['atr14']
        with localcontext() as ctx:
            ctx.prec = 70
            closes = [Decimal.from_float(float(r[4])) for r in rows[-20:]]
            avg = sum(closes)/20
            sigma = (sum((c-avg)**2 for c in closes)/20).sqrt()
            numbers['percent_b'] = float((closes[-1]-avg)/(4*sigma) + Decimal('0.5')) if sigma else 0.5
    # Hash only the fields shared with the canonical computation. Base volume
    # and turnover have different units, so no volume-equivalence claim.
    inputs = dict(instrument=frame['instrument'], source=frame['source'], timeframe=tf,
                  closed_at=frame['closed_at'], ohlc=[r[:5] for r in rows])
    return {'input_sha256':hashlib.sha256(canonical(inputs).encode()).hexdigest(),
            'instrument':frame['instrument'], 'closed_at':frame['closed_at'],
            'timeframe':tf, 'bars':len(rows), 'values':numbers}


def compare(asset, symbol, tf, evidence, now, source_time):
    row = {'symbol':symbol, 'timeframe':tf, 'status':'UNAVAILABLE'}
    instrument = symbol + '-USDT-SWAP'
    if not asset or asset.get('symbol') != symbol or not evidence:
        return dict(row, reason='MISSING_OR_AMBIGUOUS_INPUT')
    if (asset.get('source') != 'OKX_SWAP' or asset.get('instrument') != instrument
            or evidence['instrument'] != instrument or evidence['timeframe'] != tf):
        return dict(row, reason='DIFFERENT_INSTRUMENT_OR_SOURCE')
    frame = (asset.get('timeframes') or {}).get(tf.lower()) or {}
    if (frame.get('status') != 'OK' or frame.get('source') != asset['source']
            or evidence['bars'] != 250 or (tf != '4H' and frame.get('bars') != 250)):
        return dict(row, reason='UNVERIFIED_OR_DIFFERENT_HISTORY')
    end = boundary(now, tf)
    if (not recent(source_time, now, 4500) or stamp(source_time) < end
            or stamp(frame.get('closed_at')) != end or stamp(evidence['closed_at']) != end
            or (tf == '4H' and stamp(asset.get('candle_closed_at')) != end)):
        return dict(row, reason='CLOSE_OR_SNAPSHOT_CLOCK')
    expected = dict(evidence['values'])
    reported = {key:frame.get(key) for key in ('price','ema200','rsi14')}
    if tf == '4H':
        for key in ('atr14','percent_b'):
            reported[key] = asset.get(key)
        for outer, inner in [('price','price'),('ema200','ema200'),('rsi','rsi14')]:
            expected['asset_'+outer] = expected[inner]
            reported['asset_'+outer] = asset.get(outer)
    failed = []
    for key, target in expected.items():
        value = reported[key]
        # Same scale-aware tolerance as the existing Decimal audit.
        scale = max(1., abs(target)) if key in ('rsi14','asset_rsi','percent_b') else expected['price']
        tolerance = 128*math.ulp(scale) + abs(target)*1e-10
        if (type(value) not in (float, int) or not math.isfinite(value)
                or not math.isfinite(target) or abs(value-target) > tolerance):
            failed.append(key)
    return dict(row, status='MISMATCH' if failed else 'MATCH', failed_fields=failed,
                closed_at=evidence['closed_at'], instrument=instrument, bars=250,
                input_sha256=evidence['input_sha256'], compared_fields=len(expected))


def assess_inputs(market, mtf, now):
    assets = market.get('assets', [])
    source_time = market.get('ts_utc')
    rows = []
    for bundle in mtf:
        if bundle.get('market') != 'PERPETUAL':
            continue
        symbol = bundle['symbol']
        matches = [a for a in assets if a.get('symbol') == symbol]
        asset = matches[0] if len(matches) == 1 else None
        for tf in INTERVALS:
            frame = bundle['timeframes'].get(tf) or {}
            rows.append(compare(asset, symbol, tf, frame.get('_jev_anchor'), now, source_time))
    matched = sum(r['status'] == 'MATCH' for r in rows)
    conflicts = sum(r['status'] == 'MISMATCH' for r in rows)
    return {'schema':'ATLAS_JEV_NUMERIC_AUDIT_V1', 'checked_at':now.isoformat(),
            'source_at':source_time, 'rows':rows, 'expected':len(rows), 'matched':matched,
            'mismatches':conflicts, 'unavailable':len(rows)-matched-conflicts,
            'status':'MISMATCH' if conflicts else 'MATCH_FOR_SELECTED_FRAMES' if rows and matched == len(rows) else 'INCOMPLETE',
            'execution_authorized':False,
            'scope':'OKX USDT swaps, price/EMA200/RSI14 and 4H ATR14/percent B. Same venue, separate OHLC read, 250-bar seed. Excludes volume, other contracts, model quality and trading approval.'}


def checked_decisions(market, outcome, now):
    """Only veto a verified numeric conflict. A comparison cannot promote WAIT."""
    conflicts = {r['symbol'] for r in outcome['rows'] if r['status']=='MISMATCH'}
    decisions = [check(a, market, now) for a in market.get('assets', [])]
    for result in decisions:
        if result['symbol'] in conflicts:
            checks = {**result['checks'], 'jev_numeric_agreement':False}
            reasons = [k for k,v in checks.items() if not v]
            result.update(checks=checks, reasons=reasons, remaining=reasons, state='WAIT',
                          readiness_score=0, execution_authorized=False)
    return decisions
