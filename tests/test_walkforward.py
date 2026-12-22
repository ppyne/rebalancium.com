import csv
import io
import pathlib
import subprocess
import tempfile
import unittest


def run(*args):
    return subprocess.check_output(["./rebalancium", *map(str,args)],
                                   text=True, stderr=subprocess.DEVNULL)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


class WalkForwardTests(unittest.TestCase):
    def test_windows_summary_and_threads(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            summary = root/"summary.csv"
            output = root/"folds.csv"
            args = ["walkforward","data/btc_2025.csv","--train-window","5",
                    "--test-window","2","--weights","40,50,60","--bands","0,1,3,7",
                    "--steps","1,2","--summary",summary,"--output",output]
            a = run(*args,"--threads","1")
            self.assertEqual(a,run(*args,"--threads","4"))
            self.assertEqual(a,output.read_text())
            folds = rows(a)
            self.assertEqual(len(folds),3)
            self.assertEqual(folds[0]["train_end"],folds[0]["validation_start"])
            self.assertEqual(folds[0]["train_start"],"2024-12-31")
            self.assertEqual(folds[0]["train_end"],"2025-05-31")
            for previous,current in zip(folds,folds[1:]):
                self.assertEqual(previous["validation_end"],current["validation_start"])
            stat = rows(summary.read_text())[0]
            self.assertEqual(stat["folds"],"3")
            self.assertEqual(stat["excluded_intervals"],"1")
            self.assertEqual(sum(int(stat[k]) for k in ("positive_excess_folds","zero_excess_folds","negative_excess_folds")),3)
            self.assertAlmostEqual(float(stat["mean_excess_pp"]),
                                   sum(float(f["validation_excess_pp"]) for f in folds)/3, places=5)

    def test_first_selection_ignores_future(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)/"quotes.csv"
            def write(future):
                values = [100,120,100,130,100,*future]
                p.write_text("timestamp,price\n"+"".join(
                    f"2025-01-{i+1:02d},{v}\n" for i,v in enumerate(values)))
            args = ["walkforward",p,"--train-window","4","--test-window","2",
                    "--weights","40,50,60","--bands","0,1,3","--steps","1,2"]
            write([120,130,140,150])
            first=rows(run(*args))[0]
            write([80,70,60,50])
            second=rows(run(*args))[0]
            selection=lambda row:{k:v for k,v in row.items() if not k.startswith("validation_")}
            self.assertEqual(selection(first),selection(second))
            self.assertNotEqual(first["validation_return_pct"],second["validation_return_pct"])

    def test_matches_optimizer(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"subset.csv"
            p.write_text("\n".join(pathlib.Path("data/btc_2025.csv").read_text().splitlines()[:8])+"\n")
            opts=["--weights","40,50,60","--bands","0,1,3","--steps","1,2"]
            fold=rows(run("walkforward",p,"--train-window","4","--test-window","2",*opts))[0]
            optimum=rows(run("optimize",p,"--train-pct","70","--top","1",*opts))[0]
            for k,v in optimum.items():
                if k!="rank":
                    self.assertEqual(v,fold[k])

    def test_reject_incomplete_fold_and_overwrite(self):
        path="data/btc_2025.csv"
        for args in (["--train-window","12","--test-window","1"],
                     ["--train-window","4","--test-window","2","--output",path]):
            result=subprocess.run(["./rebalancium","walkforward",path,*args],capture_output=True)
            self.assertEqual(result.returncode,2)


if __name__=="__main__":
    unittest.main()
