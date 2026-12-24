import csv
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from scripts import paper_session as paper


class PaperSessionTests(unittest.TestCase):
    def test_api_requires_complete_ordered_closed_candles(self):
        def candle(t, price="100"):
            return [(t-3600)*1000,"0","0","0",price,"0",t*1000-1,"0",0,"0","0","0"]
        with patch.object(paper,"request",return_value=[candle(3600),candle(7200)]):
            self.assertEqual(paper.prices("BTC",3600,7200),["100","100"])
        for bad in ([candle(3600)], [candle(7200),candle(3600)],
                    [candle(3600),candle(7200,"NaN")]):
            with patch.object(paper,"request",return_value=bad):
                with self.assertRaises(ValueError):
                    paper.prices("BTC",3600,7200)

    def test_missed_closes_and_late_poll(self):
        state=dict(candles=[[3600]],skipped=[])
        with patch.object(paper,"fetch_rows",return_value=[[7200],[10800]]), \
             patch.object(paper,"server_now",return_value=10900):
            self.assertTrue(paper.plan_update(state,10900))
        self.assertEqual(state["skipped"],[[7200,7200]])
        with patch.object(paper,"fetch_rows",side_effect=ValueError("missing")):
            with self.assertRaises(ValueError):
                paper.plan_update(state,14500)
        self.assertEqual(state["candles"][-1][0],10800)
        with patch.object(paper,"fetch_rows",return_value=[[14400]]), \
             patch.object(paper,"server_now",return_value=15200):
            self.assertTrue(paper.plan_update(state,15200))
        self.assertEqual(state["skipped"][-1],[14400,14400])

    def test_continuous_profile_change_and_replay_prefix(self):
        binary=Path("rebalancium").resolve()
        start=1760000400//3600*3600
        args=SimpleNamespace(capital=1000,fee_bps=10,fixed_fee=.1,cash_apy=2,profile="growth")
        def fake(first,last):
            return [[t,*[str(100+(t-(start-(paper.WARMUP-1)*3600))/3600*.1+j) for j in range(4)]]
                    for t in range(first,last+1,3600)]
        with tempfile.TemporaryDirectory() as tmp, patch.object(paper,"fetch_rows",side_effect=fake):
            root=Path(tmp)
            state=paper.new_session(args,start+100,binary)
            state["candles"].extend(fake(start+3600,start+240*3600))
            paper.report(state,root,binary)
            old=root/state["report"]
            prior=(old/"equity.csv").read_bytes()
            with (old/"trades.csv").open() as f:
                self.assertTrue(list(csv.DictReader(f)))
            # The next scheduled check is missed. A profile change applies
            # prospectively without resetting NAV, units or history.
            state["changes"].append([start+240*3600+1,"conservative"])
            state["skipped"].append([start+241*3600,start+265*3600])
            state["candles"].extend(fake(start+241*3600,start+300*3600))
            paper.report(state,root,binary)
            new=root/state["report"]
            self.assertTrue((new/"equity.csv").read_bytes().startswith(prior))
            with (new/"equity.csv").open() as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(rows[-1]["individual_profile"],"conservative")
            self.assertTrue(any(r["individual_execution_skipped"]=="1" for r in rows))
            with (new/"trades.csv").open() as f:
                self.assertFalse(any(paper.stamp(start+241*3600)<=r["timestamp"]<=paper.stamp(start+265*3600)
                                     for r in csv.DictReader(f)))

    def test_individual_profiles_match_frozen_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            args=["./rebalancium","portfolio","--controllers","1","--protection","1",
                  "--lookback","2","--momentum","2","--vol-window","2","--step","1",
                  "--entry-confirm","1","--target-vol","1000","--strong-vol","1000",
                  "--start","2025-01-04","--fixed-fee","0.01"]
            for j,name in enumerate(("A","B")):
                path=root/(name+".csv")
                with path.open("w") as f:
                    f.write("timestamp,price\n")
                    for i,price in enumerate((100,110,120,125,130,140,145,150,90,95,96,98,110,120,130),1):
                        f.write(f"2025-01-{i:02d},{price*(j+1)}\n")
                args+=["--asset",name+"="+str(path)]
            def summary(extra):
                result=subprocess.check_output(args+extra,text=True,stderr=subprocess.DEVNULL)
                return {r["strategy"]:r for r in csv.DictReader(result.splitlines())}
            for p in paper.PROFILES:
                expected=summary(["--floor",str(p["floor"]),"--floor-multiplier",str(p["multiplier"]),
                                  "--drawdown-limit",str(p["drawdown_limit"])])[p["strategy"]]
                actual=summary(["--individual",p["profile"]])["individual"]
                expected["strategy"]="individual"
                self.assertEqual(actual,expected)

    def test_clock_and_failed_update_preserve_session(self):
        with patch.object(paper,"request",return_value={"serverTime":0}):
            with self.assertRaises(ValueError):
                paper.server_now()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/"state.json"
            original=b'{"old": true}\n'
            p.write_bytes(original)
            with patch.object(paper,"server_now",side_effect=OSError("network down")):
                ret=paper.main(["--session",tmp,"update"])
            self.assertEqual(ret,1)
            self.assertEqual(p.read_bytes(),original)
            self.assertIn("halted",(root/"status.json").read_text())
