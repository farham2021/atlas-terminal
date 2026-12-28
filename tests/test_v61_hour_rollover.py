"""Closed-bar publisher overlap. No sleeping, secrets or network in tests."""
import datetime as dt
import unittest
from atlas.v61.analytics import envelope, stamp
from atlas.v61.market_refresh import confirm_hour_rollover
from test_v61_market_refresh import NOW, SHA, snapshot


class HourBoundary(unittest.TestCase):
    def run_publication(self, delay=40, offset=110, old_age=2300, failure=None):
        start = NOW.replace(minute=0) + dt.timedelta(seconds=offset)
        self.now = start
        self.waits, self.reads = [], []
        original = snapshot()
        original['ts_utc'] = (start-dt.timedelta(seconds=old_age)).isoformat()
        fresh = snapshot()
        fresh['ts_utc'] = start.isoformat()
        def sleep(seconds):
            self.waits.append(seconds)
            self.now += dt.timedelta(seconds=seconds)
        def read(name):
            self.assertEqual(name, 'market')
            self.reads.append(self.now)
            if (self.now-start).total_seconds() < delay:
                return SHA, envelope(original)
            if failure == 'outage':
                raise OSError()
            if failure == 'conflict':
                return 'b'*40, envelope(dict(original, status='OK'))
            if failure == 'rollback':
                return 'b'*40, envelope(dict(original, ts_utc=(stamp(original['ts_utc'])-dt.timedelta(seconds=1)).isoformat()))
            ret = envelope(fresh)
            if failure == 'hash':
                ret['sha256'] = '0'*64
            return 'b'*40, ret
        return confirm_hour_rollover(original, {}, start, read, lambda:self.now, sleep)

    def test_late_producer_on_each_read(self):
        for delay, waits in ((0,[]), (18,[20]), (39,[20,35])):
            with self.subTest(delay=delay):
                data, state = self.run_publication(delay)
                self.assertEqual(self.waits, waits)
                self.assertEqual(len(self.reads), len(waits)+1)
                self.assertEqual(state['market_recheck']['status'], 'VERIFIED')
                self.assertEqual(state['market_recheck']['commit'], 'b'*40)
                self.assertEqual(stamp(data['ts_utc']), self.reads[0])
                self.assertEqual(state['last_payload_at'], data['ts_utc'])
                self.assertEqual(len(state['market_recheck'].get('previous_hour_reads', [])), len(waits))

    def test_no_checks_when_already_current(self):
        self.run_publication(old_age=45)
        self.assertEqual((self.reads,self.waits),([],[]))

    def test_limited_wait_window_and_no_source_clock_renewal(self):
        for offset, waits in ((110,[20,35]), (180,[20]), (210,[]), (1400,[])):
            data,state = self.run_publication(900,offset)
            self.assertEqual(self.waits, waits)
            self.assertEqual(state['market_recheck']['status'],'UNCHANGED')
            self.assertEqual(stamp(data['ts_utc']), self.reads[0]-dt.timedelta(seconds=2300))

    def test_integrity_and_conflicts_stop_immediately(self):
        for failure in ('hash','conflict','rollback'):
            for delay, waits in ((0,[]),(15,[20])):
                data,state = self.run_publication(delay,failure=failure)
                self.assertEqual(data,{})
                self.assertEqual(self.waits,waits)
                self.assertEqual(state['market_recheck']['code'],failure.upper())

    def test_no_timeout_or_outage_loop_and_no_expired_copy(self):
        data,_ = self.run_publication(15,old_age=4490,failure='outage')
        self.assertEqual(data,{})
        self.assertEqual(self.waits,[20])
        data,state = self.run_publication(9999,old_age=4490)
        self.assertFalse(data)
        self.assertEqual(self.waits,[20])
        self.assertEqual(state['market_recheck']['code'],'STALE')
