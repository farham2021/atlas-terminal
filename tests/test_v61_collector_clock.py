"""Offline collector boundary checks. No fixture is published."""
import datetime as dt
import io
import json
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from atlas.v61 import collector


class CollectorClock(unittest.TestCase):
    def collect(self):
        before = dt.datetime(2027, 1, 1, 11, 59, 59, tzinfo=dt.timezone.utc)
        after = before + dt.timedelta(seconds=2)
        clock = SimpleNamespace(datetime=SimpleNamespace(now=lambda tz: before))
        quote = dict(id='fixture', symbol='test', market_cap_rank=1, current_price=1,
                     last_updated=(before - dt.timedelta(hours=1)).isoformat())

        def calendar(*args):
            clock.datetime.now = lambda tz: after
            return {'events': []}

        with ExitStack() as stack:
            mock = stack.enter_context
            mock(patch.object(collector, 'dt', clock))
            request = mock(patch('urllib.request.urlopen', side_effect=AssertionError('network')))
            mock(patch('atlas_news_agent.run', return_value={'generated_at': before.isoformat()}))
            mock(patch('atlas.v61.news.translate_events', return_value=([], {})))
            mock(patch.object(collector.radar_refresh, 'recheck', return_value=({}, {})))
            mock(patch.object(collector, 'acquire', return_value=({}, {})))
            mock(patch.object(collector, 'get', return_value=[]))
            mock(patch.object(collector, 'cg_market_rows', return_value=[quote]))
            mock(patch.object(collector, 'collect_eligibility', return_value={}))
            mock(patch.object(collector, 'recover_fx', return_value=({'rows': []}, {})))
            mock(patch.object(collector, 'confirm_hour_rollover', return_value=({}, {})))
            request_calendar = mock(patch.object(collector, 'economic_events', side_effect=calendar))
            funding = mock(patch.object(collector, 'collect_funding', wraps=collector.collect_funding))
            snapshot = collector.run(before, selection=['!'])
            funding.assert_called_once()
            self.assertIs(funding.call_args.args[0], snapshot['forward'])
            self.assertEqual(funding.call_args.args[3].isoformat(), snapshot['forward']['generated_at'])
            request.assert_not_called()
            request_calendar.assert_called_once()
            return snapshot, after

    def test_calendar_delay_crosses_quote_and_bar_boundaries(self):
        snapshot, after = self.collect()
        self.assertEqual(snapshot['generated_at'], after.isoformat())
        latest = snapshot['service_observations']['latest']
        self.assertEqual(latest['observed_at'], after.isoformat())
        self.assertEqual(latest['collector_duration_seconds'], 2)
        self.assertEqual(snapshot['fast_radar']['expected_close'], after.replace(second=0).isoformat())
        self.assertEqual(snapshot['universe']['global_top50'][0]['price_status'], 'STALE')
        self.assertEqual(snapshot['fx_recovery']['publication_evaluated_at'], after.isoformat())
        self.assertEqual(snapshot['economic_calendar'], {'events': []})

    def test_process_usage_is_separate_from_published_evidence(self):
        snapshot, _ = self.collect()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'latest.json'
            report = io.StringIO()
            with patch('sys.argv', ['collector', '--output', str(output)]), redirect_stdout(report), \
                    patch.object(collector, 'run', return_value=snapshot):
                collector.main()
            self.assertEqual(json.loads(output.read_text()), collector.envelope(snapshot))
            usage = json.loads(report.getvalue())['collector_usage']
            self.assertEqual(usage['scope'], 'BEFORE_DELIVERY')
            self.assertEqual(usage['envelope_bytes'], output.stat().st_size)
            self.assertEqual(usage['service_bytes'], output.with_name('service-observations.json').stat().st_size)
            for field in ('wall_ms', 'cpu_ms'):
                self.assertGreaterEqual(usage[field], 0)
            self.assertNotIn(directory, report.getvalue())
