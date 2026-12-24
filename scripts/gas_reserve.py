#!/usr/bin/env python3
"""Read-only native ETH planning budget and opt-in transition notifications."""
import argparse
from decimal import Decimal
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

if __package__:
    from . import selfcustody as sc
    from .paper_session import atomic_json, stamp
else:
    import selfcustody as sc
    from paper_session import atomic_json, stamp

ORACLE = "0x420000000000000000000000000000000000000F"
DEFAULTS = dict(operations=20, safety=3, gas_units=300000, tx_bytes=512, min_wei=0)
LIMITS = dict(operations=1000, safety=100, gas_units=30000000, tx_bytes=100000)


def positive_config(config):
    for key, limit in LIMITS.items():
        if type(config[key]) is not int or not 1 <= config[key] <= limit:
            raise ValueError("Invalid gas planning parameter: " + key)
    if type(config["min_wei"]) is not int or config["min_wei"] < 0:
        raise ValueError("Invalid minimum reserve")
    return config


def wei_arg(value):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,18})?", value):
        raise argparse.ArgumentTypeError("Expected nonnegative ETH with up to 18 fractional digits")
    return int(Decimal(value) * 10**18)


def identity(wallet):
    return [wallet["network"], wallet["address"].lower(), wallet["email"]]


def observe(wallet, call, now, config, previous=None):
    config = positive_config(config)
    network = wallet["network"]
    if sc.quantity(call("eth_chainId", [])) != sc.NETWORKS[network][0]:
        raise ValueError("RPC chain mismatch")
    block = call("eth_getBlockByNumber", ["latest", False])
    tag, block_hash = block["number"], block["hash"]
    number, timestamp = sc.quantity(tag), sc.quantity(block["timestamp"])
    if not re.fullmatch(r"0x[0-9a-fA-F]{64}", block_hash):
        raise ValueError("Invalid block hash")
    if not -120 <= now - timestamp <= sc.MAX_AGE:
        raise ValueError("Block timestamp outside freshness limits")
    if previous and number < previous["block"]:
        raise ValueError("RPC block moved backwards")
    balance = sc.quantity(call("eth_getBalance", [wallet["address"], tag]))
    price = sc.quantity(call("eth_gasPrice", []))
    if price == 0:
        raise ValueError("Invalid RPC quantity")
    execution = config["gas_units"] * price
    overhead = 0
    model = "ethereum_execution"
    if network == "base":
        def fee(selector, argument):
            return sc.word(call("eth_call", [dict(to=ORACLE,
                data="0x" + selector + format(argument, "064x")), tag]))
        overhead = fee("f1c7a58b", config["tx_bytes"]) + fee("275aedd2", config["gas_units"])
        model = "base_execution_l1_operator"
    elif network == "arbitrum":
        # A deterministic data-bearing, zero-value simulation to a burn address.
        # Add the entire estimate (including its intrinsic execution gas) rather
        # than treating it as a precise L1-only fee. No transaction is submitted.
        data = b"".join(hashlib.sha256(i.to_bytes(4, "big")).digest()
                        for i in range((config["tx_bytes"] + 31)//32))
        estimate = sc.quantity(call("eth_estimateGas", [dict(
            to="0x000000000000000000000000000000000000dEaD",
            value="0x0", data="0x" + data[:config["tx_bytes"]].hex())]))
        if estimate == 0:
            raise ValueError("Invalid RPC quantity")
        overhead = estimate * price
        model = "arbitrum_execution_plus_data_probe"
    check = call("eth_getBlockByNumber", [tag, False])
    if check["hash"] != block_hash or check["number"] != tag:
        raise ValueError("Block changed during observation")
    per_tx = execution + overhead
    budget = max(config["min_wei"], config["operations"] * config["safety"] * per_tx)
    return dict(block=number, timestamp=timestamp, observed_at=now, model=model,
                gas_price_wei=str(price), balance_eth=sc.units(balance,18),
                per_tx_eth=sc.units(per_tx,18), budget_eth=sc.units(budget,18),
                shortfall_eth=sc.units(max(0,budget-balance),18),
                planning_operations=balance//(per_tx*config["safety"]),
                state="sufficient" if balance >= budget else "insufficient")


def projection(saved, now):
    snap = saved.get("snapshot")
    stale = not snap or not -120 <= now-snap["timestamp"] <= sc.MAX_AGE
    status = saved["status"]
    state = "unavailable" if stale or status["state"] != "ready" else snap["state"]
    return dict(state=state, stale=stale, snapshot=snap, status=status,
                config=saved["config"], notifications_enabled=bool(saved.get("sender")),
                alert_state="pending" if saved.get("pending") else "idle",
                last_notified=saved.get("last_notified"))


def dashboard_gas(folder, now):
    try:
        saved = json.loads((folder/"gas.json").read_text())
        if saved["schema"] != 1 or saved["identity"] != identity(sc.read_state(folder)):
            raise ValueError("Gas session identity changed")
        return projection(saved, now)
    except FileNotFoundError:
        return dict(state="not_configured")
    except (OSError, ValueError, KeyError, TypeError):
        return dict(state="unavailable")


def mail_helpers():
    if __package__:
        from .paper_alerts import address, send
    else:
        from paper_alerts import address, send
    return address, send


def notify(path, saved, now, program, send_fn=None):
    if not saved.get("sender"):
        return
    snap = saved["snapshot"]
    new = snap["state"]
    previous = saved.get("last_notified")
    if previous is None and new == "sufficient":
        saved["pending"] = None
        return
    if previous and previous["state"] == new:
        saved["pending"] = None
        return
    pending = saved.get("pending")
    if not pending or pending["state"] != new:
        pending = dict(state=new, id=secrets.token_hex(16))
        saved["pending"] = pending
    atomic_json(path, saved)
    address, send = mail_helpers()
    msg = EmailMessage(policy=SMTP)
    msg["From"] = address(saved["sender"])
    msg["To"] = address(saved["identity"][2])
    msg["Subject"] = "[Rebalancium] Gas reserve " + ("insufficient" if new=="insufficient" else "restored")
    msg["Message-ID"] = "<"+pending["id"]+"@rebalancium.local>"
    msg["Date"] = formatdate(now, usegmt=True)
    msg.set_content("\n".join([
        "Read-only gas planning alert. No transaction submitted.",
        "Network: "+saved["identity"][0],
        "Observed (UTC): "+stamp(snap["timestamp"]),
        "Native ETH balance: "+snap["balance_eth"],
        "Estimated reserve: "+snap["budget_eth"]+" ETH",
        "Estimated shortfall: "+snap["shortfall_eth"]+" ETH",
        "Planning operations: "+str(saved["config"]["operations"]),
        "Safety multiplier: "+str(saved["config"]["safety"]),
        "Planning estimate only, not a swap quote or a guaranteed fee.",
        "Review the local observatory before acting. Wrapped ETH cannot pay native gas.",
    ]))
    (send_fn or send)(msg, program)
    saved["last_notified"] = dict(state=new, at=stamp(now))
    saved["pending"] = None


def update(path, saved, wallet, now, program):
    network_state = dict(wallet)
    try:
        snap, status = sc.provider_poll(network_state, now,
            os.environ.get("REBALANCIUM_RPC_URL") or None,
            observer=lambda w,c,t: observe(w,c,t,saved["config"],saved.get("snapshot")))
    except sc.ObservationFailure as exc:
        saved["status"] = dict(state="halted", observed_at=stamp(now), error=str(exc))
        atomic_json(path, saved)
        return 1
    saved.update(snapshot=snap,status=status)
    atomic_json(path, saved)
    try:
        notify(path,saved,now,program)
    except (OSError, subprocess.SubprocessError, ValueError):
        saved["status"]["mail_error"] = "Local mail submission failed; transition pending"
        atomic_json(path, saved)
        return 1
    atomic_json(path, saved)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, type=Path)
    parser.add_argument("--sendmail", default="/usr/sbin/sendmail")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "configure"):
        p = sub.add_parser(action)
        for key in LIMITS:
            p.add_argument("--"+key.replace("_","-"), type=int,
                           default=DEFAULTS[key] if action=="init" else None)
        p.add_argument("--min-eth", type=wei_arg, dest="min_wei",
                       default=0 if action=="init" else None)
        p.add_argument("--from", dest="sender")
    for action in ("status", "update"):
        sub.add_parser(action)
    args = parser.parse_args(argv)
    folder = args.session
    path = folder/"gas.json"
    try:
        if folder.stat().st_mode & 0o077:
            raise ValueError("Wallet session directory must be private")
        now = int(time.time())
        with (folder/".gas-lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            wallet = sc.read_state(folder)
            if args.action == "init":
                if path.exists():
                    raise ValueError("Gas monitor already initialized")
                saved = dict(schema=1,identity=identity(wallet),config=DEFAULTS.copy(),
                             snapshot=None,status=dict(state="waiting"),sender=None,
                             pending=None,last_notified=None)
            else:
                saved = json.loads(path.read_text())
                if saved["schema"] != 1 or saved["identity"] != identity(wallet):
                    raise ValueError("Gas session identity changed")
            result = 0
            if args.action in ("init","configure"):
                for key in DEFAULTS:
                    value = getattr(args,key)
                    if value is not None:
                        saved["config"][key] = value
                positive_config(saved["config"])
                if args.sender:
                    address, _ = mail_helpers()
                    saved["sender"] = address(args.sender)
                    address(wallet["email"])
                # New parameters invalidate the previous numerical estimate.
                saved["status"] = dict(state="waiting")
                atomic_json(path,saved)
            elif args.action == "update":
                result = update(path,saved,wallet,now,args.sendmail)
            print(json.dumps(projection(saved,now),indent=2))
            return result
    except (OSError, ValueError, KeyError, TypeError):
        print("Gas reserve monitor unavailable: check private session and configuration",file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
