#!/usr/bin/env python3
"""Read-only EVM wallet observation and prospective profile preferences."""
import argparse
import fcntl
from http.client import IncompleteRead, HTTPException
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

if __package__:
    from .paper_session import NAMES, atomic_json, stamp
else:
    from paper_session import NAMES, atomic_json, stamp

NETWORKS = {
    "base": (8453, "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "https://base-rpc.publicnode.com"),
    "ethereum": (1, "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", None),
    "arbitrum": (42161, "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "https://arb1.arbitrum.io/rpc"),
}
CBBTC = "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf"
# Contract identity is chain-specific, never inferred from a ticker.
# Base WBTC uses the LayerZero representation; the older Base contract
# is tracked separately to avoid silently hiding balances.
TOKEN_CONTRACTS = {
    "base": {
        "WBTC": ("0x0555E30da8f98308EdB960aa94C0Db47230d2B9c", 8),
        "WBTC-legacy": ("0x1ceA84203673764244E05693e42E6Ace62bE9BA5", 8),
        "WETH": ("0x4200000000000000000000000000000000000006", 18),
        "cbETH": ("0x2Ae3F1Ec7F1F5012CFEab0185bfc7aa3cf0DEc22", 18),
    },
    "ethereum": {
        "WBTC": ("0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599", 8),
        "WETH": ("0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2", 18),
        "cbETH": ("0xBe9895146f7AF43049ca1c1AE358B0541Ea49704", 18),
    },
    "arbitrum": {
        "WBTC": ("0x2f2a2543B76A4166549F7aaB2e75Bef0aefC5B0f", 8),
        "WETH": ("0x82aF49447D8a07e3bd95BD0d56f35241523fBab1", 18),
        "cbETH": ("0x1DEBd73E752bEaF79865Fd6446b0c970EaE7732f", 18),
    },
}
BTC_CHOICES = ("WBTC", "cbBTC")
ETH_CHOICES = ("WETH", "cbETH")


def tokens(network):
    return {"USDC": (NETWORKS[network][1], 6), "cbBTC": (CBBTC, 8),
            **TOKEN_CONTRACTS[network]}


def registered_tokens(state):
    registry = tokens(state["network"])
    contract = state.get("reserve_contract")
    if contract is not None:
        if (state["network"] != "base" or not isinstance(contract, str)
                or not re.fullmatch(r"0x[0-9a-fA-F]{40}", contract)
                or int(contract, 16) == 0 or contract.lower() == state["address"].lower()
                or contract.lower() in {a.lower() for a, _ in registry.values()}):
            raise ValueError("Invalid rUSDC reserve contract")
        registry["rUSDC"] = (contract, 6)
    return registry


def asset_preferences(state):
    # Old sessions have no asset selection. Preserve the observed legacy
    # pair until explicitly changed; do not imply an automatic conversion.
    btc = state.get("bitcoin_token", "cbBTC")
    eth = state.get("ethereum_token", "ETH")
    if btc not in BTC_CHOICES or eth not in (*ETH_CHOICES, "ETH"):
        raise ValueError("Invalid asset preferences")
    return btc, eth


def asset_arguments(parser, defaults=False):
    parser.add_argument("--bitcoin-token", choices=BTC_CHOICES,
                        default="WBTC" if defaults else None)
    parser.add_argument("--ethereum-token", choices=ETH_CHOICES,
                        default="WETH" if defaults else None)


MAX_AGE = 900
METHODS = {"eth_chainId", "eth_getBlockByNumber", "eth_getBalance", "eth_call", "eth_gasPrice", "eth_estimateGas", "eth_getLogs", "eth_getTransactionReceipt", "eth_getTransactionByHash"}
# Bound untrusted responses by RPC method. Complex receipts and log lists
# can legitimately exceed the small scalar-response limit.
RPC_DEFAULT_LIMIT = 64 * 1024
RPC_LIMITS = {
    "eth_getTransactionReceipt": 8 * 1024 * 1024,
    "eth_getLogs": 8 * 1024 * 1024,
    "eth_getTransactionByHash": 2 * 1024 * 1024,
    "eth_getBlockByNumber": 2 * 1024 * 1024,
}
# Fail over only during chain-ID probing, before sending a wallet address.
BASE_FALLBACK = "https://mainnet.base.org"
SAFE_VALIDATION = {
    "RPC chain mismatch", "Invalid RPC quantity", "Invalid ERC-20 response",
    "Invalid block hash", "Block timestamp outside freshness limits",
    "Unexpected token decimals", "Block changed during observation",
    "RPC block moved backwards", "RPC request failed", "Invalid RPC response",
    "HTTPS RPC required", "RPC response exceeds size limit",
    "RPC response truncated", "Malformed RPC JSON", "Invalid RPC envelope",
    "RPC receipt unavailable", "RPC transaction unavailable", "RPC block unavailable",
    "Invalid transaction receipt", "Invalid transaction response", "Invalid block response",
    "Invalid log response", "RPC transport failure", "rUSDC owner does not match monitored wallet",
}
RPC_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


class ObservationFailure(ValueError):
    def __init__(self, provider, stage, reason, attempts):
        super().__init__(f"{provider}: {stage}: {reason}")
        self.provider = provider
        self.stage = stage
        self.reason = reason
        self.attempts = attempts


def safe_error(exc):
    # Never include arbitrary server responses, URLs, credentials or addresses.
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}" if type(exc.code) is int else "HTTP failure"
    if isinstance(exc, TimeoutError):
        return "request timed out"
    if isinstance(exc, URLError):
        return "network connection failed"
    if isinstance(exc, OSError):
        return "network or I/O failure"
    if isinstance(exc, ValueError) and str(exc) in SAFE_VALIDATION:
        return str(exc)
    return "invalid or incomplete RPC response"


def provider_poll(state, now, override=None, observer=None):
    network = state["network"]
    default = NETWORKS[network][2]
    if override is not None:
        candidates = [("custom", override)]
    elif network == "base":
        candidates = [("PublicNode", default), ("Base official", BASE_FALLBACK)]
    else:
        candidates = [("network default", default)]
    attempts = []
    for provider, url in candidates:
        stage = "eth_chainId"
        try:
            if not url or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
                raise ValueError("HTTPS RPC required")
            probe = rpc(url, "eth_chainId", [])
        except RPC_ERRORS as exc:
            reason = safe_error(exc)
            attempts.append(dict(provider=provider, stage=stage, reason=reason))
            continue
        # A wrong chain is a configuration/security fault, not a reason to
        # silently switch providers. Later failures also halt this poll.
        def call(method, params):
            nonlocal stage
            stage = method
            if method == "eth_call" and observer is None:
                symbol = next((name for name, (contract, _) in registered_tokens(state).items()
                               if contract == params[0]["to"]), "registered token")
                stage += " " + symbol
                stage += " decimals" if params[0]["data"] == "0x313ce567" else " balance"
            return probe if method == "eth_chainId" else rpc(url, method, params)
        try:
            snapshot = (observer or observe)(state, call, now)
            return snapshot, dict(state="ready", observed_at=stamp(now), provider=provider,
                                  fallback_attempts=attempts)
        except RPC_ERRORS as exc:
            raise ObservationFailure(provider, stage, safe_error(exc), attempts) from None
    raise ObservationFailure(provider, stage, reason, attempts) from None


def rpc(url, method, params):
    if method not in METHODS:
        raise ValueError("RPC method not permitted")
    req = Request(url, data=json.dumps(dict(jsonrpc="2.0", id=1, method=method,
                                           params=params)).encode(),
                  headers={"Content-Type": "application/json", "User-Agent": "Rebalancium/0.31.1", "Accept": "application/json"})
    limit = RPC_LIMITS.get(method, RPC_DEFAULT_LIMIT)
    try:
        with urlopen(req, timeout=15) as response:
            # Read one extra byte to detect rather than silently truncate.
            body = response.read(limit + 1)
    except IncompleteRead:
        raise ValueError("RPC response truncated") from None
    except HTTPException:
        raise ValueError("RPC transport failure") from None
    if len(body) > limit:
        raise ValueError("RPC response exceeds size limit")
    try:
        result = json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("Malformed RPC JSON") from None
    if (not isinstance(result, dict) or result.get("jsonrpc") != "2.0"
            or type(result.get("id")) is not int or result["id"] != 1):
        raise ValueError("Invalid RPC envelope")
    if "result" not in result or "error" in result:
        raise ValueError("RPC request failed")
    value = result["result"]
    objects = {
        "eth_getTransactionReceipt": ("RPC receipt unavailable", "Invalid transaction receipt",
            {"transactionHash","blockHash","blockNumber","status","transactionIndex","logs","from","to"}),
        "eth_getTransactionByHash": ("RPC transaction unavailable", "Invalid transaction response",
            {"hash","blockHash","blockNumber","value","from","to"}),
        "eth_getBlockByNumber": ("RPC block unavailable", "Invalid block response",
            {"number","hash","timestamp"}),
    }
    if method in objects:
        unavailable, invalid, required = objects[method]
        if value is None:
            raise ValueError(unavailable)
        if not isinstance(value, dict) or not required <= value.keys():
            raise ValueError(invalid)
        if method == "eth_getTransactionReceipt" and not isinstance(value["logs"], list):
            raise ValueError(invalid)
    elif method == "eth_getLogs" and not isinstance(value, list):
        raise ValueError("Invalid log response")
    return value


def quantity(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)", value):
        raise ValueError("Invalid RPC quantity")
    return int(value, 16)


def word(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        raise ValueError("Invalid ERC-20 response")
    return int(value, 16)


def units(value, decimals):
    whole, fraction = divmod(value, 10**decimals)
    return f"{whole}.{fraction:0{decimals}d}"


def observe(state, call, now):
    chain, _, _ = NETWORKS[state["network"]]
    if quantity(call("eth_chainId", [])) != chain:
        raise ValueError("RPC chain mismatch")
    block = call("eth_getBlockByNumber", ["latest", False])
    tag, block_hash = block["number"], block["hash"]
    number, timestamp = quantity(tag), quantity(block["timestamp"])
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", block_hash):
        raise ValueError("Invalid block hash")
    if not -120 <= now - timestamp <= MAX_AGE:
        raise ValueError("Block timestamp outside freshness limits")
    address = state["address"]
    balances = {"ETH": units(quantity(call("eth_getBalance", [address, tag])), 18)}
    for symbol, (contract, decimals) in registered_tokens(state).items():
        def token(data):
            return word(call("eth_call", [dict(to=contract, data=data), tag]))
        if token("0x313ce567") != decimals:
            raise ValueError("Unexpected token decimals")
        if symbol == "rUSDC" and token("0x8da5cb5b") != int(address, 16):
            raise ValueError("rUSDC owner does not match monitored wallet")
        balances[symbol] = units(token("0x70a08231" + address[2:].lower().rjust(64, "0")), decimals)
    check = call("eth_getBlockByNumber", [tag, False])
    if check["hash"] != block_hash or check["number"] != tag:
        raise ValueError("Block changed during observation")
    previous = state.get("snapshot")
    if previous and number < previous["block"]:
        raise ValueError("RPC block moved backwards")
    return dict(block=number, block_hash=block_hash, timestamp=timestamp,
                observed_at=now, balances=balances)


def read_state(folder):
    state = json.loads((folder / "wallet.json").read_text())
    if (state["schema"] != 1 or state["network"] not in NETWORKS or
            state["profile"] not in NAMES or
            not re.fullmatch(r"0x[0-9a-fA-F]{40}", state["address"])):
        raise ValueError("Invalid wallet session")
    asset_preferences(state)
    registered_tokens(state)
    return state


def projection(state, now):
    snapshot = state.get("snapshot")
    btc, eth = asset_preferences(state)
    registry = registered_tokens(state)
    observed_assets = ["ETH", *registry]
    # Explicit allowlist: never publish wallet address, recipient or RPC credentials.
    return dict(mode="selfcustody_read_only", network=state["network"],
                profile=state["profile"], initial_profile=state["initial_profile"],
                profile_changes=state["profile_changes"],
                reserve="USDC", declared_reserve="rUSDC" if "rUSDC" in registry else None, bitcoin_token=btc, ethereum_token=eth,
                gas_token="ETH", native_eth_reserved_only=eth != "ETH",
                asset_changes=state.get("asset_changes", []),
                token_contracts={symbol: contract for symbol, (contract, _) in registry.items()},
                notifications_configured=False,
                status=state["status"], strategy_connected=False,
                snapshot=snapshot, stale=(snapshot is None or
                not -120 <= now - snapshot["timestamp"] <= MAX_AGE or
                not all(asset in snapshot["balances"] for asset in observed_assets)),
                observed_assets=observed_assets)


def dashboard_wallet(folder, now):
    try:
        if __package__:
            from .gas_reserve import dashboard_gas
            from .wallet_valuation import dashboard_valuation
            from .transaction_ledger import dashboard_ledger
            from .portfolio_advisor import dashboard_advisor
        else:
            from gas_reserve import dashboard_gas
            from wallet_valuation import dashboard_valuation
            from transaction_ledger import dashboard_ledger
            from portfolio_advisor import dashboard_advisor
        valuation=dashboard_valuation(folder, now)
        gas=dashboard_gas(folder, now)
        return dict(name=folder.name, available=True, gas=gas, advisor=dashboard_advisor(folder, now, valuation, gas),
                    valuation=valuation, ledger=dashboard_ledger(folder, now, valuation.get("movements", [])),
                    **projection(read_state(folder), now))
    except (OSError, ValueError, KeyError, TypeError):
        return dict(name=folder.name, available=False, error="Wallet session unavailable")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init")
    init.add_argument("--network", choices=NETWORKS, required=True)
    init.add_argument("--address", required=True)
    init.add_argument("--email", required=True)
    init.add_argument("--profile", choices=NAMES, required=True)
    asset_arguments(init, defaults=True)
    asset_arguments(sub.add_parser("set-assets"))
    sub.add_parser("set-reserve").add_argument("contract", help="Locally verified deployed rUSDC contract on Base")
    sub.add_parser("status")
    sub.add_parser("update")
    sub.add_parser("set-profile").add_argument("profile", choices=NAMES)
    args = parser.parse_args(argv)
    folder = args.session
    now = int(time.time())
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.stat().st_mode & 0o077:
            raise ValueError("Wallet session directory must be private (chmod 700)")
        path = folder / "wallet.json"
        with (folder / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.action == "init":
                if path.exists():
                    raise ValueError("Wallet session already exists")
                if not re.fullmatch(r"0x[0-9a-fA-F]{40}", args.address):
                    raise ValueError("Invalid EVM address")
                if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", args.email):
                    raise ValueError("Invalid notification email")
                state = dict(schema=1, network=args.network, address=args.address,
                             email=args.email, profile=args.profile, initial_profile=args.profile, profile_changes=[],
                             created_at=now, bitcoin_token=args.bitcoin_token, ethereum_token=args.ethereum_token,
                             asset_changes=[], snapshot=None, status=dict(state="waiting", observed_at=stamp(now)))
            else:
                state = read_state(folder)
            failed = False
            if args.action == "set-profile" and state["profile"] != args.profile:
                state["profile_changes"].append([stamp(now), args.profile])
                state["profile"] = args.profile
            elif args.action == "set-assets":
                if args.bitcoin_token is None and args.ethereum_token is None:
                    raise ValueError("Specify at least one asset preference")
                btc, eth = asset_preferences(state)
                new_btc, new_eth = args.bitcoin_token or btc, args.ethereum_token or eth
                if (new_btc, new_eth) != (btc, eth):
                    state.setdefault("asset_changes", []).append(dict(
                        timestamp=stamp(now), previous_bitcoin=btc, previous_ethereum=eth,
                        bitcoin_token=new_btc, ethereum_token=new_eth))
                    state.update(bitcoin_token=new_btc, ethereum_token=new_eth)
            elif args.action == "set-reserve":
                contract = args.contract.lower()
                if state.get("reserve_contract") and state["reserve_contract"] != contract:
                    raise ValueError("rUSDC contract already bound; use a new session to change it")
                if not state.get("reserve_contract"):
                    candidate = dict(state, reserve_contract=contract)
                    registered_tokens(candidate)
                    # Observe the actual owner and zero balance before registration;
                    # never retroactively ascribe existing declarations to this ledger.
                    observation, _ = provider_poll(candidate, now, os.environ.get("REBALANCIUM_RPC_URL") or None)
                    if observation["balances"]["rUSDC"] != "0.000000":
                        raise ValueError("Register rUSDC at zero balance before minting")
                    state["reserve_contract"] = contract
                    state["status"] = dict(state="waiting", observed_at=stamp(now))
            elif args.action == "update":
                try:
                    snapshot, status = provider_poll(state, now, os.environ.get("REBALANCIUM_RPC_URL") or None)
                    state["snapshot"], state["status"] = snapshot, status
                except ObservationFailure as exc:
                    state["status"] = dict(state="halted", observed_at=stamp(now),
                                           provider=exc.provider, stage=exc.stage,
                                           fallback_attempts=exc.attempts,
                                           error=str(exc) + "; previous snapshot retained")
                    failed = True
            if args.action != "status":
                atomic_json(path, state)
            print(json.dumps(projection(state, now), indent=2))
            return int(failed)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # Paths and provider exceptions are not part of the public dashboard.
        print("Wallet session unavailable: " + (str(exc) if isinstance(exc, ValueError) else "check local configuration"),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
