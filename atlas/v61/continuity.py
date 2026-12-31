"""Check the two reads of the durable feed before any publication side effects."""
import json

from atlas.v61.analytics import POLICY, boundary, canonical, stamp, unpack
from atlas.v61.forward_audit import verify_reference
from atlas.v61.reference_gate import REQUIRED_CHECKS, positive_real
from atlas.v61.service_observations import restore, safe_advance


def journal(snapshot, now):
    value = snapshot.get('forward')
    if (not isinstance(value, dict) or value.get('schema') != 'ATLAS_V61_FORWARD_V1'
            or value.get('kind') != 'FORWARD_PAPER' or value.get('execution_authorized') is not False
            or snapshot.get('execution_authorized') is not False
            or type(value.get('retention_days')) is not int or value['retention_days'] < 183):
        raise ValueError('FORWARD_PARENT_INVALID')
    start = stamp(value.get('started_at'))
    decision = stamp(value.get('generated_at'))
    published = stamp(snapshot.get('generated_at'))
    if not (start and decision and published and start <= decision <= published <= now):
        raise ValueError('FORWARD_CLOCK_INVALID')
    records = value.get('records')
    if not isinstance(records, list) or len(records) > 50000:
        raise ValueError('FORWARD_RECORDS_INVALID')
    seen = set()
    signals = set()
    for row in records:
        if (not isinstance(row, dict) or row.get('kind') != 'FORWARD_PAPER'
                or row.get('status') not in ('OPEN', 'CLOSED') or not isinstance(row.get('fills'), list)
                or not isinstance(row.get('id'), str) or not row['id'] or row['id'] in seen
                or not isinstance(row.get('signal_id'), str) or not row['signal_id'] or row['signal_id'] in signals):
            raise ValueError('FORWARD_RECORD_INVALID')
        entry = stamp(row.get('entered_at'))
        if not entry or not start <= entry <= decision:
            raise ValueError('FORWARD_ENTRY_CLOCK')
        seen.add(row['id'])
        signals.add(row['signal_id'])
    return value


def read_parent(path, now, live=None):
    if not path.is_file():
        raise ValueError('PUBLISH_PARENT_MISSING')
    raw = path.read_bytes()
    if live is not None and (not live.is_file() or live.read_bytes() != raw):
        raise ValueError('PUBLISH_PARENT_CHANGED')
    snapshot = unpack(json.loads(raw), 'ATLAS_V61_V1')
    journal(snapshot, now)
    return snapshot


def service_parent(previous, root, now):
    sidecar = root / 'service-observations.json'
    try:
        backup = json.loads(sidecar.read_bytes()) if sidecar.exists() else None
    except (OSError, ValueError):
        backup = {'schema': 'UNREADABLE_SERVICE_SIDECAR'}
    parent = restore(previous.get('service_observations'), backup, now)
    if parent is None:
        raise ValueError('SERVICE_PARENT_MISSING')
    return parent


def check_forward(previous, current, now):
    old, new = journal(previous, now), journal(current, now)
    if (stamp(current['generated_at']) < stamp(previous['generated_at'])
            or stamp(new['generated_at']) < stamp(old['generated_at'])):
        raise ValueError('FORWARD_ROLLBACK')
    if (stamp(new['generated_at']) == stamp(old['generated_at'])
            or stamp(current['generated_at']) == stamp(previous['generated_at'])):
        if canonical(old) != canonical(new):
            raise ValueError('FORWARD_CLOCK_CONFLICT')
    for key in ('started_at', 'initial_capital_usd', 'parameter_versions'):
        if canonical(old[key]) != canonical(new[key]):
            raise ValueError('FORWARD_ORIGIN_CHANGED')
    if len(new['records']) < len(old['records']):
        raise ValueError('FORWARD_RECORD_LOST')
    for row in new['records'][len(old['records']):]:
        if (stamp(row['entered_at']) != stamp(new['generated_at'])
                or stamp(row['entered_at']) <= stamp(previous['generated_at'])
                or row['status'] != 'OPEN' or row['fills']):
            raise ValueError('FORWARD_BACKFILL')
        # The stored numerical reference was introduced prospectively.
        # Never retrofit it onto older records to satisfy this check.
        checks = row.get('entry_checks')
        if (not isinstance(checks, dict) or any(checks.get(k) is not True for k in REQUIRED_CHECKS)
                or not positive_real(row.get('reference_rr_net'))
                or row['reference_rr_net'] < max(2, POLICY['rr_min'])
                or (row.get('cost_model') or {}).get('roundtrip_bps') != POLICY['roundtrip_bps']
                or stamp(row.get('entry_reference_at')) != boundary(stamp(row['entered_at']), '1H')):
            raise ValueError('FORWARD_ENTRY_EVIDENCE')
        verify_reference(row, stamp(new['generated_at']))
    for before, after in zip(old['records'], new['records']):
        if before['id'] != after['id']:
            raise ValueError('FORWARD_RECORD_REPLACED')
        if before['status'] == 'CLOSED':
            if canonical(before) != canonical(after):
                raise ValueError('FORWARD_CLOSED_CHANGED')
            continue
        for key in ('signal_id', 'entered_at', 'symbol', 'venue', 'side', 'entry', 'initial_sl',
                    'strategy', 'parameter_version', 'entry_reference_at', 'snapshot_at', 'leverage',
                    'tp1', 'tp2', 'qty', 'cost_model', 'entry_checks', 'entry_evidence', 'reference_rr_net'):
            if canonical(before.get(key)) != canonical(after.get(key)):
                raise ValueError('FORWARD_ENTRY_CHANGED')
        if canonical(before['fills']) != canonical(after['fills'][:len(before['fills'])]):
            raise ValueError('FORWARD_FILL_CHANGED')
        additions = after['fills'][len(before['fills']):]
        if not additions:
            for key in ('status', 'remaining_qty', 'realized_pnl', 'costs', 'tp1_taken', 'sl'):
                if canonical(before.get(key)) != canonical(after.get(key)):
                    raise ValueError('FORWARD_FILL_MISSING')
        elif (len(additions) != 1 or not isinstance(additions[0], dict)
                or stamp(additions[0].get('at')) != boundary(stamp(new['generated_at']), '1H')
                or additions[0]['at'] != after.get('last_mark_at')
                or additions[0].get('price') != after.get('last_mark_price')
                or stamp(additions[0]['at']) <= stamp(before.get('last_mark_at') or before['entered_at'])):
            raise ValueError('FORWARD_FILL_CLOCK')
        if before.get('last_mark_at') or after.get('last_mark_at'):
            mark = stamp(after.get('last_mark_at'))
            prior = stamp(before.get('last_mark_at') or before['entered_at'])
            if (not mark or not prior or mark < prior or not positive_real(after.get('last_mark_price'))
                    or (mark == prior and before.get('last_mark_price') != after.get('last_mark_price'))
                    or (mark > prior and mark != boundary(stamp(new['generated_at']), '1H'))):
                raise ValueError('FORWARD_MARK_ROLLBACK')
        verify_reference(after, stamp(new['generated_at']))


def check_publication(previous_path, root, current, now):
    previous = read_parent(previous_path, now, root / 'latest.json')
    check_forward(previous, current, now)
    # Reproduce the service transition from the original publish worktree.
    # The collector's temporary sidecar already contains the new observation.
    parent = service_parent(previous, root, now)
    expected = safe_advance(parent, current, stamp(current['generated_at']))
    if canonical(expected) != canonical(current.get('service_observations')):
        raise ValueError('SERVICE_TRANSITION_MISMATCH')
    return previous
