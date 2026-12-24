import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import gas_reserve as gas, selfcustody as sc

NOW = 1800000000
WALLET = dict(network="base", address="0x"+"1"*40, email="recipient@example.test")


def calls(network="base", balance=10**16, fail=False):
    block = dict(number="0x10", hash="0x"+"a"*64, timestamp=hex(NOW))
    def call(method, params):
        if method == "eth_chainId": return hex(sc.NETWORKS[network][0])
        if method == "eth_getBlockByNumber": return block
        if method == "eth_getBalance":
            assert params[1] == "0x10"
            return hex(balance)
        if method == "eth_gasPrice": return hex(10**8)
        if method == "eth_call":
            assert params[0]["to"] == gas.ORACLE and params[1] == "0x10"
            if fail: raise ValueError("RPC request failed")
            v = {"0xf1c7a58b": 10**12, "0x275aedd2": 2*10**12}[params[0]["data"][:10]]
            return "0x"+format(v,"064x")
        if method == "eth_estimateGas":
            assert params[0]["value"] == "0x0"
            return hex(50000)
        raise AssertionError(method)
    return call


class GasReserve(unittest.TestCase):
    def test_base_components(self):
        snap = gas.observe(WALLET,calls(),NOW,gas.DEFAULTS)
        self.assertEqual(snap["per_tx_eth"],sc.units(33*10**12,18))
        self.assertEqual(snap["budget_eth"],sc.units(60*33*10**12,18))
        self.assertEqual(snap["state"],"sufficient")

    def test_ethereum_and_arbitrum(self):
        for network, units in (("ethereum",300000),("arbitrum",350000)):
            snap = gas.observe(dict(WALLET,network=network),calls(network),NOW,gas.DEFAULTS)
            self.assertEqual(snap["per_tx_eth"],sc.units(units*10**8,18))

    def test_minimum_and_exact_boundary(self):
        config = dict(gas.DEFAULTS,min_wei=10**17)
        for balance,state in ((10**17,"sufficient"),(10**17-1,"insufficient")):
            snap = gas.observe(WALLET,calls(balance=balance),NOW,config)
            self.assertEqual(snap["state"],state)
            self.assertEqual(snap["shortfall_eth"],sc.units(10**17-balance,18))

    def test_wrong_chain_and_oracle_failure(self):
        with self.assertRaises(ValueError):
            gas.observe(WALLET,calls("ethereum"),NOW,gas.DEFAULTS)
        with self.assertRaises(ValueError):
            gas.observe(WALLET,calls(fail=True),NOW,gas.DEFAULTS)

    def test_transition_and_retry(self):
        sent=[]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"gas.json"
            saved=dict(sender="sender@example.test",identity=gas.identity(WALLET),
                       config=gas.DEFAULTS.copy(),pending=None,last_notified=None)
            saved["snapshot"]=gas.observe(WALLET,calls(),NOW,gas.DEFAULTS)
            send=lambda msg,program: sent.append(msg)
            gas.notify(path,saved,NOW,"mock",send)
            self.assertEqual(len(sent),0)
            saved["snapshot"]=gas.observe(WALLET,calls(balance=0),NOW,gas.DEFAULTS)
            def fail(msg,program):
                sent.append(msg)
                raise OSError("mail down")
            with self.assertRaises(OSError):
                gas.notify(path,saved,NOW,"mock",fail)
            saved=json.loads(path.read_text())
            gas.notify(path,saved,NOW,"mock",send)
            self.assertEqual(sent[0]["Message-ID"],sent[1]["Message-ID"])
            gas.notify(path,saved,NOW,"mock",send)
            self.assertEqual(len(sent),2)
            saved["snapshot"]=gas.observe(WALLET,calls(),NOW,gas.DEFAULTS)
            gas.notify(path,saved,NOW,"mock",send)
            gas.notify(path,saved,NOW,"mock",send)
            self.assertEqual(len(sent),3)
            self.assertIn("restored",sent[2]["Subject"])

    def test_rpc_failure_retains_snapshot_without_mail(self):
        snap=gas.observe(WALLET,calls(),NOW,gas.DEFAULTS)
        saved=dict(snapshot=snap,config=gas.DEFAULTS,sender="sender@example.test",
                   status=dict(state="ready"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(sc,"provider_poll",
                side_effect=sc.ObservationFailure("mock","eth_call","RPC request failed",[])), patch.object(gas,"notify") as notify:
            self.assertEqual(gas.update(Path(tmp)/"gas.json",saved,WALLET,NOW,"mock"),1)
            self.assertEqual(saved["snapshot"],snap)
            self.assertEqual(gas.projection(saved,NOW)["state"],"unavailable")
            notify.assert_not_called()

    def test_projection_excludes_identity_and_mail(self):
        saved=dict(identity=gas.identity(WALLET),sender="sender@example.test",
                   config=gas.DEFAULTS,status=dict(state="ready"),
                   snapshot=gas.observe(WALLET,calls(),NOW,gas.DEFAULTS))
        public=gas.projection(saved,NOW)
        self.assertNotIn("example.test",json.dumps(public))
        self.assertNotIn(WALLET["address"],json.dumps(public))
        self.assertEqual(gas.projection(saved,NOW+3600)["state"],"unavailable")
