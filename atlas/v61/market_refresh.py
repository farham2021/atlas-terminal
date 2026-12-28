"""Read-only confirmation of delayed JEV snapshots and observed derivatives."""
import copy
import datetime as dt
import json
import math
import re
import subprocess
import time

from atlas_core import validate_snapshot
from atlas.v61.analytics import UTC, boundary, recent, stamp, unpack, VENUES
from atlas.v61.radar_refresh import checkout_public
from atlas.v61.reliability import COMPONENT_SLA


def confirm_market(original, telemetry, now, read=checkout_public,
                   clock=lambda: dt.datetime.now(UTC)):
    """Verify the pinned object when an HTTP copy predates the hour or component TTL."""
    state = copy.deepcopy(telemetry or {})
    state.pop('market_recheck', None)
    original = original or {}
    at = stamp(original.get('ts_utc'))
    if at and boundary(now, '1H') <= at <= now and recent(original['ts_utc'], now, 900):
        return original, state
    if not original and any(a.get('code') in ('HASH', 'CONFLICT', 'SCHEMA', 'ROLLBACK')
                            for a in state.get('attempts', [])):
        return {}, state
    try:
        sha, env = read('market')
        finished = clock()
        if finished < now or not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{40}', sha):
            raise ValueError('REF_OR_CLOCK')
        data = unpack(env, 'ATLAS_JEV_V3', finished, 4500)
        validate_snapshot(json.dumps(env), now=finished)
        head = stamp(data.get('ts_utc'))
        watermark = stamp(state.get('last_payload_at'))
        if not head or not recent(data['ts_utc'], finished, 4500):
            raise ValueError('STALE')
        if any(t and head < t for t in (at, watermark)):
            raise ValueError('ROLLBACK')
        if ((watermark == head and state.get('last_payload_sha256') not in (None, env['sha256']))
                or (at == head and original != data)):
            raise ValueError('CONFLICT')
        if head == at:
            state['market_recheck'] = {'status':'UNCHANGED', 'commit':sha}
            return original, state
        if head < boundary(finished, '1H'):
            raise ValueError('PREVIOUS_HOUR')
        if not isinstance(data.get('assets'), list) or not data['assets'] or not all(
                isinstance(a,dict) and isinstance(a.get('symbol'),str) for a in data['assets']):
            raise ValueError('MARKET_SHAPE')
        since = state.get('unavailable_since')
        if since:
            state['recovery_seconds'] = max(0, finished.timestamp() - since)
        state.update(last_payload_at=data['ts_utc'], last_payload_sha256=env['sha256'],
                     last_success_at=finished.isoformat(), unavailable_since=None,
                     last_source='https://github.com/farham2021/atlas-terminal/blob/'+sha+'/atlas_state.jev.json',
                     market_recheck={'status':'VERIFIED', 'commit':sha})
        return data, state
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError,
            subprocess.SubprocessError) as error:
        public = {'HASH', 'SCHEMA', 'STALE', 'ENVELOPE', 'ROLLBACK', 'CONFLICT',
                  'PREVIOUS_HOUR', 'MARKET_SHAPE', 'REF_OR_CLOCK'}
        code = str(error) if isinstance(error, ValueError) and str(error) in public else 'PIN_READ_FAILED'
        state['market_recheck'] = {'status':'REJECTED', 'code':code}
        # Network failure does not extend the TTL. Corrupt or conflicting proof stops decisions.
        if not isinstance(error, (OSError,subprocess.SubprocessError)) and code not in ('STALE','PREVIOUS_HOUR'):
            return {}, state
        return (original if recent(original.get('ts_utc'), max(clock(),now), 4500) else {}), state


def confirm_hour_rollover(original, telemetry, now, read=checkout_public,
                          clock=lambda: dt.datetime.now(UTC), sleep=time.sleep):
    """Recheck only a proven unchanged previous hour during publisher overlap.

    The collector and JEV can start together. A validated pin can precede the
    actual publication by seconds. Do not dispatch another job, reset the SLA,
    retry integrity failures, extend a candle or reuse any expired derivative.
    """
    hour = boundary(now, '1H')
    cutoff = hour + dt.timedelta(seconds=210)
    data, state = confirm_market(original, telemetry, now, read, clock)
    attempts = []
    for delay in (20, 35):
        check = state.get('market_recheck') or {}
        source = stamp(data.get('ts_utc'))
        before = clock()
        if (check.get('status') != 'UNCHANGED' or not source or source >= hour
                or before < now or before + dt.timedelta(seconds=delay) > cutoff
                or not recent(data['ts_utc'], before, 4500)):
            break
        attempts.append({'commit':check['commit'], 'at':before.isoformat(), 'wait_seconds':delay})
        sleep(delay)
        current = clock()
        if current < before:
            return {}, {**state, 'market_recheck':{'status':'REJECTED', 'code':'REF_OR_CLOCK'}}
        now = current
        data, state = confirm_market(data, state, current, read, clock)
    if attempts:
        state['market_recheck']['previous_hour_reads'] = attempts
    return data, state


def observed_derivatives(market, symbol, kind, now):
    if kind != 'PERPETUAL':
        return {'status':'NOT_APPLICABLE_TO_SPOT'}
    assets = [a for a in market.get('assets',[]) if a.get('symbol')==symbol]
    d = ((market.get('derivatives') or {}).get('symbols') or {}).get(symbol) or {}
    empty = {'status':'UNAVAILABLE','funding_rate_pct':None,'open_interest_usd':None}
    if len(assets)!=1 or d.get('status')!='OK':
        return empty
    a = assets[0]
    if (d.get('source') not in VENUES or d.get('source')!=a.get('derivatives_source')
            or not d.get('instrument') or d['instrument']!=a.get('instrument')):
        return {**empty,'reason':'DERIVATIVE_IDENTITY_MISMATCH'}
    out = {'source':d['source'], 'instrument':d['instrument'],
           'basis':'Independent JEV observations, separate from the candle venue and settlement cash'}
    for key,field,asset_field,at in [('funding','funding_rate_pct','fr_pct','funding_observed_at'),
                                      ('open_interest','open_interest_usd','oi_usd','oi_at')]:
        item = d.get(field)
        valid = (type(item) in (int,float) and math.isfinite(item)
                 and type(a.get(asset_field)) in (int,float) and item==a[asset_field]
                 and (key=='funding' or item>0) and stamp(d.get(at)) is not None
                 and stamp(d[at])==stamp(a.get(at)) and stamp(d[at])<=now)
        status = ('INVALID' if not valid else 'FRESH' if recent(d[at],now,COMPONENT_SLA[key]) else 'STALE')
        out[key+'_status'] = status
        out[field] = item if status=='FRESH' else None
        out[at] = d.get(at) if valid else None
    count = sum(out[key+'_status']=='FRESH' for key in ('funding','open_interest'))
    out['status'] = ('UNAVAILABLE','PARTIAL','AVAILABLE')[count]
    return out
