from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from contextlib import closing
from scripts import selfcustody as sc, wallet_valuation as val, portfolio_advisor as adv
from test_wallet_valuation import wallet, prices, NOW
import test_portfolio_advisor

CONTRACT = "0x" + "7" * 40


def configured(block=100, cash="20", reserve="180"):
    w = wallet(block, usdc=cash, eth="0.005")
    w["reserve_contract"] = CONTRACT
    w["snapshot"]["balances"]["rUSDC"] = reserve
    return w


def marks(w, usdc="1"):
    p = prices(w, eth="1500", usdc=usdc)
    p["cbETH"] = dict(price_usd="1800", timestamp=w["snapshot"]["timestamp"])
    return p


class ReserveTests(unittest.TestCase):
    def test_registered_contract_is_explicit_and_base_only(self):
        w = configured()
        self.assertEqual(sc.registered_tokens(w)["rUSDC"], (CONTRACT, 6))
        self.assertNotIn("rUSDC", sc.registered_tokens(wallet()))
        with self.assertRaises(ValueError):
            sc.registered_tokens(dict(w, network="ethereum"))
        with self.assertRaises(ValueError):
            sc.registered_tokens(dict(w, reserve_contract=sc.NETWORKS["base"][1]))
        self.assertNotIn("rUSDC", val.quote_keys("base"))

    def test_owner_and_balance_observation(self):
        w = configured()
        def call(method, params):
            if method == "eth_chainId": return "0x2105"
            if method == "eth_getBlockByNumber": return dict(number="0x100", timestamp=hex(NOW), hash="0x"+"2"*64)
            if method == "eth_getBalance": return "0x0"
            token = params[0]
            decimals = next(d for a,d in sc.registered_tokens(w).values() if a == token["to"])
            value = (decimals if token["data"] == "0x313ce567" else
                     int(w["address"],16) if token["data"] == "0x8da5cb5b" else 180_000_000 if token["to"] == CONTRACT else 0)
            return f"0x{value:064x}"
        w.pop("snapshot")
        self.assertEqual(sc.observe(w,call,NOW)["balances"]["rUSDC"],"180.000000")
        def wrong_owner(method, params):
            if method=="eth_call" and params[0]["data"]=="0x8da5cb5b": return "0x"+"0"*64
            return call(method,params)
        with self.assertRaisesRegex(ValueError,"owner"):
            sc.observe(w,wrong_owner,NOW)

    def test_declared_funds_and_funding_shortfall(self):
        w = configured()
        point = val.valuation(w["snapshot"],marks(w),w)
        self.assertEqual(Decimal(point["selected_usd"]),Decimal(200))
        self.assertEqual(point["quotes"]["rUSDC"]["declared"],True)
        self.assertEqual(Decimal(point["declared_reserve_usd"]),Decimal(180))
        self.assertEqual(Decimal(point["values_usd"]["USDC"]),Decimal(20))
        _,_,gas,signal=test_portfolio_advisor.AdvisorTests().inputs()
        result=adv.plan(point,Decimal(200),Decimal(200),"cbBTC","cbETH","balanced",signal,gas,adv.DEFAULTS,NOW)
        self.assertEqual(result["state"],"proposal")
        self.assertEqual(result["legs_cents"],{"cbBTC":8000,"cbETH":8000})
        self.assertEqual(Decimal(result["wallet_usdc_usd"]),Decimal(20))
        self.assertGreater(Decimal(result["funding_required_usd"]),Decimal(140))
        self.assertIn("Conditional",result["reason"])
        depeg=val.valuation(w["snapshot"],marks(w,"0.97"),w)
        self.assertEqual(Decimal(depeg["selected_usd"]),Decimal("194"))

    def test_existing_history_and_internal_repatriation(self):
        original=wallet(100,usdc="20",eth="0.005")
        with tempfile.TemporaryDirectory() as d, closing(val.connect(Path(d)/val.PATH)) as db:
            val.initialize(db,original)
            val.record(db,val.wallet_snapshot(original,NOW),marks(original),original,NOW)
            zero=configured(101,reserve="0")
            val.record(db,val.wallet_snapshot(zero,NOW+1),marks(zero),zero,NOW+1)
            self.assertEqual(val.projection(db,zero,NOW+1)["pending_movements"],0)
            w=configured(102)
            val.record(db,val.wallet_snapshot(w,NOW+2),marks(w),w,NOW+2)
            val.set_status(db,"ready",NOW+2)
            self.assertEqual(val.capital_reference(db,w,NOW+2)["state"],"blocked")
            val.reconcile(db,102,"180","0",NOW+2)
            reference=val.capital_reference(db,w,NOW+2)
            self.assertEqual(Decimal(reference["return_pct"]),0)
            new=configured(103,cash="100",reserve="100")
            val.record(db,val.wallet_snapshot(new,NOW+3),marks(new),new,NOW+3)
            self.assertEqual(val.capital_reference(db,new,NOW+3)["state"],"blocked")
            val.reconcile(db,103,"0","0",NOW+3)
            reference=val.capital_reference(db,new,NOW+3)
            self.assertEqual(Decimal(reference["nav_usd"]),200)
            self.assertEqual(Decimal(reference["return_pct"]),0)
            self.assertEqual(Decimal(reference["drawdown_pct"]),0)

if __name__ == "__main__":
    unittest.main()
