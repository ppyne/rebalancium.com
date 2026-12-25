from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import portfolio_advisor as adv, wallet_valuation as val
from test_wallet_valuation import wallet, prices, NOW


class AdvisorTests(unittest.TestCase):
    def inputs(self, capital="200"):
        w=wallet(usdc=capital,eth="0.005")
        w["profile"]="balanced"
        p=prices(w,eth="1500")
        p["cbETH"]=dict(price_usd="1800",timestamp=NOW)
        latest=val.valuation(w["snapshot"],p,w)
        g=dict(state="sufficient",stale=False,
               snapshot=dict(balance_eth="0.005",per_tx_eth="0.000001"),
               config=dict(safety=3))
        signal=dict(base_budget=.8,valid_until=NOW+3600,gate_open=True)
        return w,latest,g,signal

    def calculate(self,capital="200",profile="balanced",gate=True):
        w,latest,g,s=self.inputs(capital)
        if not gate:
            s.update(base_budget=0,gate_open=False)
        return adv.plan(latest,Decimal(capital),Decimal(capital),"cbBTC","cbETH",
                        profile,s,g,adv.DEFAULTS,NOW)

    def test_population_volatility_and_closed_gate(self):
        rows=[[i*3600,str(100+i),str(200+i)] for i in range(721)]
        self.assertEqual(adv.base_budget([],0,False),(0,0))
        cap,vol=adv.base_budget(rows,720*3600,True)
        self.assertGreater(vol,0)
        self.assertEqual(cap,.8)
        rows[500][0]+=1
        with self.assertRaises(adv.Halt):
            adv.base_budget(rows,720*3600,True)

    def test_actual_capital_and_profile(self):
        r=self.calculate(profile="balanced")
        self.assertEqual(r["state"],"proposal")
        self.assertEqual(r["targets_bps"],{"cbBTC":4000,"cbETH":4000,"USDC":2000})
        self.assertEqual(r["legs_cents"],{"cbBTC":8000,"cbETH":8000})
        self.assertEqual(self.calculate(profile="defensive")["targets_bps"]["cbBTC"],1500)
        self.assertAlmostEqual(adv.protected_budget("balanced",.8,85,100),0)
        self.assertEqual(adv.protected_budget("defensive",.8,85,100),0)
        self.assertEqual(self.calculate(gate=False)["state"],"waiting")
        self.assertEqual(self.calculate(capital="10")["state"],"waiting")

    def test_provisional_credit_cannot_increase_risk_target(self):
        w,latest,g,s=self.inputs()
        latest["capital_reference"]=dict(provisional_usd="0.05",revision=1)
        r=adv.plan(latest,Decimal(200),Decimal(200),"cbBTC","cbETH","balanced",s,g,adv.DEFAULTS,NOW)
        self.assertEqual(r["state"],"proposal")
        self.assertLess(r["targets_bps"]["cbBTC"],4000)
        self.assertEqual(r["provisional_usd"],"0.05")
        self.assertEqual(r["reference_revision"],1)

    def test_cost_and_gas_guards(self):
        w,latest,g,s=self.inputs()
        g["snapshot"]["per_tx_eth"]="0.01"
        r=adv.plan(latest,Decimal(200),Decimal(200),"cbBTC","cbETH","balanced",s,g,adv.DEFAULTS,NOW)
        self.assertEqual(r["state"],"blocked")
        g["state"]="insufficient"
        with self.assertRaises(adv.Halt):
            adv.plan(latest,Decimal(200),Decimal(200),"cbBTC","cbETH","balanced",s,g,adv.DEFAULTS,NOW)

    def test_reference_tracks_actual_wallet_excluding_gas(self):
        w,latest,g,s=self.inputs()
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            with closing(val.connect(folder/val.PATH)) as db, db:
                val.initialize(db,w)
                val.record(db,val.wallet_snapshot(w,NOW),latest["quotes"],w,NOW)
                val.set_status(db,"ready",NOW)
            _,nav,peak,btc,eth=adv.actual_reference(folder,w,NOW)
            self.assertEqual((nav,peak),(Decimal(200),Decimal(200)))
            w=wallet(101,usdc="250",eth="0.005")
            p=prices(w,eth="1500")
            p["cbETH"]=dict(price_usd="1800",timestamp=NOW+1)
            with closing(val.connect(folder/val.PATH)) as db, db:
                val.record(db,val.wallet_snapshot(w,NOW+1),p,w,NOW+1)
                val.set_status(db,"ready",NOW+1)
            with self.assertRaisesRegex(adv.Halt,"Unreconciled"):
                adv.actual_reference(folder,w,NOW+1)
            with closing(val.connect(folder/val.PATH)) as db, db:
                val.reconcile(db,101,"50","0",NOW+1)
            _,nav,peak,btc,eth=adv.actual_reference(folder,w,NOW+1)
            self.assertEqual((nav,peak),(Decimal(250),Decimal(250)))

    def test_market_requires_exact_corroboration(self):
        from scripts import dashboard
        t=NOW//3600*3600
        state=dict(candles=[[t+i*3600,"100","100","100","100"] for i in range(-720,2)])
        decision=dict(signal_timestamp=adv.paper.stamp(t),timestamp=adv.paper.stamp(t+3600),
                      gate_open=True,breadth=75,skipped=False)
        report=dict(available=True,snapshot_ready=True,stale=False,worker_stale=False,
                    last_epoch=t+3600,decision_watch=dict(available=True,trend_consistent=True,
                        status="no_trade",latest=decision))
        monitor=dict(available=True,latest=dict(reference_usable_now=True,target=t+3600,state="healthy"))
        with patch.object(adv.paper,"read_state",return_value=state), \
                patch.object(dashboard,"read_session",return_value=report), \
                patch.object(dashboard,"read_market",return_value=monitor), \
                patch.object(adv.audit,"market_index",return_value={}), \
                patch.object(adv.audit,"compare",return_value=dict(agree=1,timely_reference_hours=1)) as compare:
            signal=adv.market_signal(Path("paper"),Path("market"),t+3700)
            self.assertEqual(signal["base_budget"],.8)
            self.assertEqual({call.args[0][0][0] for call in compare.call_args_list},{t,t+3600})
            compare.return_value=dict(agree=1,timely_reference_hours=0)
            with self.assertRaisesRegex(adv.Halt,"corroborated"):
                adv.market_signal(Path("paper"),Path("market"),t+3700)

    def test_expiry_and_balance_changes(self):
        w,*_=self.inputs()
        saved=dict(result=self.calculate(),evaluated_at=NOW,balance_fingerprint=adv.fingerprint(w))
        self.assertEqual(adv.public(saved,w,NOW)["state"],"proposal")
        self.assertEqual(adv.public(saved,w,NOW+601)["state"],"stale")
        w["snapshot"]["balances"]["USDC"]="100"
        self.assertEqual(adv.public(saved,w,NOW)["legs_cents"],{})

    def test_alert_dedup_and_cancel(self):
        w,*_=self.inputs()
        w["created_at"]="2026-01-01T00:00:00Z"
        j=adv.alerts.new_journal(w,"sender@example.test")
        saved=dict(result=self.calculate(),notifications=j)
        with tempfile.TemporaryDirectory() as d,patch.object(adv.alerts,"send") as send:
            path=Path(d)/adv.FILE
            adv.notify(path,saved,NOW,"mock")
            adv.notify(path,saved,NOW+1,"mock")
            self.assertEqual(send.call_count,1)
            saved["result"]=dict(state="blocked",profile="balanced")
            adv.notify(path,saved,NOW+2,"mock")
            adv.notify(path,saved,NOW+3,"mock")
            self.assertEqual(send.call_count,2)
            self.assertIn("withdrawn",send.call_args.args[0]["Subject"])


if __name__=="__main__":
    unittest.main()
