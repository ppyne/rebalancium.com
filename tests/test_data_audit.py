import copy
from pathlib import Path
import tempfile
import unittest

from scripts import data_audit, market_health as health


class DataAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "health.sqlite3"
        self.start = 1760000400 // 3600 * 3600

    def poll(self, target, delay, values):
        providers = {}
        for name, value in zip(health.PROVIDERS, values):
            providers[name] = dict(state="ready" if value else "unavailable",
                                   prices={a: value for a in health.ASSETS} if value else {},
                                   errors={}, elapsed_ms=1, clock_skew_seconds=0)
        return dict(target=target, observed_at=target+delay, started_at=target+delay-1,
                    providers=providers, max_deviation_bps=50, **health.decide(providers, 50))

    def test_exact_hour_and_latest_state(self):
        t = self.start
        h = health.HOUR
        state = dict(start=t, candles=[[t-h, *["1"]*4]] +
                     [[t+i*h, *["100"]*4] for i in range(5)])
        with health.connect(self.path) as db:
            for poll in (
                self.poll(t-h, 80, ["1"]*3),
                self.poll(t, 90, ["100.0"]*3),
                self.poll(t+h, 90, ["100"]*3),
                self.poll(t+h, 450, [None, None, None]),
                self.poll(t+3*h, 150, ["99", "110", "110"]),
                self.poll(t+4*h, 700, ["100"]*3),
                # A poll after the reader's clock is excluded.
                self.poll(t+4*h, 900, [None, None, None]),
            ):
                health.record(db, poll)
        before = self.path.read_bytes()
        original = copy.deepcopy(state)
        result = data_audit.audit(state, self.path, t+4*h+800)
        self.assertTrue(result["available"], result)
        self.assertEqual(result["hours"], 5)
        self.assertEqual((result["agree"], result["divergent"], result["halted"], result["missing"]), (2,1,1,1))
        self.assertEqual(result["timely_reference_hours"], 3)
        self.assertEqual(result["binance_comparable_hours"], 3)
        self.assertEqual(result["binance_mismatch_hours"], 1)
        self.assertEqual(result["comparison_coverage_pct"], 60)
        self.assertGreater(result["max_deviation_bps"], 50)
        self.assertEqual(result["rows"][0]["status"], "agree")
        self.assertIsNone(result["rows"][0]["timely_at"])
        self.assertEqual(result["rows"][1]["reference"], "bybit")
        self.assertFalse(result["rows"][1]["binance_exact"])
        self.assertEqual(result["rows"][3]["status"], "halted")
        self.assertIsNotNone(result["rows"][3]["timely_at"])
        self.assertEqual(state, original)
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_database_and_window(self):
        t = self.start
        h = health.HOUR
        state = dict(start=t, candles=[[t+i*h,*["100"]*4] for i in range(200)])
        result = data_audit.audit(state, self.path, t+200*h)
        self.assertFalse(result["available"])
        self.assertFalse(self.path.exists())
        with health.connect(self.path):
            pass
        result = data_audit.audit(state, self.path, t+200*h)
        self.assertTrue(result["available"])
        self.assertEqual(result["hours"], 168)
        self.assertEqual(result["missing"], 168)
        self.assertEqual(result["start"], health.stamp(t+32*h))
        self.assertEqual(len(result["rows"]), 12)
        self.assertIsNone(result["max_deviation_bps"])

    def test_revision_and_threshold(self):
        t = self.start
        state = dict(start=t, candles=[[t,*["100"]*4]])
        with health.connect(self.path) as db:
            health.record(db, self.poll(t, 90, ["100", "100", "100"]))
            revised = health.record(db, self.poll(t, 200, ["101", "100", "100"]))
            self.assertEqual(revised["providers"]["binance"]["state"],"revised")
        result = data_audit.audit(state, self.path, t+300)
        self.assertTrue(result["available"])
        self.assertEqual(result["agree"], 1)
        self.assertEqual(result["binance_mismatch_hours"], 1)
        self.assertEqual(result["rows"][0]["reference"],"bybit")
        self.assertEqual(result["rows"][0]["monitor_state"],"fallback")
