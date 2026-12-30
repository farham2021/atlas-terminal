import copy
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atlas.v61 import collector, delivery
from atlas.v61.analytics import envelope, gate
from atlas.v61.continuity import check_forward, check_publication, read_parent, service_parent
from atlas.v61.forward import advance
from atlas.v61.service_observations import advance as observe
from test_v61 import N, snapshot


def cycle(previous, at, price=None, enter=False):
    market = snapshot()
    market['ts_utc'] = at.isoformat()
    asset = market['assets'][0]
    if price is not None:
        asset['timeframes']['1h'].update(price=price, closed_at=at.isoformat())
    entries = [gate(asset, market, at)] if enter else []
    payload = dict(schema='ATLAS_V61_V1', generated_at=at.isoformat(), execution_authorized=False,
                   forward=advance(previous.get('forward'), market, entries, at))
    payload['service_observations'] = observe(previous.get('service_observations'), payload, at)
    return payload


def write(path, payload):
    path.write_text(json.dumps(envelope(payload)))


class DurableContinuity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.stage = Path(temp.name)
        self.repo = self.stage / 'publish'
        self.repo.mkdir()
        self.old = self.stage / 'previous.json'
        self.live = self.repo / 'latest.json'
        self.current = self.stage / 'latest.json'
        self.initial = cycle({}, N-dt.timedelta(minutes=1))
        self.entry = cycle(self.initial, N, enter=True)
        self.partial = cycle(self.entry, N+dt.timedelta(hours=1), 121.)
        self.closed = cycle(self.partial, N+dt.timedelta(hours=2), 98.)
        self.now = N+dt.timedelta(hours=3)

    def test_missing_requested_parent_aborts_before_collection(self):
        args = ['collector', '--previous', str(self.old), '--output', str(self.current)]
        with patch('sys.argv', args), patch.object(collector, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'PUBLISH_PARENT_MISSING'):
                collector.main()
            run.assert_not_called()
            self.assertFalse(self.current.exists())

    def test_hash_journal_clock_plane_and_retention(self):
        invalid = envelope(self.entry)
        invalid['payload'] += ' '
        self.old.write_text(json.dumps(invalid))
        with self.assertRaisesRegex(ValueError, 'HASH'):
            read_parent(self.old, self.now)
        for overrides in (dict(execution_authorized=True), dict(retention_days=182),
                          dict(generated_at=self.now.isoformat()), dict(records=None)):
            write(self.old, dict(self.entry, forward={**self.entry['forward'], **overrides}))
            with self.assertRaises(ValueError):
                read_parent(self.old, self.now)
        write(self.old, dict(self.entry, forward=None))
        with self.assertRaisesRegex(ValueError, 'FORWARD_PARENT_INVALID'):
            read_parent(self.old, self.now)

    def test_append_partial_exit_close_and_idempotent_replay(self):
        for prior, candidate in [(self.initial, self.entry), (self.entry, self.partial),
                                 (self.partial, self.closed), (self.closed, self.closed)]:
            write(self.old, prior)
            self.live.write_bytes(self.old.read_bytes())
            self.assertEqual(check_publication(self.old, self.repo, candidate, self.now), prior)
        self.assertEqual(len(self.closed['forward']['records'][0]['fills']), 2)

    def test_rollback_duplicate_backfill_and_same_clock_conflict(self):
        with self.assertRaisesRegex(ValueError, 'FORWARD_ROLLBACK'):
            check_forward(self.partial, self.entry, self.now)
        changed = copy.deepcopy(self.entry)
        record = changed['forward']['records'][0]
        record['entered_at'] = self.initial['generated_at']
        with self.assertRaisesRegex(ValueError, 'FORWARD_BACKFILL'):
            check_forward(self.initial, changed, self.now)
        with self.assertRaisesRegex(ValueError, 'FORWARD_CLOCK_CONFLICT'):
            check_forward(self.entry, changed, self.now)
        changed['forward']['records'].append(dict(record, id='different'))
        with self.assertRaisesRegex(ValueError, 'FORWARD_RECORD_INVALID'):
            check_forward(self.initial, changed, self.now)

    def test_prospective_entry_checks_do_not_rewrite_legacy_evidence(self):
        for changes in (dict(reference_rr_net=1.999), dict(reference_rr_net=True),
                        dict(cost_model={'roundtrip_bps': 0}), dict(entry_checks={'daily_220': False}),
                        dict(entry_reference_at=self.initial['generated_at'])):
            changed = copy.deepcopy(self.entry)
            changed['forward']['records'][0].update(changes)
            with self.assertRaisesRegex(ValueError, 'FORWARD_ENTRY_EVIDENCE'):
                check_forward(self.initial, changed, self.now)
        legacy = copy.deepcopy(self.entry)
        legacy['forward']['records'][0].pop('reference_rr_net')
        later = cycle(legacy, self.now, 105.)
        check_forward(legacy, later, self.now)
        self.assertNotIn('reference_rr_net', later['forward']['records'][0])

    def test_no_rollback_future_or_changed_reference_on_repeated_bar(self):
        for changes in (dict(last_mark_at=N.isoformat()), dict(last_mark_price=90.),
                        dict(last_mark_at=(self.now+dt.timedelta(hours=1)).isoformat())):
            later = cycle(self.partial, self.now)
            later['forward']['records'][0].update(changes)
            with self.assertRaisesRegex(ValueError, 'FORWARD_MARK_ROLLBACK'):
                check_forward(self.partial, later, self.now)

    def test_record_loss_replacement_or_modified_execution_evidence(self):
        for previous, target, reason, change in (
            (self.entry, self.partial, 'RECORD_LOST', lambda rows: rows.clear()),
            (self.entry, self.partial, 'RECORD_REPLACED', lambda rows: rows[0].update(id='other')),
            (self.entry, self.partial, 'ENTRY_CHANGED', lambda rows: rows[0].update(entry=99)),
            (self.entry, self.partial, 'FILL_MISSING', lambda rows: rows[0].update(fills=[])),
            (self.entry, self.partial, 'FILL_CLOCK', lambda rows: rows[0]['fills'][0].update(at=N.isoformat())),
            (self.partial, self.closed, 'FILL_CHANGED', lambda rows: rows[0]['fills'][0].update(price=200)),
            (self.closed, cycle(self.closed, self.now), 'CLOSED_CHANGED', lambda rows: rows[0].update(costs=0)),
        ):
            with self.subTest(reason=reason):
                bad = copy.deepcopy(target)
                change(bad['forward']['records'])
                with self.assertRaisesRegex(ValueError, 'FORWARD_'+reason):
                    check_forward(previous, bad, self.now)

    def test_sidecar_restore_and_reproduction_of_service_history(self):
        previous = dict(self.entry)
        state = previous.pop('service_observations')
        write(self.old, previous)
        self.live.write_bytes(self.old.read_bytes())
        with self.assertRaisesRegex(ValueError, 'SERVICE_PARENT_MISSING'):
            check_publication(self.old, self.repo, self.partial, self.now)
        sidecar = self.repo / 'service-observations.json'
        sidecar.write_text(json.dumps(state))
        check_publication(self.old, self.repo, self.partial, self.now)
        wrong = dict(self.partial, service_observations=observe(None, self.partial, N+dt.timedelta(hours=1)))
        with self.assertRaisesRegex(ValueError, 'SERVICE_TRANSITION_MISMATCH'):
            check_publication(self.old, self.repo, wrong, self.now)
        sidecar.write_text('{')
        self.assertEqual(service_parent(previous, self.repo, self.now)['status'], 'HISTORY_REJECTED')

    def test_concurrent_parent_and_mismatched_sidecar_abort_before_claim_or_send(self):
        moment = dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)
        parent = cycle({}, moment-dt.timedelta(minutes=1))
        candidate = cycle(parent, moment)
        write(self.old, parent)
        write(self.current, candidate)
        args = ['delivery', '--current', str(self.current), '--previous', str(self.old), '--repo', str(self.repo)]
        for actual, reason in [(candidate, 'PUBLISH_PARENT_CHANGED'), (parent, 'SERVICE_SIDECAR_MISMATCH')]:
            write(self.live, actual)
            (self.stage / 'service-observations.json').write_text(json.dumps(parent['service_observations']))
            with patch('sys.argv', args), patch.object(delivery, 'send') as send, patch.object(delivery.subprocess, 'run') as git:
                with self.assertRaisesRegex(ValueError, reason):
                    delivery.main()
                send.assert_not_called()
                git.assert_not_called()
            self.assertFalse((self.repo / 'delivery-claims.json').exists())
            self.assertEqual(read_parent(self.live, moment), actual)
