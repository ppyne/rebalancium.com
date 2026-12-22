import csv
import pathlib
import subprocess
import tempfile
import unittest


def run(*args):
    return subprocess.check_output(["./rebalancium", *map(str,args)],
                                   text=True, stderr=subprocess.DEVNULL)


def read(path):
    with open(path) as stream:
        return list(csv.DictReader(stream))


class ContinuousTests(unittest.TestCase):
    def test_journal_reconciles_with_nav_and_switches(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            summary,curve,journal=[root/name for name in ("summary.csv","equity.csv","journal.csv")]
            args=["walkforward","data/btc_2025.csv","--train-window","4","--test-window","2",
                  "--weights","40,50,60","--bands","0,1:3:0.5","--steps","1,2",
                  "--continuous",summary,"--equity",curve,"--trades",journal]
            run(*args,"--threads","1")
            copies=[p.read_bytes() for p in (summary,curve,journal)]
            run(*args,"--threads","4")
            self.assertEqual(copies,[p.read_bytes() for p in (summary,curve,journal)])
            values=read(curve)
            stats={r["strategy"]:r for r in read(summary)}
            events=read(journal)
            self.assertEqual(len(values),9)
            self.assertEqual(len({r["timestamp"] for r in values}),9)
            self.assertEqual(values[0]["timestamp"],"2025-04-30")
            for name in ("walkforward","allocation_only","buy_hold","cash","risky_asset"):
                rows=[r for r in events if r["strategy"]==name]
                self.assertEqual(len(rows),int(stats[name]["trades"]))
                self.assertAlmostEqual(sum(float(r["fee"]) for r in rows),float(stats[name]["fees_usd"]),places=8)
                self.assertEqual(len(rows),len({r["timestamp"] for r in rows}))
                self.assertAlmostEqual(float(values[-1][name+"_nav"]),float(stats[name]["final_usd"]),places=8)
                for r in rows:
                    self.assertAlmostEqual(float(r["nav_before"])-float(r["nav_after"]),float(r["fee"]),places=8)
                    self.assertAlmostEqual(float(r["weight_after_pct"]),float(r["target_weight_pct"]),places=8)
            self.assertGreater(int(stats["walkforward"]["allocation_changes"]),0)
            for r in values:
                self.assertAlmostEqual(float(r["active_risky_units"])*float(r["price"])+float(r["active_cash"]),
                                       float(r["walkforward_nav"]),places=4)
            self.assertEqual(stats["walkforward"]["sharpe_rf0"],"") # irregular monthly spacing

    def test_one_fold_matches_independent_validation(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            data=root/"quotes.csv"
            data.write_text("timestamp,price\n"+"\n".join(
                f"2025-01-{i+1:02d},{p}" for i,p in enumerate([100,120,100,130,100,120,100]))+"\n")
            summary=root/"summary.csv"
            out=run("walkforward",data,"--train-window","4","--test-window","2",
                    "--weights","50","--bands","0","--steps","1","--fee-bps","0",
                    "--fixed-fee","0","--continuous",summary)
            fold=list(csv.DictReader(out.splitlines()))[0]
            s={r["strategy"]:r for r in read(summary)}
            self.assertAlmostEqual(float(s["walkforward"]["return_pct"]),float(fold["validation_return_pct"]),places=5)
            self.assertAlmostEqual(float(s["walkforward"]["final_usd"]),1008.3333333333,places=7)
            self.assertEqual(s["cash"]["sharpe_rf0"],"")
            self.assertNotEqual(s["walkforward"]["sharpe_rf0"],"")

    def test_switching_filter_and_distinct_paths(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"summary.csv"
            run("walkforward","data/btc_2025.csv","--train-window","4","--test-window","2",
                "--min-trade","100000","--continuous",p)
            self.assertEqual(read(p)[0]["trades"],"0")
            result=subprocess.run(["./rebalancium","walkforward","data/btc_2025.csv",
                                   "--train-window","4","--test-window","2","--equity",str(p),
                                   "--trades",str(p)],capture_output=True)
            self.assertEqual(result.returncode,2)


if __name__=="__main__":
    unittest.main()
