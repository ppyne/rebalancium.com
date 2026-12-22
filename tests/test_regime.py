import csv
import math
import pathlib
import subprocess
import tempfile
import unittest


def run(*args):
    return subprocess.check_output(["./rebalancium", "regime", *map(str, args)],
                                   text=True, stderr=subprocess.DEVNULL)


def rows(path):
    with open(path) as stream:
        return list(csv.DictReader(stream))


class RegimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.data = self.root / "quotes.csv"
        self.equity = self.root / "equity.csv"
        self.journal = self.root / "trades.csv"
        self.args = ["--lookback", "2", "--momentum", "2", "--vol-window", "2",
                     "--step", "1", "--risk-on", "80", "--risk-off", "20",
                     "--start", "2025-01-04", "--equity", self.equity,
                     "--trades", self.journal]

    def prices(self, values):
        self.data.write_text("timestamp,price\n" + "".join(
            f"2025-01-{i+1:02d},{p}\n" for i, p in enumerate(values)))

    def test_signal_lag_and_future_isolation(self):
        self.prices([100, 110, 120, 130, 50, 55, 60])
        run(self.data, *self.args)
        curve = rows(self.equity)
        self.assertEqual(curve[1]["signal_timestamp"], "2025-01-04")
        self.assertEqual(float(curve[1]["sma"]), 125)
        self.assertEqual(float(curve[1]["sma_target_pct"]), 80)
        self.assertEqual(float(curve[1]["momentum_target_pct"]), 80)
        self.assertEqual(float(curve[2]["sma_target_pct"]), 20)
        self.assertEqual(float(curve[2]["momentum_target_pct"]), 20)
        self.prices([100, 110, 120, 130, 50, 55, 999])
        run(self.data, *self.args)
        self.assertEqual(rows(self.equity)[:-1], curve[:-1])

    def test_volatility_and_unchanged_target(self):
        self.prices([100, 110, 120, 130, 140, 150, 160])
        run(self.data, *self.args)
        curve = rows(self.equity)
        expected = math.sqrt((math.log(120/110)**2 + math.log(130/120)**2)
                             * 365.25 / 2)
        self.assertAlmostEqual(float(curve[1]["volatility_pct"]), 100*expected, places=8)
        self.assertAlmostEqual(float(curve[1]["trend_vol_target_pct"]),
                               100*min(.8, .30/expected), places=8)
        # An unchanged directional signal does not reset weight drift.
        events = [r for r in rows(self.journal) if r["strategy"] == "sma"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["timestamp"], "2025-01-05")

    def test_accounting_and_calmar(self):
        self.prices([100, 110, 120, 130, 50, 55, 60])
        summary = {r["strategy"]: r for r in csv.DictReader(
            run(self.data, *self.args).splitlines())}
        events, curve = rows(self.journal), rows(self.equity)
        self.assertEqual(len(summary), 9)
        self.assertAlmostEqual(float(summary["buy_hold"]["final_usd"]), 450+550*60/130)
        self.assertAlmostEqual(float(summary["cash"]["final_usd"]), 1000)
        self.assertEqual(summary["cash"]["calmar"], "")
        for name, stats in summary.items():
            trades = [r for r in events if r["strategy"] == name]
            self.assertEqual(len(trades), int(stats["trades"]))
            self.assertAlmostEqual(sum(float(r["fee"]) for r in trades),
                                   float(stats["fees_usd"]), places=8)
            self.assertAlmostEqual(float(curve[-1][name+"_nav"]), float(stats["final_usd"]), places=8)
            for trade in trades:
                self.assertAlmostEqual(float(trade["nav_before"])-float(trade["nav_after"]),
                                       float(trade["fee"]), places=8)
                self.assertAlmostEqual(float(trade["weight_after_pct"]),
                                       float(trade["target_weight_pct"]), places=8)
            dd=float(stats["max_drawdown_pct"])
            if dd:
                self.assertAlmostEqual(float(stats["calmar"]),float(stats["cagr_pct"])/dd,places=7)

    def test_filters_and_full_exposure(self):
        self.prices([100, 110, 120, 130, 50, 55, 60])
        result = run(self.data, *self.args, "--min-trade", "10000")
        self.assertTrue(all(r["trades"] == "0" for r in csv.DictReader(result.splitlines())))
        run(self.data, *self.args, "--risk-on", "100", "--risk-off", "0")
        events = [r for r in rows(self.journal) if r["strategy"] == "sma"]
        self.assertEqual([float(r["weight_after_pct"]) for r in events], [100, 0, 100])

    def test_invalid_period_and_output_collision(self):
        self.prices([100, 110, 120, 130, 50, 55, 60])
        for extra in (["--start", "2025-01-03"], ["--end", "2025-01-08"],
                      ["--output", str(self.data)]):
            result = subprocess.run(["./rebalancium", "regime", str(self.data),
                                     *map(str, self.args), *extra], capture_output=True)
            self.assertEqual(result.returncode, 2)
        self.assertTrue(self.data.read_text().startswith("timestamp,price"))


if __name__ == "__main__":
    unittest.main()
