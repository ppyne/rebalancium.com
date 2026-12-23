import csv
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.signal_processing import plan, walkforward, segment_metrics


class SignalProcessingTests(unittest.TestCase):
    def test_plan_and_selection(self):
        cases=plan(("BTC","ETH"),("BNB","SOL","XRP","ADA","DOGE","AVAX","LINK","DOT","LTC","UNI"))
        self.assertEqual(len(cases),40)
        self.assertEqual(len({r["name"] for r in cases}),40)
        self.assertEqual({r["sensors"] for r in cases if r["family"]=="filter"},{2,3,4,12})
        rows=[]
        for i,returns in enumerate(((5,10),(20,-10),(10,5)),1):
            for name,ret in zip(("A","B"),returns):
                rows.append(dict(segment=i,family="filter",name=name,start=str(i),end=str(i+1),
                                 return_pct=ret,max_drawdown_pct=0))
        result=walkforward(rows,{2:{"return_pct":2},3:{"return_pct":3}})
        self.assertEqual([r["selected"] for r in result],["B","A"])
        self.assertEqual([r["validation_return_pct"] for r in result],[-10,10])
        m=segment_metrics([0,3600,7200],[100,120,90],[20,30,40],[0,1,2],[0,1,2],0,2)
        self.assertAlmostEqual(m["max_drawdown_pct"],25)
        self.assertAlmostEqual(m["mean_risky_weight_pct"],25)

    def test_full_study_continuous_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            origin=datetime(2025,1,1)
            def date(i):
                return (origin+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd=["python3","scripts/signal_processing.py"]
            for j,name in enumerate(("A","B","C","D")):
                path=root/(name+".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(5100):
                        f.write(f"{date(i)},{100+i*.1+(i%17)*(j+1)*.01}\n")
                cmd.extend(("--asset" if j<2 else "--observe",f"{name}={path}"))
            for i in (4801,4950,5099):
                cmd+=["--boundary",date(i)]
            output=root/"reports"
            r=subprocess.run(cmd+["--jobs","4","--output-dir",str(output)],text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            for name,count in (("continuous",20),("segments",40),("walkforward",1),("quorum",4),("passive_segments",2)):
                with (output/(name+".csv")).open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),count)
                if name=="segments":
                    self.assertTrue(any(float(r["final_usd"])!=1000 for r in rows))
                    for a,b in zip(rows[::2],rows[1::2]):
                        self.assertEqual(a["name"],b["name"])
                        self.assertEqual(a["final_usd"],b["initial_usd"])


if __name__=="__main__":
    unittest.main()
