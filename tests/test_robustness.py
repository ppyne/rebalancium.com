import csv
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import robustness as r


class RobustnessTests(unittest.TestCase):
    def test_scenario_plan(self):
        axes = r.scenarios("axes")
        pairs = r.scenarios("interactions")
        self.assertEqual(len(axes), 24)
        self.assertEqual(len(pairs), 68)
        self.assertEqual(axes, pairs[:len(axes)])
        self.assertEqual(pairs[0].params, r.BASE)
        self.assertEqual(len({s.params for s in pairs}), len(pairs))
        self.assertEqual(len({s.name for s in pairs}), len(pairs))
        for s in pairs:
            count = sum(getattr(s.params, key) != getattr(r.BASE, key) for key in r.PARAM_FIELDS)
            self.assertLessEqual(count, 2)
            self.assertGreater(s.params.risk_on, s.params.risk_off)

    def test_volatility_plan_and_joint_counts(self):
        plan = r.scenarios("volatility")
        self.assertEqual(len(plan),81)
        self.assertEqual(len({s.params for s in plan}),81)
        self.assertEqual(r.scenarios("baseline"),plan[:1])
        self.assertEqual({s.params.capital_scale for s in plan},{.1,1,10,100})
        self.assertEqual({s.params.cash_apy_offset_pp for s in plan},{0,2,4})
        rows = [dict(strategy="sma",scenario=s,asset=a,excess_hold_pp=h,
                     excess_risky_pp=1,excess_cash_pp=c,drawdown_vs_hold_pp=-1)
                for s,a,h,c in [("one","X",1,1),("one","Y",1,-1),
                                ("two","X",1,1),("two","Y",-1,1),
                                ("three","X",1,1),("three","Y",1,1)]]
        report = r.joint_summary(rows)[0]
        self.assertEqual(report["all_beat_hold"],2)
        self.assertEqual(report["all_beat_hold_and_lower_drawdown"],2)
        self.assertEqual(report["all_beat_hold_and_cash_and_lower_drawdown"],1)
        with self.assertRaises(RuntimeError):
            r.joint_summary(rows[:-1])

    def test_summary_counts_and_missing_calmar(self):
        rows = [dict(excess_hold_pp=x, excess_risky_pp=x-1, drawdown_vs_hold_pp=d,
                     return_pct=x, cagr_pct=x, calmar=c, max_drawdown_pct=10+d,
                     fees_usd=1, turnover_usd=3)
                for x, d, c in [(1, -2, 1), (-2, 3, None), (0, -1, 0)]]
        a = r.aggregate(rows)
        self.assertEqual(a["beat_hold_count"], 1)
        self.assertEqual(a["beat_risky_count"], 0)
        self.assertEqual(a["lower_drawdown_count"], 2)
        self.assertEqual(a["beat_hold_and_lower_drawdown_count"], 1)
        self.assertEqual(a["median_calmar"], .5)
        self.assertEqual(a["worst_excess_hold_pp"], -2)

    def test_hourly_validation_and_aliases(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = root / "quotes.csv"
            p.write_text("timestamp,price\n2025-01-01T00:00:00Z,100\n"
                         "2025-01-01T01:00:00Z,101\n2025-01-01T02:00:00Z,100\n"
                         "2025-01-01T04:00:00Z,99\n")
            self.assertEqual(r.validate_assets([f"X={p}"]), {"X": p})
            with self.assertRaises(ValueError):
                r.validate_assets([f"X={p}", f"Y={p}"])
            with self.assertRaises(ValueError):
                r.write_reports(root, {"quotes.csv": [{"x": 1}]}, [p])
            p.write_text("timestamp,price\n2025-01-01T00:00:00Z,100\n"
                         "2025-01-02T00:00:00Z,101\n")
            with self.assertRaises(ValueError):
                r.validate_assets([f"X={p}"])

    def test_end_to_end_and_worker_determinism(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            origin = datetime(2024, 1, 1)
            def stamp(i):
                return (origin + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            for name, scale in (("x", 1), ("y", 2)):
                with (root / f"{name}.csv").open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(7250):
                        f.write(f"{stamp(i)},{scale*(100+i%31)}\n")
            args = [sys.executable, "scripts/robustness.py", "--asset", f"X={root/'x.csv'}",
                    "--asset", f"Y={root/'y.csv'}", "--start", stamp(7201),
                    "--end", stamp(7249), "--profile", "axes"]
            for workers in (1, 4):
                subprocess.run([*args, "--jobs", str(workers), "--output-dir", str(root/str(workers))],
                               check=True, capture_output=True)
            for name in ("detail.csv", "scenarios.csv", "overview.csv", "joint.csv"):
                self.assertEqual((root/"1"/name).read_bytes(), (root/"4"/name).read_bytes())
            with (root/"1"/"detail.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 24*2*9)
            with (root/"1"/"overview.csv").open() as f:
                overview = list(csv.DictReader(f))
            self.assertEqual(len(overview), 3*9)
            combo = next(x for x in overview if x["asset"] == "ALL" and x["strategy"] == "trend_combo")
            self.assertEqual(combo["observations"], "48")
            # Exercise new profile and varying capital/yield on the real binary.
            vol_args = args[:-2] + ["--profile","volatility"]
            subprocess.run([*vol_args,"--jobs","4","--output-dir",str(root/"vol")],
                           check=True,capture_output=True)
            with (root/"vol"/"detail.csv").open() as f:
                vol = list(csv.DictReader(f))
            self.assertEqual(len(vol),81*2*9)
            self.assertEqual({float(x["capital_usd"]) for x in vol},{100,1000,10000,100000})
            self.assertEqual({float(x["cash_apy_pct"]) for x in vol},{0,2,4})
            with (root/"vol"/"overview.csv").open() as f:
                vol_overview = list(csv.DictReader(f))
            self.assertTrue(all(x["capital_usd"]=="mixed" and x["cash_apy_pct"]=="mixed"
                                for x in vol_overview))
            # Failed run does not publish new reports.
            result = subprocess.run([*args, "--end", stamp(7250), "--output-dir", str(root/"failed")],
                                    capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertFalse((root/"failed"/"detail.csv").exists())


if __name__ == "__main__":
    unittest.main()
