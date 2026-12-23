import csv
from datetime import datetime, timedelta
import io
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.signal_quality import passive_metrics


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

    def test_capital_protection_is_causal_and_optional(self):
        prices=[100,110,120,130,140,150,160,50,51,52,53,54,55,56,57,58]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        flags=["--controllers","1","--entry-confirm","1","--target-vol","1000",
               "--strong-vol","1000","--fee-bps","0","--fixed-fee","0"]
        baseline=self.read_summary(run(*self.args,*flags))
        stats=self.read_summary(run(*self.args,*flags,"--protection","1"))
        eq=rows(self.equity)
        self.assertEqual(baseline["hysteresis_vol"],stats["hysteresis_vol"])
        self.assertAlmostEqual(float(eq[1]["capital_floor_target_risky_pct"]),30)
        self.assertAlmostEqual(float(eq[1]["trailing_floor_target_risky_pct"]),30)
        self.assertAlmostEqual(float(eq[1]["drawdown_control_target_risky_pct"]),80)
        self.assertAlmostEqual(float(eq[1]["recovery_control_target_risky_pct"]),5)
        self.assertEqual(int(stats["periodic_20"]["trades"]),0)
        # Change only the execution close: previous close targets cannot change.
        old=eq[1]["capital_floor_target_risky_pct"]
        prices[4]=70
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        run(*self.args,*flags,"--protection","1")
        self.assertEqual(rows(self.equity)[1]["capital_floor_target_risky_pct"],old)
        self.assertNotEqual(subprocess.run(["./rebalancium","portfolio",*map(str,self.args),
                                           "--protection","1"],capture_output=True).returncode,0)

    def test_periodic_controls_trade_on_thirtieth_check(self):
        prices=[100+i*2 for i in range(40)]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        run(*self.args,"--controllers","1","--protection","1")
        trades=[r for r in rows(self.trades) if r["strategy"]=="periodic_20"]
        self.assertTrue(trades)
        self.assertEqual({r["timestamp"] for r in trades},{"2025-02-03"})

    def test_execution_delay_and_shock(self):
        prices=[100,110,120,130,140,150,160,170,180]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        flags=["--controllers","1","--entry-confirm","1","--target-vol","1000",
               "--strong-vol","1000","--fee-bps","0","--fixed-fee","0"]
        run(*self.args,*flags)
        original=[r for r in rows(self.trades) if r["strategy"]=="hysteresis_vol"][0]
        run(*self.args,*flags,"--execution-delay","1")
        delayed=[r for r in rows(self.trades) if r["strategy"]=="hysteresis_vol"][0]
        self.assertEqual(delayed["signal_timestamp"],original["signal_timestamp"])
        self.assertEqual(delayed["target_weight_pct"],original["target_weight_pct"])
        self.assertEqual(original["timestamp"],"2025-01-05")
        self.assertEqual(delayed["timestamp"],"2025-01-06")
        self.assertNotEqual(float(original["price"]),float(delayed["price"]))
        plain=self.read_summary(run(*self.args,*flags))
        shocked=self.read_summary(run(*self.args,*flags,"--shock-at","2025-01-06","--shock-pct","40"))
        self.assertAlmostEqual(float(shocked["risky_asset"]["final_usd"]),
                               .6*float(plain["risky_asset"]["final_usd"]),places=7)

    def test_micro_buy_cost_guard_does_not_block_sales(self):
        self.write(self.a,[100,110,120,130,140,150,160,170,180])
        self.write(self.b,[200,220,240,260,280,300,320,340,360])
        flags=["--controllers","1","--entry-confirm","1","--target-vol","1000",
               "--strong-vol","1000","--capital","10","--fixed-fee",".1"]
        stats=self.read_summary(run(*self.args,*flags,"--buy-max-cost-bps","100"))
        self.assertEqual(int(stats["hysteresis_vol"]["trades"]),0)
        self.assertGreater(int(stats["hysteresis_vol"]["rejected_legs"]),0)
        self.assertEqual(float(stats["hysteresis_vol"]["final_usd"]),10)
        self.write(self.a,[180,170,160,150,140,130,120,110,100])
        self.write(self.b,[360,340,320,300,280,260,240,220,200])
        stats=self.read_summary(run(*self.args,*flags,"--buy-max-cost-bps","100"))
        self.assertEqual(float(stats["cash_exit"]["final_risky_pct"]),0)
        self.assertTrue(any(r["side"]=="sell" and float(r["fee"])/float(r["notional"])>.01
                            for r in rows(self.trades) if r["strategy"]=="cash_exit"))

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

    def test_observatory_signal_only_and_low_exposure_controls(self):
        rising=[80,90,100,110,120,130,140,150]
        falling=[160,150,140,130,120,110,100,90]
        self.write(self.a,rising)
        self.write(self.b,falling)
        obs1,obs2=self.root/"c.csv",self.root/"d.csv"
        self.write(obs1,[2*p for p in rising],omit=(5,))
        self.write(obs2,[3*p for p in rising])
        args=[*self.args,"--controllers","1","--benchmarks","1","--entry-confirm","1",
              "--observe",f"C={obs1}","--observe",f"D={obs2}"]
        held=self.read_summary(run(*args,"--signal-universe","held"))
        old=rows(self.equity)
        cov=rows(self.corr)
        all_result=self.read_summary(run(*args,"--signal-universe","all"))
        eq=rows(self.equity)
        self.assertEqual(len(eq),4)
        self.assertEqual([r["timestamp"] for r in eq],[r["timestamp"] for r in old])
        self.assertEqual(cov,rows(self.corr))
        self.assertTrue(all(r["asset_a"] in ("A","B") and r["asset_b"] in ("A","B") for r in cov))
        self.assertEqual(float(eq[1]["held_breadth_pct"]),50)
        self.assertEqual(float(eq[1]["observatory_breadth_pct"]),75)
        self.assertEqual(eq[1]["hysteresis_open"],"1")
        self.assertEqual(old[1]["hysteresis_open"],"0")
        self.assertGreater(float(eq[1]["hysteresis_vol_risky_pct"]),0)
        self.assertEqual(float(held["hysteresis_vol"]["final_usd"]),1000)
        for p in (10,20,30,40):
            for kind in ("hold","band"):
                name=f"{kind}_{p}"
                self.assertEqual(all_result[name],held[name])
                self.assertAlmostEqual(float(eq[0][name+"_risky_pct"]),p)
            self.assertAlmostEqual(float(all_result[f"hold_{p}"]["final_usd"]),
                                   1000*(1-p/100+p/200*(150/110+90/130)),places=7)
            self.assertEqual(int(all_result[f"hold_{p}"]["trades"]),0)
        journal=rows(self.trades)
        self.assertTrue(all(r["asset"] in ("A","B") for r in journal))
        self.assertTrue(all("C_weight_pct" not in k and "D_weight_pct" not in k for k in eq[0]))
        self.assertNotIn(None,eq[0])
        self.assertTrue(all(v is not None for v in eq[0].values()))
        # Observer future prices cannot change the prior signals or histories.
        self.write(obs2,[3*p for p in rising[:-1]]+[999])
        run(*args,"--signal-universe","all")
        self.assertEqual(rows(self.equity),eq)
        diag=self.root/"diagnostics.csv"
        reduced=self.read_summary(run(*args,"--exclude-signal","C","--diagnostics",diag))
        ablated=rows(self.equity)
        self.assertEqual([r["timestamp"] for r in ablated],[r["timestamp"] for r in eq])
        self.assertAlmostEqual(float(ablated[1]["bullish_breadth_pct"]),200/3,places=7)
        self.assertEqual(ablated[1]["hysteresis_open"],"0")
        self.assertEqual(float(reduced["hysteresis_vol"]["final_usd"]),1000)
        fixed=self.read_summary(run(*args,"--exclude-signal","C",
                                   "--entry-quorum","2","--exit-quorum","1"))
        self.assertEqual(rows(self.equity)[1]["hysteresis_open"],"1")
        self.assertNotEqual(float(fixed["hysteresis_vol"]["final_usd"]),1000)

        self.assertEqual(reduced["buy_hold"],all_result["buy_hold"])
        compact=rows(diag)
        self.assertEqual([r["timestamp"] for r in compact],[r["timestamp"] for r in eq])
        self.assertTrue(all(r["hysteresis_vol_exposed"]=="0" for r in compact))
        self.assertEqual(float(compact[-1]["hysteresis_vol_nav"]),1000)
        reference=passive_metrics([int(r["seconds"]) for r in compact],
                                  [float(r["cash_nav"]) for r in compact],
                                  [float(r["risky_asset_nav"]) for r in compact],.55)
        for key in ("return_pct","max_drawdown_pct","realized_vol_pct","mean_risky_weight_pct"):
            self.assertAlmostEqual(reference[key],float(reduced["buy_hold"][key]),places=7)

        for extra in (("--exclude-signal","MISSING"),("--exclude-signal","C","--exclude-signal","C"),
                      ("--signal-universe","held","--exclude-signal","C"),
                      ("--diagnostics",obs1)):
            rejected=subprocess.run(["./rebalancium","portfolio",*map(str,args),*map(str,extra)],
                                    capture_output=True)
            self.assertEqual(rejected.returncode,2)
        bad=subprocess.run(["./rebalancium","portfolio",*map(str,self.args),
                            "--observe",f"C={self.a}"],capture_output=True)
        self.assertEqual(bad.returncode,2)

    def test_signal_filters_are_causal(self):
        prices=[100,110,120,105,130,110,140,130,150]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        args=[*self.args,"--controllers","1","--entry-confirm","1","--ma","ema",
              "--momentum-filter","3"]
        run(*args)
        old=rows(self.equity)
        self.write(self.a,prices[:-1]+[999])
        run(*args)
        new=rows(self.equity)
        self.assertEqual(new[:-1],old[:-1])
        for key in ("bullish_breadth_pct","trend_strength_pct","hysteresis_open"):
            self.assertEqual(new[-1][key],old[-1][key])
        for extra in (("--ma","bad"),("--entry-quorum","2"),
                      ("--entry-quorum","3","--exit-quorum","1")):
            result=subprocess.run(["./rebalancium","portfolio",*map(str,args),*extra],
                                  capture_output=True)
            self.assertEqual(result.returncode,2)

    def test_controller_hysteresis_and_cash_start(self):
        self.write(self.a,[80,90,100,110,120,130,120,110,120,130,140,150])
        self.write(self.b,[80,90,100,110,120,110,100,90,100,110,120,130])
        args=[*self.args,"--target-vol","1000","--strong-vol","1000",
              "--entry-confirm","2","--exit-confirm","2","--exit-breadth","0"]
        old=self.read_summary(run(*args))
        stats=self.read_summary(run(*args,"--controllers","1"))
        self.assertEqual({k:stats[k] for k in old},old)
        eq=rows(self.equity)
        for name in ("adaptive_vol_cash","hysteresis_vol","strength_vol","strength_adaptive"):
            self.assertEqual(float(eq[0][name+"_cash"]),1000)
            self.assertEqual(float(eq[0][name+"_risky_pct"]),0)
        self.assertEqual([r["hysteresis_open"] for r in eq[1:]],
                         ["0","1","1","1","0","0","0","1"])
        for r in eq[1:]:
            strength=float(r["trend_strength_pct"])/100
            self.assertGreaterEqual(strength,0)
            self.assertLessEqual(strength,1)
            target=(20+60*strength) if r["hysteresis_open"]=="1" else 0
            self.assertAlmostEqual(float(r["strength_vol_target_risky_pct"]),target,places=7)
            self.assertAlmostEqual(float(r["strength_adaptive_target_risky_pct"]),target,places=7)
        for r in eq:
            self.assertNotIn(None,r)
            self.assertTrue(all(v is not None for v in r.values()))
            for name in stats:
                self.assertGreaterEqual(float(r[name+"_cash"]),0)
        events=rows(self.trades)
        for name in stats:
            self.assertAlmostEqual(sum(float(r["fee"]) for r in events if r["strategy"]==name),
                                   float(stats[name]["fees_usd"]),places=8)
        self.assertEqual(stats["hysteresis_vol"]["full_cash_entries"],"2")
        self.assertEqual(stats["hysteresis_vol"]["full_cash_exits"],"1")

    def test_controller_stays_in_cash_in_persistent_downtrend(self):
        prices=[140,130,120,110,100,90,80,70]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        stats=self.read_summary(run(*self.args,"--controllers","1"))
        for name in ("adaptive_vol_cash","hysteresis_vol","strength_vol","strength_adaptive"):
            self.assertEqual(float(stats[name]["final_usd"]),1000)
            self.assertEqual(float(stats[name]["full_cash_time_pct"]),100)
            self.assertEqual(int(stats[name]["trades"]),0)
            self.assertEqual(float(stats[name]["max_drawdown_pct"]),0)

    def test_controller_cap_causality_and_validation(self):
        prices=[100,110,120,130,110,140,150,160,130,155]
        self.write(self.a,prices)
        self.write(self.b,[2*p for p in prices])
        args=[*self.args,"--controllers","1","--entry-confirm","1",
              "--target-vol","12","--strong-vol","30"]
        run(*args)
        old=rows(self.equity)
        for r in old[1:]:
            v=float(r["adaptive_vol_cap_pct"])
            self.assertAlmostEqual(v,12+18*float(r["trend_strength_pct"])/100,places=7)
            self.assertLessEqual(float(r["strength_adaptive_forecast_vol_pct"]),v+1e-8)
            for name in ("adaptive_vol_cash","hysteresis_vol","strength_vol"):
                self.assertLessEqual(float(r[name+"_forecast_vol_pct"]),12+1e-8)
        self.write(self.a,prices[:-1]+[999])
        run(*args)
        new=rows(self.equity)
        self.assertEqual(new[:-1],old[:-1])
        for key in ("hysteresis_open","trend_strength_pct","adaptive_vol_cap_pct",
                    "strength_adaptive_target_risky_pct"):
            self.assertEqual(new[-1][key],old[-1][key])
        for extra in (("--entry-breadth","50","--exit-breadth","50"),
                      ("--strong-vol","5"),("--strong-trend","0")):
            result=subprocess.run(["./rebalancium","portfolio",*map(str,args),*extra],
                                  capture_output=True)
            self.assertEqual(result.returncode,2)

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
