import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import selfcustody as wallet

ADDRESS = "0x" + "1" * 40
HASH = "0x" + "2" * 64
NOW = 1770000000


class WalletTests(unittest.TestCase):
    def call(self, method, params):
        if method == "eth_chainId":
            return "0x2105"
        if method == "eth_getBlockByNumber":
            return dict(number="0x100", timestamp=hex(NOW), hash=HASH)
        if method == "eth_getBalance":
            return hex(10**17)
        if method == "eth_call":
            token = params[0]
            is_usdc = token["to"] == wallet.NETWORKS["base"][1]
            value = (6 if is_usdc else 8) if token["data"] == "0x313ce567" else 12345678
            return "0x" + f"{value:064x}"
        raise AssertionError(method)

    def test_observation(self):
        result = wallet.observe(dict(network="base", address=ADDRESS), self.call, NOW)
        self.assertEqual(result["balances"], dict(ETH="0.100000000000000000", USDC="12.345678", cbBTC="0.12345678"))
        self.assertEqual(result["block"], 256)

    def test_wrong_chain_and_stale_block(self):
        with self.assertRaises(ValueError):
            wallet.observe(dict(network="ethereum", address=ADDRESS), self.call, NOW)
        with self.assertRaises(ValueError):
            wallet.observe(dict(network="base", address=ADDRESS), self.call, NOW+901)

    def test_exact_uint256(self):
        n = 2**256-1
        self.assertEqual(wallet.units(n, 6), str(n//1000000)+"."+str(n%1000000).zfill(6))

    def test_session_profile_and_failure(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)/"wallet"
            def run(*args):
                with contextlib.redirect_stdout(io.StringIO()):
                    return wallet.main(["--session", str(folder), *args])
            with patch.object(wallet.time, "time", return_value=NOW):
                self.assertEqual(run("init", "--network", "base", "--address", ADDRESS,
                                     "--email", "test@example.invalid", "--profile", "defensive"), 0)
                with patch.object(wallet, "rpc", side_effect=lambda url,m,p: self.call(m,p)):
                    self.assertEqual(run("update"), 0)
                old = wallet.read_state(folder)["snapshot"]
                self.assertEqual(run("set-profile", "balanced"), 0)
                with patch.object(wallet, "rpc", side_effect=OSError("secret provider error")):
                    self.assertEqual(run("update"), 1)
                state = wallet.read_state(folder)
                self.assertEqual(state["snapshot"], old)
                self.assertEqual(state["profile"], "balanced")
                self.assertEqual(len(state["profile_changes"]), 1)
                result = wallet.dashboard_wallet(folder, NOW)
                self.assertEqual(result["status"]["state"], "halted")
                public = json.dumps(result)
                for secret in (ADDRESS, "test@example.invalid", "secret provider error"):
                    self.assertNotIn(secret, public)
                self.assertFalse(result["strategy_connected"])
                self.assertFalse(result["notifications_configured"])

    def test_no_write_rpc(self):
        with self.assertRaises(ValueError):
            wallet.rpc("https://example.invalid", "eth_sendRawTransaction", [])
