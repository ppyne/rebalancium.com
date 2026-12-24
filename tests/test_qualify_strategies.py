import csv
from datetime import datetime,timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.qualify_strategies import milestones,plan,PROFILES,minimums


class QualificationTests(unittest.TestCase):
    def test_schedule_and_milestones(self):
        day=86400
        # The scheduled shock is missing; advance to the next common close.
        cases=plan([0,day,3*day,5*day],0,5*day,2)
        shocks=[r for r in cases if r["shock_pct"]]
        self.assertEqual(len(shocks),3)
        self.assertTrue(all(r["shock_at"]=="1970-01-04T00:00:00Z" for r in shocks))
        self.assertEqual(len(PROFILES),4)
        cohorts=[r for r in plan([i*day for i in range(731)],0,730*day,90)
                 if r["family"]=="cohort"]
        self.assertEqual(len(cohorts),3)
        self.assertEqual(cohorts[0]["evaluation_end"],"1971-01-01T00:00:00Z")
        m=milestones([0,day,30*day,35*day],[100,110,103,101])
        self.assertEqual(m["first_gain_5pct_days"],1)
        self.assertEqual(m["first_gain_20pct_days"],"")
        self.assertAlmostEqual(m["return_at_30d_pct"],3)
        self.assertFalse(m["terminal_gain_5pct_met"])

    def test_minimums_nonmonotonic(self):
        rows=[dict(family="micro",profile="defensive",fixed_fee=.01,capital=c,
                   return_pct=r,trades=1,budget_breached=False)
              for c,r in ((10,1),(50,-1),(100,2),(250,3))]
        x=next(r for r in minimums(rows) if r["profile"]=="defensive" and r["fixed_fee"]==.01)
        self.assertEqual(x["min_tested_profitable_within_budget_usd"],10)
        self.assertEqual(x["min_tested_consistent_suffix_usd"],100)

    def test_qualification_and_paper_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            origin=datetime(2025,1,1)
            def date(i):
                return (origin+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd=["python3","scripts/qualify_strategies.py"]
            for j,name in enumerate(("A","B","C","D")):
                path=root/(name+".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i in range(5100):
                        f.write(f"{date(i)},{100+i*.1+(i%17)*(j+1)*.01}\n")
                cmd.extend(("--asset" if j<2 else "--observe",f"{name}={path}"))
            cmd+=["--start",date(4801)]
            def execute(end,mode,out):
                r=subprocess.run(cmd+["--mode",mode,"--end",date(end),"--output-dir",str(out),
                                      "--shock-days","5"],text=True,capture_output=True)
                self.assertEqual(r.returncode,0,r.stderr)
            def read(out,name):
                with (out/name).open() as f:
                    return list(csv.DictReader(f))
            output=root/"qualify"
            execute(5099,"qualify",output)
            self.assertEqual(len(read(output,"results.csv")),104)
            self.assertEqual(len(read(output,"summary.csv")),4)
            self.assertEqual(len(read(output,"minimums.csv")),12)
            self.assertEqual(len(read(output,"milestones.csv")),4)
            a,b=root/"paper-a",root/"paper-b"
            execute(5000,"paper",a)
            execute(5099,"paper",b)
            earlier=read(a,"paper_equity.csv")
            later=[r for r in read(b,"paper_equity.csv") if r["timestamp"]<=date(5000)]
            self.assertEqual(earlier,later)
            self.assertEqual(read(a,"manifest.csv"),read(b,"manifest.csv"))
