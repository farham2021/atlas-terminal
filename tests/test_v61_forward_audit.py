"""CI-only paper references. No network, exchange accounts or historical backfill."""
import copy
import datetime as dt
import unittest

from atlas.v61.acceptance import forward_blockers
from atlas.v61.analytics import gate, stamp
from atlas.v61.continuity import check_forward
from atlas.v61.forward import advance
from atlas.v61.forward_audit import verify_reference
from test_v61 import N, asset, snapshot
from test_v61_continuity import cycle


class ReferenceReplay(unittest.TestCase):
    def setUp(self):
        self.start = cycle({}, N-dt.timedelta(minutes=2))
        self.entry = cycle(self.start, N, enter=True)
        self.next = N+dt.timedelta(hours=1)
        self.end = N+dt.timedelta(hours=2)
        self.partial = cycle(self.entry, self.next, 121.)
        self.closed = cycle(self.partial, self.end, 98.)

    def test_replay_is_read_only_for_partial_full_stop_target_and_stale(self):
        for payload in (self.entry, self.partial, self.closed, cycle(self.entry, self.next, 90.),
                        cycle(self.entry, self.next, 140.), cycle(self.partial, self.end, 135.),
                        cycle(self.partial, self.end), cycle(self.partial, self.next, 121.)):
            before = copy.deepcopy(payload)
            verify_reference(payload['forward']['records'][0], stamp(payload['generated_at']))
            self.assertNotIn('FORWARD_EVIDENCE_INVALID', forward_blockers(payload))
            self.assertEqual(payload, before)

    def test_short_exit_and_partial_move_to_break_even(self):
        a = asset()
        a.update(side='SHORT', sl=110., tp1=80., tp2=65.)
        market = snapshot(a)
        state = advance(None, market, [gate(a, market, N)], N)
        for at, price in ((self.next, 79.), (self.end, 101.)):
            market['ts_utc'] = at.isoformat()
            a['timeframes']['1h'].update(price=price, closed_at=at.isoformat())
            state = advance(state, market, [], at)
            verify_reference(state['records'][0], at)
        self.assertEqual([x['reason'] for x in state['records'][0]['fills']],
                         ['TP1_REFERENCE', 'SL_REFERENCE'])

    def test_price_change_cannot_hide_behind_unchanged_aggregate_totals(self):
        for change in (dict(price=122.), dict(qty=True), dict(at=N.isoformat()),
                       dict(at=(self.next+dt.timedelta(seconds=1)).isoformat()),
                       dict(net_scenario_pnl=0), dict(cost_scenario=0), dict(method='LIVE'),
                       dict(reason='TP2_REFERENCE'), dict(price=float('nan'))):
            with self.subTest(change=change):
                bad = copy.deepcopy(self.closed)
                bad['forward']['records'][0]['fills'][0].update(change)
                self.assertIn('FORWARD_EVIDENCE_INVALID', forward_blockers(bad))

    def test_hourly_evidence_must_match_price_at_close_not_just_range(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from atlas.v61.replay_audit import collect, reproduce
        from test_v61_replay_audit import reader

        payload = self.closed
        journal = payload['forward']
        record = journal['records'][0]
        record['entry_evidence']['instrument'] = 'ETH-USDT-SWAP'
        code = 'FORWARD_CLOSE_EVIDENCE_UNVERIFIED'
        self.assertIn(code, forward_blockers(payload))
        end = self.end

        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return end

        def frozen(close):
            bars = [[int(N.timestamp()*1000), 100., 124., 99., close],
                    [int(self.next.timestamp()*1000), 121., 123., 95., 98.]]
            with patch('atlas.v61.replay_audit.dt', SimpleNamespace(datetime=Clock, timezone=dt.timezone)):
                bundle = collect(journal, {}, {}, end, reader(bars))
            reproduce(bundle, record['id'])
            return bundle

        good = frozen(121.)
        payload['replay_audit'] = good
        before = copy.deepcopy(payload)
        self.assertNotIn(code, forward_blockers(payload))
        self.assertEqual(payload, before)
        # Both archives are internally reproducible and contain the price in
        # the high-low range. Only one has the recorded close.
        payload['replay_audit'] = frozen(122.)
        self.assertIn(code, forward_blockers(payload))
        for change in (dict(execution_authorized=True), dict(original_journal_mutated=True),
                       dict(generated_at=(end+dt.timedelta(seconds=1)).isoformat())):
            payload['replay_audit'] = {**good, **change}
            self.assertIn(code, forward_blockers(payload))
        for field, value in (('timeframe', '4H'), ('provider_url', ''), ('bars', [])):
            payload['replay_audit'] = copy.deepcopy(good)
            next(iter(payload['replay_audit']['inputs'].values()))[field] = value
            self.assertIn(code, forward_blockers(payload))

    def test_bind_current_exit_uses_only_predecision_archives(self):
        from atlas.v61 import replay_audit
        from atlas.v61.forward_audit import verify_hourly_closes
        from test_v61_replay_audit import reader
        from unittest.mock import patch, Mock
        from types import SimpleNamespace

        bars = [[int(N.timestamp()*1000), 100., 124., 99., 121.],
                [int(self.next.timestamp()*1000), 121., 123., 95., 98.]]
        for i, (prior, current, decision) in enumerate((
                (self.entry, self.partial, self.next), (self.partial, self.closed, self.end))):
            previous = copy.deepcopy(prior['forward'])
            journal = copy.deepcopy(current['forward'])
            for state in (previous, journal):
                state['records'][0]['entry_evidence']['instrument'] = 'ETH-USDT-SWAP'
            read = Mock(side_effect=reader(bars[:i+1]))
            published = decision + dt.timedelta(seconds=3)
            class Clock(dt.datetime):
                current = decision
                @classmethod
                def now(cls, tz=None):
                    return cls.current

            clock = SimpleNamespace(datetime=Clock, timezone=dt.timezone)
            with patch.object(replay_audit, 'dt', clock):
                frozen = replay_audit.collect(previous, {}, {}, decision, read)
                before = copy.deepcopy((frozen, journal))
                Clock.current = published
                updated = replay_audit.bind_journal(frozen, journal, {}, decision)
            self.assertEqual((frozen, journal), before)
            self.assertEqual(updated['inputs'], frozen['inputs'])
            self.assertEqual(updated['requests_used'], read.call_count)
            self.assertEqual(updated['generated_at'], published.isoformat())
            self.assertEqual(updated['inputs_collected_at'], decision.isoformat())
            self.assertEqual(updated['journal_observed_at'], journal['generated_at'])
            with self.assertRaises(ValueError):
                verify_hourly_closes(journal['records'], frozen, decision)
            verify_hourly_closes(journal['records'], updated, decision, published)
            for change in (dict(inputs_collected_at=published.isoformat()), dict(as_of=published.isoformat()),
                           dict(journal_observed_at=published.isoformat()),
                           dict(generated_at=(published+dt.timedelta(seconds=1)).isoformat())):
                with self.assertRaises(ValueError):
                    verify_hourly_closes(journal['records'], {**updated, **change}, decision, published)
            for receipt in (published, decision-dt.timedelta(seconds=1)):
                altered = copy.deepcopy(updated)
                next(iter(altered['inputs'].values()))['received_at'] = receipt.isoformat()
                with self.assertRaises(ValueError):
                    verify_hourly_closes(journal['records'], altered, decision, published)
            with patch.object(replay_audit, 'fetch_history', side_effect=AssertionError('second fetch')):
                missing = replay_audit.bind_journal({**frozen, 'inputs': {}}, journal, {}, decision)
            self.assertEqual(missing['results'][journal['records'][0]['id']]['status'], 'UNAVAILABLE')

    def test_publication_rejects_coordinated_false_cash_and_unobserved_exits(self):
        for change in (dict(costs=0.), dict(realized_pnl=0.), dict(tp1_taken=False),
                       dict(sl=90.), dict(remaining_qty=0.), dict(unrealized_pnl=True),
                       dict(status='CLOSED'), dict(exit=121.)):
            bad = copy.deepcopy(self.partial)
            bad['forward']['records'][0].update(change)
            with self.assertRaises(ValueError):
                check_forward(self.entry, bad, self.next)
        bad = copy.deepcopy(self.partial)
        row = bad['forward']['records'][0]
        row['fills'][0].update(cost_scenario=0., net_scenario_pnl=1.)
        row.update(costs=0., realized_pnl=1.)
        with self.assertRaisesRegex(ValueError, 'FORWARD_FILL_REPLAY'):
            check_forward(self.entry, bad, self.next)
        for change in (dict(exit=99.), dict(closed_at=self.next.isoformat()), dict(exit_reason='TP2_REFERENCE')):
            bad = copy.deepcopy(self.closed)
            bad['forward']['records'][0].update(change)
            with self.assertRaisesRegex(ValueError, 'FORWARD_EXIT_REPLAY'):
                check_forward(self.partial, bad, self.end)

    def test_passing_flag_cannot_override_real_entry_or_mark(self):
        for change in (dict(tp1=110., tp2=120.), dict(reference_rr_net=1000.),
                       dict(qty=True), dict(side='BUY')):
            bad = copy.deepcopy(self.entry)
            bad['forward']['records'][0].update(change)
            with self.assertRaisesRegex(ValueError, 'FORWARD_REFERENCE'):
                check_forward(self.start, bad, N)
        marked = cycle(self.entry, self.next, 105.)
        marked['forward']['records'][0].update(last_mark_price=140., unrealized_pnl=None)
        with self.assertRaisesRegex(ValueError, 'FORWARD_MARK_REPLAY'):
            check_forward(self.entry, marked, self.next)
        stale = cycle(self.partial, self.end)
        stale['forward']['records'][0]['unrealized_pnl'] = self.partial['forward']['records'][0]['unrealized_pnl']
        with self.assertRaisesRegex(ValueError, 'FORWARD_UNREALIZED_REPLAY'):
            check_forward(self.partial, stale, self.end)
