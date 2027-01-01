"""Read-only replay of the Forward paper model from its hourly references."""
import math

from atlas.v61.analytics import POLICY, boundary, stamp
from atlas.v61.reference_gate import positive_real


def matches(value, expected):
    return (type(value) in (int, float) and math.isfinite(value)
            and math.isclose(value, expected, rel_tol=1e-13, abs_tol=0.0))


def verify_reference(row, as_of):
    """Check recorded observations only. No inferred ticks, executions or funding cash."""
    entry, stop, first, second, qty = (row.get(k) for k in ('entry', 'initial_sl', 'tp1', 'tp2', 'qty'))
    direction = {'LONG': 1, 'SHORT': -1}.get(row.get('side'))
    model = row.get('cost_model')
    previous = stamp(row.get('entered_at'))
    if (not previous or previous > as_of or not direction
            or not all(positive_real(v) for v in (entry, stop, first, second, qty))
            or not all(direction * (b-a) > 0 for a, b in ((stop, entry), (entry, first), (first, second)))
            or not isinstance(model, dict) or model.get('not_actual_fills') is not True
            or model.get('funding') != 'NOT_OBSERVED_NOT_ZERO'
            or model.get('roundtrip_bps') != POLICY['roundtrip_bps']):
        raise ValueError('FORWARD_REFERENCE_INVALID')
    rate = POLICY['roundtrip_bps'] / 20000
    risk, reward = abs(entry-stop), abs(entry-second)
    net_rr = (reward-(entry+second)*rate) / (risk+(entry+stop)*rate)
    floor = max(2, POLICY['rr_min'])
    # The stored ratio was added prospectively. Recalculate from original levels
    # without adding a field to a legacy record.
    if (not math.isfinite(net_rr) or reward/risk < floor or net_rr < floor
            or ('reference_rr_net' in row and not matches(row['reference_rr_net'], net_rr))):
        raise ValueError('FORWARD_REFERENCE_RR')

    def trigger(price):
        if direction * (price-stop) <= 0:
            return 'SL_REFERENCE'
        if direction * (price-second) >= 0:
            return 'TP2_REFERENCE'
        if not partial and direction * (price-first) >= 0:
            return 'TP1_REFERENCE'
        return None

    remaining, partial = qty, False
    realized = costs = 0.0
    fills = row.get('fills')
    if not isinstance(fills, list) or len(fills) > 2:
        raise ValueError('FORWARD_FILL_COUNT')
    for fill in fills:
        if not isinstance(fill, dict):
            raise ValueError('FORWARD_FILL_REFERENCE')
        at, price = stamp(fill.get('at')), fill.get('price')
        if (not remaining or not at or not previous < at <= as_of or at != boundary(at, '1H')
                or not positive_real(price)
                or fill.get('method') != 'OBSERVED_CLOSED_1H_REFERENCE_NOT_EXECUTED_FILL'):
            raise ValueError('FORWARD_FILL_REFERENCE')
        reason = trigger(price)
        size = remaining/2 if reason == 'TP1_REFERENCE' else remaining
        fee = size * (entry+price) * rate
        pnl = direction * (price-entry) * size - fee
        if (not reason or fill.get('reason') != reason or not matches(fill.get('qty'), size)
                or not matches(fill.get('cost_scenario'), fee)
                or not matches(fill.get('net_scenario_pnl'), pnl)):
            raise ValueError('FORWARD_FILL_REPLAY')
        if reason == 'TP1_REFERENCE':
            partial, stop = True, entry
        previous, remaining = at, remaining-size
        realized += pnl
        costs += fee

    if (row.get('tp1_taken') is not partial or not matches(row.get('sl'), stop)
            or not matches(row.get('remaining_qty'), remaining)
            or not matches(row.get('realized_pnl'), realized) or not matches(row.get('costs'), costs)):
        raise ValueError('FORWARD_BALANCE_REPLAY')
    mark, price = stamp(row.get('last_mark_at')), row.get('last_mark_price')
    floating = row.get('unrealized_pnl')
    if not remaining:
        final = fills[-1]
        if (row.get('status') != 'CLOSED' or not matches(floating, 0) or mark != previous
                or stamp(row.get('closed_at')) != previous or row.get('exit_reason') != final['reason']
                or not matches(row.get('exit'), final['price']) or not matches(price, final['price'])):
            raise ValueError('FORWARD_EXIT_REPLAY')
        return
    if row.get('status') != 'OPEN' or any(row.get(k) is not None for k in ('closed_at', 'exit', 'exit_reason')):
        raise ValueError('FORWARD_OPEN_STATE')
    if not mark:
        if fills or row.get('last_mark_at') is not None or price is not None or floating is not None:
            raise ValueError('FORWARD_MISSING_MARK')
        return
    if (not previous <= mark <= as_of or mark != boundary(mark, '1H') or not positive_real(price)
            or (mark == previous and (not fills or not matches(price, fills[-1]['price'])))
            or trigger(price)):
        raise ValueError('FORWARD_MARK_REPLAY')
    # An unavailable current quote deliberately clears floating P&L.
    if floating is not None and (mark != boundary(as_of, '1H') or not matches(
            floating, direction*(price-entry)*remaining - remaining*(entry+price)*rate)):
        raise ValueError('FORWARD_UNREALIZED_REPLAY')


def verify_hourly_closes(records, bundle, as_of, published=None):
    """Bind reference prices to the existing frozen candles. No extra provider calls."""
    from atlas.v61.replay_audit import HOUR, URL, VERSION, record_fingerprint, reproduce

    for row in records:
        if not row['fills'] and not row.get('last_mark_at'):
            continue
        if (bundle.get('schema') != VERSION or bundle.get('mode') != 'READ_ONLY_RESEARCH'
                or bundle.get('execution_authorized') is not False
                or bundle.get('original_journal_mutated') is not False):
            raise ValueError('FORWARD_OHLC_BOUNDARY')
        # A report may be recomputed after the decision. Its actual candle receipts
        # and the collection cutoff must still precede the decision (see reproduce).
        if 'inputs_collected_at' in bundle:
            if not (published and stamp(bundle['as_of']) == as_of <= stamp(bundle['generated_at']) <= published):
                raise ValueError('FORWARD_OHLC_BOUNDARY')
        elif not stamp(bundle['as_of']) <= stamp(bundle['generated_at']) <= as_of:
            raise ValueError('FORWARD_OHLC_BOUNDARY')
        result = bundle['results'][row['id']]
        if result.get('record_sha256') != record_fingerprint(row):
            raise ValueError('FORWARD_OHLC_RECORD')
        reproduce(bundle, row['id'])
        evidence = bundle['inputs'][result['input_sha256']]
        if evidence.get('timeframe') != '1H' or evidence.get('provider_url') != URL:
            raise ValueError('FORWARD_OHLC_SOURCE')
        received = stamp(evidence['received_at'])
        if not received or not evidence['bars'] or evidence['bars'][-1][0]+HOUR > int(received.timestamp()*1000):
            raise ValueError('FORWARD_OHLC_RECEIPT')
        closes = {opened+HOUR: close for opened, _, _, _, close in evidence['bars']}
        observations = [(f['at'], f['price']) for f in row['fills']]
        observations.append((row['last_mark_at'], row['last_mark_price']))
        for at, price in observations:
            if closes.get(int(stamp(at).timestamp()*1000)) != price:
                raise ValueError('FORWARD_OHLC_CLOSE')
