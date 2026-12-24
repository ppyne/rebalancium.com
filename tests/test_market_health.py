import copy
from pathlib import Path
import tempfile
import sqlite3
import unittest
from unittest.mock import patch

from scripts import market_health as health


def venue(values=None,state="ready"):
    return dict(state=state,prices=dict(zip(health.ASSETS,values or ["100"]*4)),
                errors={},clock_skew_seconds=0,elapsed_ms=1)


def venues(*values):
    return {name:venue([str(v)]*4) for name,v in zip(health.PROVIDERS,values)}


def poll(providers,target=3600,observed=3700):
    return dict(target=target,observed_at=observed,started_at=observed,providers=providers,
                max_deviation_bps=50,**health.decide(providers,50))


class MarketHealthTests(unittest.TestCase):
    def test_exact_candle_protocols(self):
        for name,data in (
                ("binance",[[0,"1","2","1","1.5","10",3599999,"0",0,"0","0","0"]]),
                ("bybit",{"retCode":0,"result":{"category":"spot","symbol":"BTCUSDT",
                        "list":[["0","1","2","1","1.5","10","20"]]}}),
                ("okx",{"code":"0","data":[["0","1","2","1","1.5","10","10","10","1"]]})):
            with self.subTest(provider=name),patch.object(health,"request",return_value=data):
                self.assertEqual(health.exact_close(name,"BTC",3600),"1.5")
        for bad in (
                {"code":"0","data":[["0","1","2","1","1.5","10","10","10","0"]]},
                {"code":"0","data":[["3600000","1","2","1","1.5","10","10","10","1"]]},
                {"code":"1","data":[]},
                {"code":"0","data":[["0","1","2","1","NaN","10","10","10","1"]]},
                {"code":"0","data":[["0","1","2","1","1.5","10","10","10","1"]]*2}):
            with patch.object(health,"request",return_value=bad):
                with self.assertRaises((ValueError,ArithmeticError)):
                    health.exact_close("okx","BTC",3600)

    def test_consensus_and_fallback(self):
        self.assertEqual(health.decide(venues(100,100.1,100.2),50)["state"],"healthy")
        p=venues(100,100.1,102)
        self.assertEqual(health.decide(p,50)["state"],"degraded")
        p=venues(102,100,100.1)
        self.assertEqual(health.decide(p,50)["selected_provider"],"bybit")
        p["binance"]=venue([],state="unavailable")
        p["binance"]["prices"]={}
        self.assertEqual(health.decide(p,50)["state"],"fallback")
        p["okx"]["state"]="partial"
        self.assertIsNone(health.decide(p,50)["selected_provider"])
        self.assertEqual(health.decide(venues(100,100.4,100.8),50)["reason"],"ambiguous_agreement")
        self.assertEqual(health.decide(venues(100,101,102),50)["reason"],"price_disagreement")

    def test_never_mix_venues(self):
        p=venues(100,100,100)
        p["bybit"]["prices"]["BTC"]="102"
        p["okx"]["prices"]["ETH"]="102"
        self.assertIsNone(health.decide(p,50)["reference_prices"])

    def test_clock_and_partial_failure(self):
        with patch.object(health,"server_time",return_value=3700),patch.object(health.time,"time",return_value=3700),patch.object(health,"exact_close",side_effect=["100",ValueError("down"),"100","100"]):
            result=health.provider_poll("binance",3600)
            self.assertEqual(result["state"],"partial")
            self.assertEqual(result["errors"]["ETH"],"down")
        with patch.object(health,"server_time",return_value=3500),patch.object(health.time,"time",return_value=3700),patch.object(health,"exact_close") as call:
            self.assertEqual(health.provider_poll("binance",3600)["state"],"unavailable")
            call.assert_not_called()

    def test_journal_revision_and_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            with health.connect(Path(tmp)/"test.sqlite3") as db:
                health.record(db,poll(venues(100,100,100)))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0],4)
                health.record(db,poll(venues(100,100,100),observed=3800))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0],4)
                result=health.record(db,poll(venues(100,100,101),observed=3900))
                self.assertEqual(result["providers"]["okx"]["state"],"revised")
                self.assertEqual(result["state"],"degraded")
                # A return to the original value cannot erase an observed revision.
                result=health.record(db,poll(venues(100,100,100),observed=4000))
                self.assertEqual(result["providers"]["okx"]["state"],"revised")
                health.record(db,poll(venues(100,102,104),target=10800,observed=10900))
                stats=health.summary(db,now=10900)
                self.assertEqual(stats["missing_hours"],1)
                self.assertEqual(stats["usable_hours_at_least_once"],1)
                self.assertEqual(stats["poll_states"]["halted"],1)
                self.assertFalse(stats["last"]["reference_usable_now"])
                self.assertTrue(health.display(result,now=10900)["stale"])
                altered=copy.deepcopy(result)
                altered["max_deviation_bps"]=100
                with self.assertRaises(ValueError):
                    health.record(db,altered)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM polls").fetchone()[0],5)

    def test_database_closed_even_on_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError,"simulated failure"):
                with health.connect(Path(tmp)/"test.sqlite3") as db:
                    raise RuntimeError("simulated failure")
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")
            with health.connect(Path(tmp)/"test.sqlite3") as db:
                self.assertEqual(db.execute("SELECT 1").fetchone()[0],1)
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute("SELECT 1")

    def test_hour_boundary_halts(self):
        with patch.object(health.time,"time",side_effect=[3700,7300]),patch.object(health,"provider_poll",return_value=venue()):
            result=health.collect(50)
            self.assertEqual(result["reason"],"clock_or_hour_changed_during_poll")
            self.assertIsNone(result["reference_prices"])
