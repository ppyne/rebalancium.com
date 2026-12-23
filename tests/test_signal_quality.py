import csv
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.signal_quality import (passive_metrics, calibrated_control,
                                    cycle_rows, cycle_summary)


class SignalQualityTests(unittest.TestCase):
    def test_passive_metrics_and_calibration(self):
        times=[0,3600,10800,14400]
        cash=[1000]*4
        risky=[1000,1500,800,2000]
        half=passive_metrics(times,cash,risky,.5)
        self.assertAlmostEqual(half["return_pct"],50)
        self.assertAlmostEqual(half["max_drawdown_pct"],28)
        self.assertAlmostEqual(half["mean_risky_weight_pct"],100*(.5+2*.6+(.4/.9))/4)
        self.assertEqual(passive_metrics(times,cash,risky,0)["realized_vol_pct"],0)
        grid=[passive_metrics(times,cash,risky,i/20) for i in range(21)]
        for metric in ("mean_risky_weight_pct","realized_vol_pct","max_drawdown_pct"):
            expected=passive_metrics(times,cash,risky,.373)
            result=calibrated_control(times,cash,risky,grid,metric,expected[metric])
            self.assertLess(abs(result["initial_weight_pct"]-37.3),.2)

    def test_cycles_and_fee_reconciliation(self):
        def row(i,nav,exposed,trades,fees):
            return dict(timestamp=str(i),seconds=str(i*86400),cash_nav="100",
                        s_nav=str(nav),s_exposed=str(exposed),s_trades=str(trades),s_fees=str(fees))
        rows=[row(0,100,0,0,0),row(1,99,1,1,1),row(2,89,0,2,2),
              row(3,88,1,3,3),row(4,110,1,3,3)]
        c=cycle_rows("w","all","s",rows)
        self.assertEqual([r["status"] for r in c],["closed","open"])
        self.assertAlmostEqual(c[0]["relative_cash_return_pct"],-11)
        self.assertEqual(c[0]["duration_days"],1)
        self.assertEqual(c[0]["trades"],2)
        stats=cycle_summary("w","all","s",c)
        self.assertEqual(stats["losing_cycle_pct"],100)
        self.assertEqual(stats["closed_cycles"],1)
        self.assertEqual(stats["total_cycle_fees_usd"],3)

    def test_full_study_and_empty_cycle_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            origin=datetime(2025,1,1)
            def date(i):
                return (origin+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd=["python3","scripts/signal_quality.py"]
            for j,name in enumerate(("A","B","C")):
                path=root/(name+".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(4900):
                        f.write(f"{date(i)},{10000-i*(j+1)*.1}\n")
                cmd.extend(("--asset" if j<2 else "--observe",f"{name}={path}"))
            cmd+=["--window",f"first={date(4801)},{date(4849)}",
                  "--window",f"second={date(4849)},{date(4899)}","--grid-intervals","10"]
            for workers in (1,4):
                p=subprocess.run(cmd+["--jobs",str(workers),"--output-dir",str(root/str(workers))],
                                 text=True,capture_output=True)
                self.assertEqual(p.returncode,0,p.stderr)
            for name,count in (("detail",40),("calibrated",120),("cycles",0),
                               ("cycle_summary",40),("sensor_contribution",32)):
                self.assertEqual((root/"1"/(name+".csv")).read_bytes(),
                                 (root/"4"/(name+".csv")).read_bytes())
                with (root/"1"/(name+".csv")).open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),count)
                if name=="calibrated":
                    self.assertTrue(all(float(r["benchmark_initial_weight_pct"])==0 for r in rows))


if __name__=="__main__":
    unittest.main()
