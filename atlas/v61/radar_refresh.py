"""Final, bounded fast-radar read in the disposable collector checkout only."""
import copy
import datetime as dt
import json
import os
import re
import subprocess
import time

from atlas.v61.analytics import UTC, boundary, positive, recent, stamp, unpack

SCHEMA = 'ATLAS_FAST_RADAR_V1'
TTL = 1200
SOURCE = 'https://github.com/farham2021/atlas-terminal/blob/'


def checkout_public(kind):
    """Only the configured Actions checkout. No ref, path or command comes from a feed."""
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('GITHUB_REPOSITORY') != 'farham2021/atlas-terminal':
        raise ValueError('NOT_COLLECTOR')
    config = {'radar': ('atlas-market-radar', 'latest.json', 1_000_000),
              'market': ('atlas-jev-feed', 'atlas_state.jev.json', 2_000_000)}
    if kind not in config:
        raise ValueError('UNKNOWN_PUBLIC_FEED')
    ref, filename, limit = config[kind]
    def git(*args, timeout=3):
        return subprocess.check_output(['git', *args], timeout=timeout,
                                       stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    git('fetch', '--no-tags', '--no-recurse-submodules', '--depth=1',
        'origin', 'refs/heads/'+ref, timeout=10)
    sha = git('rev-parse', '--verify', 'FETCH_HEAD^{commit}').decode('ascii').strip()
    if not re.fullmatch('[0-9a-f]{40}', sha):
        raise ValueError('RADAR_REF')
    path = sha + ':' + filename
    if not 0 < int(git('cat-file', '-s', path)) <= limit:
        raise ValueError('RADAR_SIZE')
    return sha, json.loads(git('show', path))


def checkout_radar():
    return checkout_public('radar')


def valid_observations(p, now):
    if not isinstance(p, dict) or p.get('schema') != SCHEMA or p.get('mode') != 'SHADOW':
        return False
    rows = p.get('rows')
    if not isinstance(rows, list) or not 0 < len(rows) <= 10 or not all(isinstance(r, dict) for r in rows):
        return False
    generated, complete = stamp(p.get('generated_at')), stamp(p.get('completed_at'))
    coverage = p.get('coverage')
    observed = sum(row.get('status') == 'OBSERVED' for row in rows)
    return (p.get('status') in ('PARTIAL', 'OK') and isinstance(coverage, dict)
            and type(coverage.get('observed')) is int and 0 < observed == coverage['observed']
            and type(coverage.get('targeted')) is int and coverage['targeted'] == len(rows)
            and recent(p.get('generated_at'), now, TTL)
            and complete is not None and generated <= complete <= now
            and recent(p.get('broad_generated_at'), generated, 3600))


def recheck(original, transport, now, read=checkout_radar, clock=lambda: dt.datetime.now(UTC)):
    """One last chance after concurrent publishers finish. Keep history and original clocks."""
    state = copy.deepcopy(transport or {})
    state.pop('radar_recheck', None)
    valid = valid_observations(original, now)
    if valid and recent(original['generated_at'], now, 600) and stamp(original['generated_at']) >= boundary(now, '15M'):
        return original, state
    started = time.monotonic()
    try:
        sha, envelope = read()
        finished = clock()
        if finished < now or not isinstance(sha, str) or not re.fullmatch('[0-9a-f]{40}', sha):
            raise ValueError('RADAR_REF_OR_TIME')
        p = unpack(envelope, SCHEMA, finished, TTL)
        if not valid_observations(p, finished):
            raise ValueError('RADAR_CONTENT')
        at = stamp(p['generated_at'])
        old = stamp(state.get('last_payload_at'))
        if old and at < old:
            raise ValueError('ROLLBACK')
        if old and at == old and state.get('last_payload_sha256') not in (None, envelope['sha256']):
            raise ValueError('CONFLICT')
        if original:
            before = stamp(original.get('generated_at'))
            if before and at < before:
                raise ValueError('ROLLBACK')
            if before == at and p != original:
                raise ValueError('CONFLICT')
        attempt = {'provider':'git_pinned', 'status':'VERIFIED', 'commit':sha,
                   'duration_ms':round((time.monotonic()-started)*1000,1)}
        # Preserve the HTTP counters. Recovery here is an independent final read.
        since = state.get('unavailable_since')
        if since:
            state['recovery_seconds'] = max(0, finished.timestamp()-since)
        state.update(last_payload_at=p['generated_at'], last_payload_sha256=envelope['sha256'],
                     last_success_at=finished.isoformat(), unavailable_since=None,
                     last_source=SOURCE + sha + '/latest.json', radar_recheck=attempt)
        return p, state
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError, subprocess.SubprocessError) as exc:
        allowed = {'STALE','HASH','SCHEMA','ENVELOPE','RADAR_CONTENT','ROLLBACK','CONFLICT',
                   'RADAR_REF','RADAR_SIZE','RADAR_REF_OR_TIME','NOT_COLLECTOR'}
        code = str(exc) if isinstance(exc, ValueError) and str(exc) in allowed else 'RADAR_READ_FAILED'
        state['radar_recheck'] = {'provider':'git_pinned','status':'REJECTED','code':code}
        return (original if valid and code != 'CONFLICT' else {}), state


def report(payload, transport, now):
    """Transport freshness and current closed 15m evidence are separate."""
    out = {'status':'UNAVAILABLE', 'generated_at':None, 'expected_close':boundary(now, '15M').isoformat(),
           'checked_at':now.isoformat(), 'rows':[], 'transport':transport.get('radar_recheck'),
           'execution_authorized':False, 'mode':'SHADOW_OBSERVATION_ONLY'}
    if not valid_observations(payload, now):
        return out
    out['generated_at'] = payload['generated_at']
    out['targeted'] = len(payload['rows'])
    out['observed'] = payload['coverage']['observed']
    for row in payload['rows']:
        tech = row.get('technical')
        if row.get('status') != 'OBSERVED' or not isinstance(tech, dict):
            continue
        close = stamp(tech.get('closed_at'))
        if close != boundary(now, '15M') or close > stamp(payload['generated_at']) or not positive(tech.get('price')):
            continue
        item = {k:row.get(k) for k in ('symbol','venue','contract')}
        if not all(isinstance(v, str) and 0 < len(v) <= 60 for v in item.values()):
            continue
        item.update(closed_at=tech['closed_at'], close=tech['price'],
                    rvol=tech.get('rvol_quote') if positive(tech.get('rvol_quote')) else None)
        out['rows'].append(item)
    out['status'] = ('CURRENT' if len(out['rows']) == out['targeted']
                     else 'PARTIAL' if out['rows'] else 'CURRENT_CLOSED_BAR_MISSING')
    return out
