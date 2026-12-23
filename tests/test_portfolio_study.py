import csv
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.portfolio_study import scenarios, windows, STRATEGIES, CONTROLLER_STRATEGIES, OBSERVATORY_STRATEGIES


class PortfolioStudyTests(unittest.TestCase):
    def test_scenario_plan(self):
        for profile, count in (("baseline", 1), ("axes", 17), ("interactions", 35), ("controller-baseline", 1), ("controllers", 35), ("observatory", 14)):
            plan = scenarios(profile)
            self.assertEqual(len(plan), count)
            self.assertEqual(len({p for _, p in plan}), count)
            self.assertEqual(len({n for n, _ in plan}), count)
            self.assertTrue(all(p.min_breadth <= p.risk_on_breadth for _, p in plan))
        self.assertTrue(all(p.exit_breadth < p.entry_breadth
                            for _,p in scenarios("controllers")))
        with self.assertRaises(ValueError):
            windows(["a=start,end", "b=start,end"])

    def test_reports_and_parallel_determinism(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = datetime(2025, 1, 1)
            def date(i):
                return (origin + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            assets = []
            for j, name in enumerate(("A", "B")):
                path = root / (name + ".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(4900):
                        f.write(f"{date(i)},{100+i*.01+(i%17)*(j+1)}\n")
                assets.extend(("--asset", f"{name}={path}"))
            cmd = ["python3", "scripts/portfolio_study.py", *assets,
                   "--window", f"first={date(4801)},{date(4849)}",
                   "--window", f"second={date(4849)},{date(4899)}",
                   "--profile", "baseline"]
            for workers in (1, 4):
                completed = subprocess.run(cmd + ["--jobs",str(workers),
                    "--output-dir", str(root / str(workers))], text=True, capture_output=True)
                self.assertEqual(completed.returncode, 0, completed.stderr)
            for name in ("detail.csv", "windows.csv", "scenarios.csv"):
                self.assertEqual((root/"1"/name).read_bytes(), (root/"4"/name).read_bytes())
            with (root/"1"/"detail.csv").open() as f:
                detail = list(csv.DictReader(f))
            self.assertEqual(len(detail), 20)
            self.assertEqual(tuple(r["strategy"] for r in detail[:10]), STRATEGIES)
            for r in detail:
                if r["strategy"] == "buy_hold":
                    self.assertEqual(float(r["excess_hold_pp"]), 0)
                if r["strategy"] == "cash":
                    self.assertEqual(float(r["return_pct"]), 0)
            with (root/"1"/"scenarios.csv").open() as f:
                summary = list(csv.DictReader(f))
            self.assertEqual(len(summary), 10)
            self.assertTrue(all(r["observations"] == "2" for r in summary))
            hold = next(r for r in summary if r["strategy"] == "buy_hold")
            self.assertEqual(hold["beat_hold_count"], "0")
            cmd[-1]="controller-baseline"
            for workers in (1, 4):
                completed = subprocess.run(cmd + ["--jobs",str(workers),
                    "--output-dir", str(root / ("controller"+str(workers)))],
                    text=True, capture_output=True)
                self.assertEqual(completed.returncode, 0, completed.stderr)
            for name in ("detail.csv", "windows.csv", "scenarios.csv"):
                self.assertEqual((root/"controller1"/name).read_bytes(),
                                 (root/"controller4"/name).read_bytes())
            with (root/"controller1"/"detail.csv").open() as f:
                detail=list(csv.DictReader(f))
            self.assertEqual(len(detail),28)
            self.assertEqual(tuple(r["strategy"] for r in detail[:14]),CONTROLLER_STRATEGIES)
            self.assertTrue(all(r["entry_confirm"]=="5" for r in detail))
            with (root/"controller1"/"scenarios.csv").open() as f:
                summary=list(csv.DictReader(f))
            self.assertEqual(len(summary),14)
            self.assertTrue(all(r["entry_breadth"]=="75" for r in summary))
            observer=root/"C.csv"
            with observer.open("w") as f:
                f.write("timestamp,price\n")
                for i in range(4900):
                    f.write(f"{date(i)},{100+i*.01+(i%13)*3}\n")
            cmd[-1]="observatory"
            cmd.extend(["--observe",f"C={observer}"])
            for workers in (1,4):
                completed=subprocess.run(cmd+["--jobs",str(workers),"--output-dir",
                    str(root/("obs"+str(workers)))],text=True,capture_output=True)
                self.assertEqual(completed.returncode,0,completed.stderr)
            for name in ("detail.csv","windows.csv","scenarios.csv","paired.csv","matched.csv"):
                self.assertEqual((root/"obs1"/name).read_bytes(),(root/"obs4"/name).read_bytes())
            with (root/"obs1"/"detail.csv").open() as f:
                detail=list(csv.DictReader(f))
            self.assertEqual(len(detail),14*2*22)
            self.assertEqual(tuple(r["strategy"] for r in detail[:22]),OBSERVATORY_STRATEGIES)
            self.assertTrue(all(r["signal_assets"]==("3" if r["signal_universe"]=="all" else "2")
                                for r in detail))
            with (root/"obs1"/"paired.csv").open() as f:
                pairs=list(csv.DictReader(f))
            self.assertEqual(len(pairs),7*2*22)
            self.assertTrue(all(float(r["delta_return_pp"])==0 for r in pairs
                                if r["strategy"].startswith(("hold_","band_"))))
            with (root/"obs1"/"matched.csv").open() as f:
                matched=list(csv.DictReader(f))
            self.assertEqual(len(matched),14*2*4*2)
            self.assertTrue(all((r["benchmark"]=="cash" or r["benchmark"].startswith(("hold_","band_"))) for r in matched))




if __name__ == "__main__":
    unittest.main()
