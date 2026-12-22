import csv
import io
import pathlib
import subprocess
import tempfile
import unittest


def run(*args):
    return subprocess.check_output(["./rebalancium", *map(str,args)], text=True,
                                   stderr=subprocess.DEVNULL)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


class OptimizerTests(unittest.TestCase):
    def test_threads_and_grid_range(self):
        args = ["optimize", "data/btc_2025.csv", "--weights", "40,50,60",
                "--bands", "0,1:3:0.5", "--steps", "1,2", "--top", "100"]
        a = run(*args, "--threads", "1")
        self.assertEqual(a, run(*args, "--threads", "4"))
        result = rows(a)
        self.assertEqual(len(result), 36)
        scores = [float(r["train_excess_pp"]) for r in result]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_training_is_independent_of_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)/"quotes.csv"
            def write(last):
                prices = [100,120,100,130,100,110,*last]
                p.write_text("timestamp,price\n"+"".join(
                    f"2025-01-{i+1:02d},{price}\n" for i,price in enumerate(prices)))
            args = ["optimize", p, "--weights", "40,50,60", "--bands", "0,1,3",
                    "--steps", "1,2", "--train-pct", "50", "--top", "5"]
            write([120,130,140])
            a = rows(run(*args))
            write([80,70,60])
            b = rows(run(*args))
            train = lambda result: [{k:v for k,v in r.items() if not k.startswith("validation_")} for r in result]
            self.assertEqual(train(a),train(b))
            self.assertNotEqual(a,b)

    def test_cost_gate_and_same_engine(self):
        path = "data/btc_2025.csv"
        base = {r["strategy"]:r for r in rows(run(path,"--min-trade","100000"))}
        self.assertEqual(base["periodic"]["trades"],"0")
        self.assertEqual(base["periodic"]["final_usd"],base["buy_hold"]["final_usd"])
        base = {r["strategy"]:r for r in rows(run(path,"--max-cost-bps","1"))}
        self.assertEqual(base["periodic"]["trades"],"0")
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)/"training.csv"
            p.write_text("\n".join(pathlib.Path(path).read_text().splitlines()[:8])+"\n")
            a = rows(run("optimize",path,"--weights","50","--bands","0","--steps","1","--train-pct","50"))[0]
            direct = {r["strategy"]:r for r in rows(run(p))}
            self.assertEqual(a["train_return_pct"],direct["periodic"]["return_pct"])
            self.assertEqual(a["train_fees_usd"],direct["periodic"]["fees_usd"])

    def test_invalid_grid(self):
        result = subprocess.run(["./rebalancium","optimize","data/btc_2025.csv",
                                 "--bands","1:3:0"],capture_output=True)
        self.assertEqual(result.returncode,2)


if __name__ == "__main__":
    unittest.main()
