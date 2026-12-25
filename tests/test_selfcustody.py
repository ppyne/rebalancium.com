import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from http.client import IncompleteRead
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
            decimals = next(d for c,d in wallet.tokens("base").values() if c == token["to"])
            value = decimals if token["data"] == "0x313ce567" else 12345678
            return "0x" + f"{value:064x}"
        raise AssertionError(method)

    def test_observation(self):
        result = wallet.observe(dict(network="base", address=ADDRESS), self.call, NOW)
        self.assertEqual(result["balances"], dict(ETH="0.100000000000000000", USDC="12.345678", cbBTC="0.12345678", WBTC="0.12345678", WETH="0.000000000012345678", cbETH="0.000000000012345678", **{"WBTC-legacy":"0.12345678"}))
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
                state = wallet.read_state(folder)
                self.assertEqual(wallet.asset_preferences(state), ("WBTC", "WETH"))
                old = state["snapshot"]
                self.assertEqual(run("set-assets", "--bitcoin-token", "cbBTC", "--ethereum-token", "cbETH"), 0)
                self.assertEqual(wallet.asset_preferences(wallet.read_state(folder)), ("cbBTC", "cbETH"))
                self.assertEqual(len(wallet.read_state(folder)["asset_changes"]), 1)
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

    def test_legacy_config_and_incomplete_snapshot(self):
        state = dict(network="base", profile="defensive", initial_profile="defensive",
                     profile_changes=[], status={"state":"ready"},
                     snapshot=dict(timestamp=NOW, balances={"ETH":"1", "USDC":"2", "cbBTC":"0"}))
        result = wallet.projection(state, NOW)
        self.assertEqual((result["bitcoin_token"], result["ethereum_token"]), ("cbBTC", "ETH"))
        self.assertTrue(result["stale"])
        self.assertFalse(result["native_eth_reserved_only"])
        self.assertIn("WBTC", result["observed_assets"])
        self.assertNotIn("WBTC", result["snapshot"]["balances"])
        self.assertNotEqual(result["token_contracts"]["WBTC"], result["token_contracts"]["WBTC-legacy"])

    def test_base_probe_fallback(self):
        calls = []
        def mock(url, method, params):
            calls.append((url, method))
            if url == wallet.NETWORKS["base"][2]:
                raise HTTPError(url, 403, "secret text", {}, None)
            return self.call(method, params)
        with patch.object(wallet, "rpc", side_effect=mock):
            snapshot, status = wallet.provider_poll(dict(network="base", address=ADDRESS), NOW)
        self.assertEqual(status["provider"], "Base official")
        self.assertEqual(status["fallback_attempts"][0]["reason"], "HTTP 403")
        self.assertEqual(calls[0], (wallet.NETWORKS["base"][2], "eth_chainId"))
        self.assertTrue(all(url == wallet.BASE_FALLBACK for url, _ in calls[1:]))
        self.assertEqual(snapshot["balances"]["USDC"], "12.345678")
        self.assertNotIn("secret", json.dumps(status))

    def test_no_fallback_after_probe_or_custom_failure(self):
        calls = []
        def mock(url, method, params):
            calls.append((url, method))
            return "0x1" if method == "eth_chainId" else self.call(method, params)
        with patch.object(wallet, "rpc", side_effect=mock):
            with self.assertRaisesRegex(wallet.ObservationFailure, "RPC chain mismatch"):
                wallet.provider_poll(dict(network="base", address=ADDRESS), NOW)
        self.assertEqual(len(calls), 1)
        with patch.object(wallet, "rpc", side_effect=HTTPError("https://secret.invalid/key", 403, "secret", {}, None)) as rpc:
            with self.assertRaisesRegex(wallet.ObservationFailure, "custom: eth_chainId: HTTP 403") as ctx:
                wallet.provider_poll(dict(network="base", address=ADDRESS), NOW, "https://secret.invalid/key")
            self.assertEqual(rpc.call_count, 1)
            self.assertNotIn("secret", str(ctx.exception))

    def test_no_fallback_after_balance_failure(self):
        def mock(url, method, params):
            if method == "eth_getBalance":
                raise OSError("private RPC detail")
            return self.call(method, params)
        with patch.object(wallet, "rpc", side_effect=mock) as rpc:
            with self.assertRaisesRegex(wallet.ObservationFailure, "eth_getBalance: network or I/O failure"):
                wallet.provider_poll(dict(network="base", address=ADDRESS), NOW)
            self.assertTrue(all(c.args[0] == wallet.NETWORKS["base"][2] for c in rpc.call_args_list))

    def rpc_response(self, value):
        return io.BytesIO(json.dumps(dict(jsonrpc="2.0", id=1, result=value)).encode())

    def test_large_receipt_is_not_truncated(self):
        receipt=dict(transactionHash=HASH,blockHash=HASH,blockNumber="0x100",
                     status="0x1",transactionIndex="0x0",logs=[{"data":"0x"+"ab"*40000}],
                     **{"from":ADDRESS,"to":ADDRESS})
        body=self.rpc_response(receipt)
        self.assertGreater(len(body.getvalue()),wallet.RPC_DEFAULT_LIMIT)
        with patch.object(wallet,"urlopen",return_value=body):
            self.assertEqual(wallet.rpc("https://example.invalid","eth_getTransactionReceipt",[HASH]),receipt)

    def test_bounded_response_and_sanitized_errors(self):
        with patch.object(wallet,"urlopen",return_value=io.BytesIO(b"x"*(wallet.RPC_DEFAULT_LIMIT+1))):
            with self.assertRaisesRegex(ValueError,"RPC response exceeds size limit"):
                wallet.rpc("https://example.invalid","eth_chainId",[])
        with patch.dict(wallet.RPC_LIMITS,{"eth_getLogs":16}):
            with patch.object(wallet,"urlopen",return_value=io.BytesIO(b"x"*17)):
                with self.assertRaisesRegex(ValueError,"RPC response exceeds size limit"):
                    wallet.rpc("https://example.invalid","eth_getLogs",[{}])
        with patch.object(wallet,"urlopen",return_value=io.BytesIO(b'{"private":"secret"')):
            with self.assertRaisesRegex(ValueError,"Malformed RPC JSON") as ctx:
                wallet.rpc("https://example.invalid","eth_getTransactionReceipt",[HASH])
            self.assertNotIn("secret",wallet.safe_error(ctx.exception))

    def test_unavailable_and_invalid_rpc_objects(self):
        for method,value,reason in (
            ("eth_getTransactionReceipt",None,"RPC receipt unavailable"),
            ("eth_getTransactionReceipt",{},"Invalid transaction receipt"),
            ("eth_getTransactionByHash",None,"RPC transaction unavailable"),
            ("eth_getBlockByNumber",None,"RPC block unavailable"),
            ("eth_getLogs",{},"Invalid log response"),
        ):
            with self.subTest(method=method,value=value), patch.object(wallet,"urlopen",return_value=self.rpc_response(value)):
                with self.assertRaisesRegex(ValueError,reason) as ctx:
                    wallet.rpc("https://example.invalid",method,[])
                self.assertEqual(wallet.safe_error(ctx.exception),reason)

    def test_truncated_transport_and_wrong_envelope(self):
        class Truncated(io.BytesIO):
            def read(self,*args):
                raise IncompleteRead(b"private contents",100)
        with patch.object(wallet,"urlopen",return_value=Truncated()):
            with self.assertRaisesRegex(ValueError,"RPC response truncated"):
                wallet.rpc("https://example.invalid","eth_getTransactionReceipt",[HASH])
        with patch.object(wallet,"urlopen",return_value=io.BytesIO(b'{"jsonrpc":"2.0","id":true,"result":"0x1"}')):
            with self.assertRaisesRegex(ValueError,"Invalid RPC envelope"):
                wallet.rpc("https://example.invalid","eth_chainId",[])

    def test_no_write_rpc(self):
        with self.assertRaises(ValueError):
            wallet.rpc("https://example.invalid", "eth_sendRawTransaction", [])
