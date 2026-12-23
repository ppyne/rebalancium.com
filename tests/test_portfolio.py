import csv
from datetime import datetime, timedelta
import io
import math
from pathlib import Path
import subprocess
import tempfile
import unittest


def run(*args):
    return subprocess.check_output(["./rebalancium", "portfolio", *map(str, args)],
                                   text=True, stderr=subprocess.DEVNULL)


def rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = self.root/"a.csv", self.root/"b.csv"
        self.equity, self.trades, self.corr = [self.root/name for name in
                                             ("equity.csv", "trades.csv", "corr.csv")]
        self.args = ["--asset", f"A={self.a}", "--asset", f"B={self.b}",
                     "--lookback", "2", "--momentum", "2", "--vol-window", "2",
                     "--step", "1", "--start", "2025-01-04", "--band", "5",
                     "--equity", self.equity, "--trades", self.trades,
                     "--correlations", self.corr]

    def write(self, file, prices, omit=()):
        with file.open("w") as f:
            f.write("timestamp,price\n")
            for i, price in enumerate(prices):
                if i not in omit:
                    f.write(f"{(datetime(2025,1,1)+timedelta(days=i)):%Y-%m-%d},{price}\n")

    def read_summary(self, text):
        return {r["strategy"]:r for r in csv.DictReader(io.StringIO(text))}

    def test_exit_and_confirmed_reentry(self):
        prices = [130,120,110,100,90,100,110,120,130,140]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        result = self.read_summary(run(*self.args,"--target-vol","1000"))
        eq = rows(self.equity)
        self.assertEqual(len(eq),7)
        self.assertEqual(eq[0]["timestamp"],"2025-01-04")
        self.assertEqual(float(eq[1]["cash_exit_risky_pct"]),0)
        self.assertEqual(float(eq[1]["breadth_exit_risky_pct"]),0)
        self.assertEqual(eq[1]["signal_timestamp"],"2025-01-04")
        # Jan 7 signal is not yet a two-interval momentum uptrend.
        self.assertEqual(float(eq[3]["breadth_exit_risky_pct"]),0)
        self.assertGreater(float(eq[4]["cash_exit_risky_pct"]),0)
        self.assertEqual(float(eq[4]["breadth_exit_risky_pct"]),0)
        self.assertGreater(float(eq[5]["breadth_exit_risky_pct"]),0)
        self.assertEqual(result["breadth_exit"]["full_cash_exits"],"1")
        self.assertEqual(result["breadth_exit"]["full_cash_entries"],"1")
        self.assertAlmostEqual(float(result["breadth_exit"]["full_cash_time_pct"]),400/6,places=7)
        self.assertEqual(float(result["cash"]["full_cash_time_pct"]),100)
        self.assertEqual(float(result["cash"]["final_usd"]),1000)

    def test_shared_cash_and_fees_reconcile(self):
        self.write(self.a,[100,110,120,130,50,60,90,110,140])
        self.write(self.b,[100,105,95,120,130,90,100,105,115])
        stats=self.read_summary(run(*self.args))
        events=rows(self.trades)
        curve=rows(self.equity)
        for name, result in stats.items():
            journal=[r for r in events if r["strategy"]==name]
            self.assertEqual(len(journal),int(result["trades"]))
            self.assertAlmostEqual(sum(float(r["fee"]) for r in journal),float(result["fees_usd"]),places=8)
            self.assertAlmostEqual(float(curve[-1][name+"_nav"]),float(result["final_usd"]),places=8)
            for e in journal:
                self.assertGreaterEqual(float(e["cash_after"]),0)
                self.assertAlmostEqual(float(e["nav_before"])-float(e["nav_after"]),float(e["fee"]),places=8)
                self.assertAlmostEqual(float(e["fee"]),float(e["notional"])*.001+.1,places=8)
            for r in curve:
                self.assertGreaterEqual(float(r[name+"_cash"]),0)
                total=float(r[name+"_A_weight_pct"])+float(r[name+"_B_weight_pct"])
                self.assertAlmostEqual(total,float(r[name+"_risky_pct"]),places=8)
                self.assertAlmostEqual(float(r[name+"_cash"])/float(r[name+"_nav"])*100+total,100,places=7)
        self.assertAlmostEqual(float(stats["buy_hold"]["final_usd"]),450+275*140/130+275*115/120,places=8)
        self.assertAlmostEqual(float(stats["risky_asset"]["final_usd"]),500*140/130+500*115/120,places=8)
        # Input asset order must not affect execution.
        reordered=self.args[2:4]+self.args[:2]+self.args[4:]
        self.assertEqual(stats,self.read_summary(run(*reordered)))

    def test_breadth_gate_requires_market_participation(self):
        self.write(self.a,[100,110,120,130,140,150,160])
        self.write(self.b,[160,150,140,130,120,110,100])
        stats=self.read_summary(run(*self.args,"--target-vol","1000","--min-breadth","75"))
        eq=rows(self.equity)
        self.assertEqual(float(eq[1]["bullish_breadth_pct"]),50)
        self.assertEqual(float(eq[1]["cash_exit_target_risky_pct"]),40)
        self.assertEqual(float(eq[1]["breadth_exit_target_risky_pct"]),0)
        self.assertGreater(float(eq[1]["cash_exit_risky_pct"]),0)
        self.assertEqual(float(eq[1]["breadth_exit_risky_pct"]),0)
        self.assertEqual(stats["breadth_exit"]["full_cash_exits"],"1")
        self.assertEqual(stats["breadth_exit"]["full_cash_entries"],"0")
        for r in eq:
            self.assertNotIn(None,r)  # every row matches header width
            self.assertTrue(all(v is not None for v in r.values()))

    def test_adaptive_partial_and_confirmed_increases(self):
        # Both falling, then only A rising, then both rising, then both falling.
        self.write(self.a,[130,120,110,100,90,100,110,120,130,140,130,120,110])
        self.write(self.b,[260,250,240,230,220,210,200,210,220,230,240,210,200])
        stats=self.read_summary(run(*self.args,"--target-vol","1000"))
        eq=rows(self.equity)[1:]
        regime=[r["adaptive_regime"] for r in eq]
        self.assertEqual(regime,["cash","cash","cash","cash","risk_off",
                                 "risk_off","risk_on","risk_off","cash"])
        for r in eq:
            target={"cash":0,"risk_off":20,"risk_on":80}[r["adaptive_regime"]]
            self.assertAlmostEqual(float(r["adaptive_band_target_risky_pct"]),target)
            self.assertAlmostEqual(float(r["adaptive_vol_target_risky_pct"]),target)
            self.assertAlmostEqual(float(r["gated_band_target_risky_pct"]),
                                   80 if r["breadth_gate_open"]=="1" else 0)
        self.assertEqual(stats["adaptive_band"]["full_cash_exits"],"2")
        self.assertEqual(stats["adaptive_band"]["full_cash_entries"],"1")
        for direction in ("up","down"):
            k=direction+"_capture_pct"
            self.assertAlmostEqual(float(stats["cash"][k]),0)
            self.assertAlmostEqual(float(stats["risky_asset"][k]),100)
            market=[float(r["risky_asset_nav"]) for r in rows(self.equity)]
            for name in stats:
                nav=[float(r[name+"_nav"]) for r in rows(self.equity)]
                ids=[i for i in range(1,len(nav)) if
                     (market[i]>market[i-1] if direction=="up" else market[i]<market[i-1])]
                expected=100*sum(math.log(nav[i]/nav[i-1]) for i in ids)/sum(
                    math.log(market[i]/market[i-1]) for i in ids)
                self.assertAlmostEqual(float(stats[name][k]),expected,places=7)

    def test_upper_threshold_validation_and_flat_capture(self):
        self.write(self.a,[100]*8)
        self.write(self.b,[200]*8)
        stats=self.read_summary(run(*self.args))
        for r in stats.values():
            self.assertEqual(r["up_capture_pct"],"")
            self.assertEqual(r["down_capture_pct"],"")
        bad=subprocess.run(["./rebalancium","portfolio",*map(str,self.args),
                            "--min-breadth","75","--risk-on-breadth","50"],
                           capture_output=True)
        self.assertEqual(bad.returncode,2)

    def test_covariance_cap_and_causality(self):
        prices=[100,110,105,130,100,140,110,150]
        self.write(self.a,prices)
        self.write(self.b,[3*p for p in prices])
        run(*self.args,"--target-vol","12")
        old=rows(self.equity)
        corr=rows(self.corr)
        pair=[r for r in corr if r["asset_a"]=="A" and r["asset_b"]=="B"]
        self.assertTrue(pair)
        for r in pair:
            self.assertAlmostEqual(float(r["correlation"]),1,places=9)
        for r in old[1:]:
            for n in ("trend_vol","cash_exit","breadth_exit","adaptive_vol"):
                self.assertLessEqual(float(r[n+"_forecast_vol_pct"]),12+1e-8)
        self.write(self.a,prices[:-1]+[999])
        run(*self.args,"--target-vol","12")
        self.assertEqual(rows(self.equity)[:-1],old[:-1])

    def test_missing_closes_and_blocked_exit(self):
        prices=[140,130,120,110,100,90,80,70]
        self.write(self.a,prices)
        self.write(self.b,prices,omit=(4,))
        stats=self.read_summary(run(*self.args,"--min-trade","100000"))
        self.assertEqual(len(rows(self.equity)),4)
        self.assertEqual(stats["cash_exit"]["full_cash_exits"],"0")
        self.assertEqual(float(stats["cash_exit"]["full_cash_time_pct"]),0)
        self.assertGreater(int(stats["cash_exit"]["rejected_legs"]),0)
        result=subprocess.run(["./rebalancium","portfolio",*map(str,self.args),
                               "--end","2025-01-05"],capture_output=True)
        self.assertEqual(result.returncode,2)
        result=subprocess.run(["./rebalancium","portfolio",*map(str,self.args),
                               "--output",str(self.a)],capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertTrue(self.a.read_text().startswith("timestamp,price"))

    def test_cash_yield_actual_time(self):
        prices=[100,100,100,100,100,100,100]
        self.write(self.a,prices)
        self.write(self.b,prices,omit=(4,))
        stats=self.read_summary(run(*self.args,"--cash-apy","4"))
        self.assertAlmostEqual(float(stats["cash"]["final_usd"]),1000*1.04**(3/365.25),places=8)
        self.assertEqual(float(stats["cash"]["mean_risky_weight_pct"]),0)


if __name__=="__main__":
    unittest.main()
