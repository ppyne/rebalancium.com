#!/usr/bin/env python3
"""Read-only EVM wallet observation and prospective profile preferences."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

if __package__:
    from .paper_session import NAMES, atomic_json, stamp
else:
    from paper_session import NAMES, atomic_json, stamp

NETWORKS = {
    "base": (8453, "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "https://mainnet.base.org"),
    "ethereum": (1, "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", None),
    "arbitrum": (42161, "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "https://arb1.arbitrum.io/rpc"),
}
CBBTC = "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf"
MAX_AGE = 900
METHODS = {"eth_chainId", "eth_getBlockByNumber", "eth_getBalance", "eth_call"}


def rpc(url, method, params):
    if method not in METHODS:
        raise ValueError("RPC method not permitted")
    req = Request(url, data=json.dumps(dict(jsonrpc="2.0", id=1, method=method,
                                           params=params)).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=15) as response:
        result = json.loads(response.read(65537))
    if result.get("id") != 1 or "result" not in result or "error" in result:
        raise ValueError("RPC request failed")
    return result["result"]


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
    chain, usdc, _ = NETWORKS[state["network"]]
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
    for symbol, contract, decimals in (("USDC", usdc, 6), ("cbBTC", CBBTC, 8)):
        def token(data):
            return word(call("eth_call", [dict(to=contract, data=data), tag]))
        if token("0x313ce567") != decimals:
            raise ValueError("Unexpected token decimals")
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
    return state


def projection(state, now):
    snapshot = state.get("snapshot")
    # Explicit allowlist: never publish wallet address, recipient or RPC credentials.
    return dict(mode="selfcustody_read_only", network=state["network"],
                profile=state["profile"], initial_profile=state["initial_profile"],
                profile_changes=state["profile_changes"],
                reserve="USDC", notifications_configured=False,
                status=state["status"], strategy_connected=False,
                snapshot=snapshot, stale=(snapshot is None or
                not -120 <= now - snapshot["timestamp"] <= MAX_AGE),
                observed_assets=["ETH", "USDC", "cbBTC"])


def dashboard_wallet(folder, now):
    try:
        return dict(name=folder.name, available=True, **projection(read_state(folder), now))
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
                             created_at=now, snapshot=None, status=dict(state="waiting", observed_at=stamp(now)))
            else:
                state = read_state(folder)
            failed = False
            if args.action == "set-profile" and state["profile"] != args.profile:
                state["profile_changes"].append([stamp(now), args.profile])
                state["profile"] = args.profile
            elif args.action == "update":
                try:
                    url = os.environ.get("REBALANCIUM_RPC_URL") or NETWORKS[state["network"]][2]
                    if not url or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
                        raise ValueError("HTTPS RPC required")
                    state["snapshot"] = observe(state, lambda m, p: rpc(url, m, p), now)
                    state["status"] = dict(state="ready", observed_at=stamp(now))
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    # Do not publish raw provider errors: they can contain credentials.
                    state["status"] = dict(state="halted", observed_at=stamp(now),
                                           error="RPC observation failed; previous snapshot retained")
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
