import csv
from datetime import datetime,timedelta
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.capital_protection import protection_metrics


class CapitalProtectionStudyTests(unittest.TestCase):
    def test_floor_breaches(self):
        m=protection_metrics([100,120,100,85,110],.9)
        self.assertEqual(m["fixed_floor_breach_closes"],1)
        self.assertEqual(m["trailing_floor_breach_closes"],2)
        self.assertEqual(m["worst_fixed_shortfall_usd"],5)
        self.assertEqual(m["worst_trailing_shortfall_usd"],23)

    def test_study(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            origin=datetime(2025,1,1)
            def date(i):
                return (origin+timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cmd=["python3","scripts/capital_protection.py"]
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
            r=subprocess.run(cmd+["--output-dir",str(output)],text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stderr)
            for name,count in (("continuous",21),("segments",42)):
                with (output/(name+".csv")).open() as f:
                    rows=list(csv.DictReader(f))
                self.assertEqual(len(rows),count)
                if name=="segments":
                    for a,b in zip(rows[::2],rows[1::2]):
                        self.assertEqual(a["final_usd"],b["initial_usd"])
