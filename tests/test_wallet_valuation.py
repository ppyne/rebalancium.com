from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from scripts import wallet_valuation as val

NOW=1800000000

def wallet(block=100,usdc="100",eth="1",btc="0",network="base"):
    balances={k:"0" for k in val.quote_keys(network)}
    balances.update(USDC=usdc,ETH=eth,cbBTC=btc)
    return dict(network=network,address="0x"+"1"*40,email="private@example.test",
                bitcoin_token="cbBTC",ethereum_token="cbETH",
                status=dict(state="ready"),snapshot=dict(block=block,block_hash="0x"+f"{block:064x}",
                    timestamp=NOW+block-100,balances=balances))

def prices(w,eth="100",usdc="1",btc="10000"):
    return {k:dict(price_usd=p,timestamp=w["snapshot"]["timestamp"])
            for k,p in dict(ETH=eth,USDC=usdc,cbBTC=btc).items()}

class ValuationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/val.PATH
        self.db=val.connect(self.path)
        self.addCleanup(self.db.close)
        val.initialize(self.db,wallet())

    def observe(self,w,price=None):
        now=w["snapshot"]["timestamp"]
        val.record(self.db,val.wallet_snapshot(w,now),prices(w) if price is None else price,w,now)
        val.set_status(self.db,"ready",now)
        return val.projection(self.db,w,now)

    def test_baseline_and_price_gain(self):
        w=wallet()
        p=self.observe(w)
        self.assertEqual(p["baseline_usd"],"200")
        self.assertEqual(p["latest"]["selected_usd"],"100")
        self.assertEqual(p["latest"]["gas_usd"],"100")
        w=wallet(101)
        p=self.observe(w,prices(w,eth="110"))
        self.assertEqual(p["pending_movements"],0)
        self.assertEqual(p["estimated_pnl_usd"],"10")

    def test_deposit_withdrawal_and_internal_reconciliation(self):
        self.observe(wallet())
        w=wallet(101,usdc="150")
        p=self.observe(w)
        self.assertEqual(p["pending_movements"],1)
        self.assertIsNone(p["estimated_pnl_usd"])
        self.assertEqual(p["movements"][0]["kind"],"inflow_candidate")
        val.reconcile(self.db,101,"50","0",NOW)
        self.assertEqual(val.projection(self.db,w,NOW+1)["estimated_pnl_usd"],"0")
        w=wallet(102,usdc="130")
        p=self.observe(w)
        self.assertEqual(p["movements"][0]["kind"],"outflow_candidate")
        val.reconcile(self.db,102,"0","20",NOW)
        w=wallet(103,usdc="30",btc="0.01")
        p=self.observe(w)
        self.assertEqual(p["movements"][0]["kind"],"mixed")
        self.assertIsNone(p["estimated_pnl_usd"])
        val.reconcile(self.db,103,"0","0",NOW)
        self.assertEqual(val.projection(self.db,w,NOW+3)["estimated_pnl_usd"],"0.00")
        with self.assertRaises(ValueError):
            val.reconcile(self.db,103,"0","0",NOW)

    def test_unitized_peak_and_cash_flows(self):
        self.observe(wallet())
        w=wallet(101)
        p=self.observe(w,prices(w,usdc="1.2"))
        self.assertEqual(Decimal(p["capital_reference"]["return_pct"]),Decimal(20))
        w=wallet(102,usdc="50")
        self.observe(w,prices(w,usdc="1.2"))
        val.reconcile(self.db,102,"0","60",NOW)
        ref=val.projection(self.db,w,NOW+2)["capital_reference"]
        self.assertEqual(Decimal(ref["return_pct"]),Decimal(20))
        self.assertEqual(Decimal(ref["peak_usd"]),Decimal(60))
        w=wallet(103,usdc="50")
        p=self.observe(w,prices(w,usdc="1.08"))
        self.assertAlmostEqual(float(p["capital_reference"]["drawdown_pct"]),10)
        w=wallet(104,usdc="100")
        self.observe(w,prices(w,usdc="1.08"))
        val.reconcile(self.db,104,"54","0",NOW)
        ref=val.projection(self.db,w,NOW+4)["capital_reference"]
        self.assertAlmostEqual(float(ref["drawdown_pct"]),10)
        self.assertAlmostEqual(float(ref["peak_usd"]),120)

    def test_mixed_flow_requires_explicit_selected_amount(self):
        self.observe(wallet())
        w=wallet(101,usdc="50",eth="0.999")
        self.observe(w)
        val.reconcile(self.db,101,"0","50",NOW)
        ref=val.projection(self.db,w,NOW+1)["capital_reference"]
        self.assertEqual(ref["ambiguous_block"],101)
        val.reconcile(self.db,101,"0","50",NOW,True,"0","50")
        ref=val.projection(self.db,w,NOW+1)["capital_reference"]
        self.assertEqual(Decimal(ref["drawdown_pct"]),0)
        self.assertEqual(Decimal(ref["peak_usd"]),50)
        self.assertEqual(ref["revision"],2)

    def test_legacy_reconciliation_no_new_table(self):
        self.observe(wallet())
        w=wallet(101,usdc="50")
        self.observe(w)
        self.db.execute("INSERT INTO reconciliations(block,recorded,deposit,withdrawal) VALUES (101,?, '0','50')",(NOW,))
        self.assertFalse(val.details_table(self.db))
        ref=val.projection(self.db,w,NOW+1)["capital_reference"]
        self.assertEqual(Decimal(ref["peak_usd"]),50)

    def test_finalized_microcredit_and_provisional(self):
        from scripts import transaction_ledger as journal
        folder=self.path.parent
        self.observe(wallet())
        w=wallet(101,usdc="100.001")
        self.observe(w)
        self.db.commit()
        with closing(val.connect(folder/journal.PATH)) as jdb, jdb:
            journal.initialize(jdb,w,dict(block=100,block_hash="0x"+"0"*64))
            journal.save(jdb,"status",dict(state="catching_up",observed_at=NOW+1,finalized=101))
        ref=val.projection(self.db,w,NOW+1,folder)["capital_reference"]
        self.assertEqual(ref["state"],"ready")
        self.assertEqual(ref["provisional_count"],1)
        self.assertEqual(Decimal(ref["return_pct"]),0)
        self.assertIsNone(val.projection(self.db,w,NOW+1,folder)["estimated_pnl_usd"])
        self.assertEqual(val.reconcile_micro(self.db,folder,w,NOW+1),0)
        tx=dict(hash="0x"+"a"*64,wallet_originated=False,deltas={"USDC":"0.001"},
                transfers=[dict(asset="USDC",direction="in")])
        with closing(val.connect(folder/journal.PATH)) as jdb,jdb:
            journal.save(jdb,"cursor",dict(block=101,hash="0x"+"1"*64))
            journal.save(jdb,"status",dict(state="ready",observed_at=NOW+1,finalized=101))
            jdb.execute("INSERT INTO transactions VALUES (?,101,0,?)",(tx["hash"],json.dumps(tx)))
        self.assertEqual(val.reconcile_micro(self.db,folder,w,NOW+1),1)
        self.assertEqual(val.reconcile_micro(self.db,folder,w,NOW+1),0)
        result=val.projection(self.db,w,NOW+1,folder)
        self.assertEqual(result["pending_movements"],0)
        self.assertEqual(Decimal(result["confirmed_deposits_usd"]),Decimal("0.001"))
        self.assertEqual(Decimal(result["estimated_pnl_usd"]),0)
        self.assertEqual(result["capital_reference"]["auto_microcredits"],1)

    def test_microcredit_limits_and_covered_mismatch(self):
        from scripts import transaction_ledger as journal
        self.observe(wallet())
        w=wallet(101,usdc="100.02")
        self.observe(w)
        self.db.commit()
        folder=self.path.parent
        with closing(val.connect(folder/journal.PATH)) as jdb,jdb:
            journal.initialize(jdb,w,dict(block=100,block_hash="0x"+"0"*64))
            journal.save(jdb,"status",dict(state="catching_up",observed_at=NOW+1,finalized=101))
        self.assertEqual(val.projection(self.db,w,NOW+1,folder)["capital_reference"]["state"],"blocked")
        val.reconcile(self.db,101,"0.02","0",NOW)
        w=wallet(102,usdc="100.021")
        self.observe(w)
        with closing(val.connect(folder/journal.PATH)) as jdb,jdb:
            journal.save(jdb,"cursor",dict(block=102,hash="0x"+"1"*64))
            journal.save(jdb,"status",dict(state="ready",observed_at=NOW+2,finalized=102))
        self.assertEqual(val.reconcile_micro(self.db,folder,w,NOW+2),0)
        self.assertEqual(val.projection(self.db,w,NOW+2,folder)["capital_reference"]["state"],"blocked")

    def test_missing_prices_and_zero_holdings(self):
        self.observe(wallet())
        w=wallet(101,usdc="150")
        p=self.observe(w,{})
        self.assertIsNone(p["latest"]["total_usd"])
        self.assertEqual(set(p["latest"]["missing"]),{"ETH","USDC"})
        self.assertEqual(p["pending_movements"],1)
        self.assertIsNone(p["estimated_pnl_usd"])
        # Retry same block, no duplicated movement.
        p=self.observe(w)
        self.assertEqual(p["pending_movements"],1)
        self.assertEqual(len(p["movements"]),1)
        self.assertEqual(p["latest"]["total_usd"],"250")

    def test_quote_identity_timestamp_and_stablecoin(self):
        keys=val.quote_keys("base")
        raw={keys["USDC"]:dict(price="0.98",timestamp=NOW,confidence="0.9"),
             keys["ETH"]:dict(price="100",timestamp=NOW-3601),
             keys["cbBTC"]:dict(price="10000",timestamp=NOW,confidence="0.1"),
             "coingecko:bitcoin":dict(price="10000",timestamp=NOW)}
        self.assertEqual(val.quotes("base",raw,NOW),{"USDC":dict(price_usd="0.98",timestamp=NOW)})

    def test_price_outage_preserves_movement(self):
        self.observe(wallet())
        w=wallet(101,usdc="110")
        def unavailable(keys):
            raise OSError("down")
        self.assertEqual(val.update(self.db,w,NOW+1,unavailable),1)
        p=val.projection(self.db,w,NOW+1)
        self.assertEqual(p["pending_movements"],1)
        self.assertEqual(p["state"],"partial")
        self.assertIsNone(p["latest"]["total_usd"])

    def test_reorg_and_stale_fail_closed(self):
        w=wallet()
        self.observe(w)
        w["snapshot"]["block_hash"]="0x"+"2"*64
        with self.assertRaises(ValueError):
            self.observe(w)
        p=val.projection(self.db,w,NOW+3601)
        self.assertEqual(p["state"],"unavailable")
        self.assertIsNone(p["estimated_pnl_usd"])

    def test_privacy_and_correction(self):
        self.observe(wallet())
        w=wallet(101,usdc="125")
        self.observe(w)
        val.reconcile(self.db,101,"24","0",NOW)
        val.reconcile(self.db,101,"25","0",NOW+1,True)
        p=val.projection(self.db,w,NOW+1)
        self.assertEqual(p["estimated_pnl_usd"],"0")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM reconciliations").fetchone()[0],2)
        self.assertNotIn(w["address"],json.dumps(p))
        self.assertNotIn(w["email"],json.dumps(p))
