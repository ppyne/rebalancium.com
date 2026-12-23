import csv
from datetime import datetime,timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.stress_study import plan


class StressStudyTests(unittest.TestCase):
    def test_plan_and_economics(self):
        cases=plan("all",["2025-01-02","2025-01-03"])
        self.assertEqual(len(cases),64)
        self.assertEqual(len({r["scenario"] for r in cases}),len(cases))
        self.assertEqual(len([r for r in cases if r["capital"]==10]),6)
        self.assertEqual(len([r for r in cases if r["family"]=="shock"]),4)

    def test_end_to_end_study(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            origin=datetime(2025,1,1)
            def date(i):
                return (origin+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd=["python3","scripts/stress_study.py"]
            for j,name in enumerate(("A","B","C","D")):
                path=root/(name+".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(5100):
                        f.write(f"{date(i)},{100+i*.1+(i%17)*(j+1)*.01}\n")
                cmd.extend(("--asset" if j<2 else "--observe",f"{name}={path}"))
            output=root/"reports"
            r=subprocess.run(cmd+["--start",date(4801),"--end",date(5099),"--profile","all","--shock-at",date(4900),"--shock-at",date(5000),
                                  "--output-dir",str(output)],text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            with (output/"micro.csv").open() as f:
                results=list(csv.DictReader(f))
            self.assertEqual(len(results),180)
            with (output/"results.csv").open() as f:
                self.assertEqual(len(list(csv.DictReader(f))),384)
            guarded=next(r for r in results if r["scenario"]=="guard_10_fixed_0.1"
                         and r["strategy"]=="hysteresis_vol")
            self.assertEqual(float(guarded["final_usd"]),10.)
            self.assertGreater(int(guarded["rejected_legs"]),0)
