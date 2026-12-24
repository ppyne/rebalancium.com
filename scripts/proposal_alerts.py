#!/usr/bin/env python3
"""Persistent material-change notification journal; demo-only CLI."""
import argparse
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
import fcntl
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

if __package__:
    from .paper_alerts import address, send
    from .paper_session import atomic_json, stamp
    from .selfcustody import read_state
else:
    from paper_alerts import address, send
    from paper_session import atomic_json, stamp
    from selfcustody import read_state

SYMBOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
SCENARIOS = ("first", "noise", "changed", "cancel")


def identity(wallet):
    # Local binding prevents reusing a journal for a different account.
    data = [wallet["network"], wallet["address"].lower(), wallet["created_at"],
            address(wallet["email"])]
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def new_journal(wallet, sender, weight_tolerance=50, notional_tolerance=50):
    if (type(weight_tolerance) is not int or not 0 <= weight_tolerance <= 10000 or
            type(notional_tolerance) is not int or notional_tolerance < 0):
        raise ValueError("Invalid materiality thresholds")
    return dict(schema=1, mode="demo_only", identity=identity(wallet),
                journal_id=uuid.uuid4().hex, recipient=address(wallet["email"]),
                sender=address(sender), weight_tolerance_bps=weight_tolerance,
                notional_tolerance_cents=notional_tolerance,
                counter=0, last_evaluated=None, last_notified=None, pending=None,
                history=[])


def validate(proposal, now):
    if not isinstance(proposal, dict) or set(proposal) != {
            "kind", "context", "targets_bps", "legs_cents", "expires_at"}:
        raise ValueError("Invalid proposal fields")
    kind, context = proposal["kind"], proposal["context"]
    targets, legs = proposal["targets_bps"], proposal["legs_cents"]
    expiry = proposal["expires_at"]
    if kind not in ("proposal", "cancel") or not isinstance(context, str) or not SYMBOL.fullmatch(context):
        raise ValueError("Invalid proposal context")
    if type(expiry) is not int or expiry <= now:
        raise ValueError("Expired proposal; do not notify")
    if not isinstance(targets, dict) or not isinstance(legs, dict):
        raise ValueError("Invalid allocation or legs")
    for mapping in (targets, legs):
        if any(not isinstance(k, str) or not SYMBOL.fullmatch(k) or type(v) is not int
               for k, v in mapping.items()):
            raise ValueError("Invalid asset or amount")
    if kind == "cancel":
        if targets or legs:
            raise ValueError("Cancellation cannot contain proposed trades")
    elif not targets or sum(targets.values()) != 10000 or any(not 0 <= v <= 10000 for v in targets.values()) or not set(legs) <= set(targets):
        raise ValueError("Invalid target allocation")
    return proposal


def materially_changed(old, new, weight_tolerance, notional_tolerance):
    """Compare with the last notified proposal, not the last polling tick."""
    if old is None:
        return new["kind"] == "proposal"
    if old["kind"] != new["kind"]:
        return True
    if new["kind"] == "cancel":
        return False
    if old["context"] != new["context"] or set(old["targets_bps"]) != set(new["targets_bps"]):
        return True
    if any(abs(old["targets_bps"][k] - v) > weight_tolerance
           for k, v in new["targets_bps"].items()):
        return True
    for symbol in set(old["legs_cents"]) | set(new["legs_cents"]):
        a, b = old["legs_cents"].get(symbol, 0), new["legs_cents"].get(symbol, 0)
        # New or reversed trade directions are significant regardless of size.
        if (a > 0) - (a < 0) != (b > 0) - (b < 0) or abs(a - b) > notional_tolerance:
            return True
    return False


def different(journal, old, new):
    return materially_changed(old, new, journal["weight_tolerance_bps"],
                              journal["notional_tolerance_cents"])


def prepare(journal, proposal, now):
    """Queue only material changes; save before attempting delivery."""
    validate(proposal, now)
    journal["last_evaluated"] = dict(proposal=proposal, at=stamp(now))
    pending = journal["pending"]
    last = journal["last_notified"]
    baseline = last["proposal"] if last else None
    if pending:
        # Keep a stable ID on retries while the queued proposal is valid.
        if pending["proposal"]["expires_at"] > now and not different(journal, pending["proposal"], proposal):
            return "retry"
        journal["history"].append(dict(id=pending["id"], state="superseded", at=stamp(now)))
        journal["pending"] = None
    if not different(journal, baseline, proposal):
        return "unchanged"
    journal["counter"] += 1
    event_id = f'{journal["journal_id"]}-{journal["counter"]}'
    journal["pending"] = dict(id=event_id, proposal=proposal, at=stamp(now))
    return "queued"


def accepted(journal, now):
    event = journal["pending"]
    journal["last_notified"] = dict(event, accepted_at=stamp(now))
    journal["history"].append(dict(id=event["id"], state="accepted", at=stamp(now)))
    journal["pending"] = None


def message(journal, event, now):
    proposal = event["proposal"]
    mail = EmailMessage(policy=SMTP)
    mail["From"] = address(journal["sender"])
    mail["To"] = address(journal["recipient"])
    mail["Date"] = formatdate(now, usegmt=True)
    mail["Message-ID"] = f'<{event["id"]}@rebalancium.local>'
    mail["Subject"] = "[Rebalancium] TEST — " + (
        "Fictional allocation proposal" if proposal["kind"] == "proposal" else "Fictional proposal cancelled")
    lines = ["TEST ONLY — fictional data. This is not a market signal,",
             "investment recommendation or transaction instruction.",
             "No real wallet balances or market prices were used.", "",
             "Event: " + event["id"], "Status: " + proposal["kind"],
             "Expires (UTC): " + stamp(proposal["expires_at"])]
    for symbol, weight in sorted(proposal["targets_bps"].items()):
        lines.append(f"{symbol}: {weight / 100:.2f}% fictional target")
    for symbol, cents in sorted(proposal["legs_cents"].items()):
        lines.append(f"{symbol}: {cents / 100:+.2f} fictional USD change")
    mail.set_content("\n".join(lines))
    return mail


def demo_proposal(scenario, now):
    targets = {"DEMO-BTC": 1500, "DEMO-ETH": 1500, "DEMO-CASH": 7000}
    legs = {"DEMO-BTC": 3000, "DEMO-ETH": 3000}
    kind = "proposal"
    if scenario == "noise":
        targets = {"DEMO-BTC": 1501, "DEMO-ETH": 1499, "DEMO-CASH": 7000}
        legs = {"DEMO-BTC": 3002, "DEMO-ETH": 2998}
    elif scenario == "changed":
        targets = {"DEMO-BTC": 2500, "DEMO-ETH": 2500, "DEMO-CASH": 5000}
        legs = {"DEMO-BTC": 5000, "DEMO-ETH": 5000}
    elif scenario == "cancel":
        kind, targets, legs = "cancel", {}, {}
    return dict(kind=kind, context="demo", targets_bps=targets, legs_cents=legs,
                expires_at=now + 600)


def process(path, journal, proposal, now, program, submit):
    outcome = prepare(journal, proposal, now)
    if not submit:
        print(f"Preview: {outcome}; no mail sent or journal changed.")
        if journal["pending"]:
            print(message(journal, journal["pending"], now).as_string())
        return outcome
    atomic_json(path, journal)
    if journal["pending"] is None:
        print("Unchanged: no email sent.")
        return outcome
    # A failure leaves the pending ID and contents on disk. A successful
    # submission is not proof of inbox delivery; a crash before the next
    # atomic checkpoint may lead to one duplicate with the same Message-ID.
    send(message(journal, journal["pending"], now), program)
    accepted(journal, now)
    atomic_json(path, journal)
    print("Test accepted by local mail agent; delivery not verified.")
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, type=Path)
    parser.add_argument("--alert-dir", required=True, type=Path)
    parser.add_argument("--sendmail", default="/usr/sbin/sendmail")
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init")
    init.add_argument("--from", dest="sender", required=True)
    init.add_argument("--weight-tolerance-bps", type=int, default=50)
    init.add_argument("--notional-tolerance-cents", type=int, default=50)
    demo = sub.add_parser("demo")
    demo.add_argument("scenario", choices=SCENARIOS)
    demo.add_argument("--send", action="store_true", help="Submit explicitly labelled fictional email")
    sub.add_parser("status")
    args = parser.parse_args(argv)
    try:
        wallet = read_state(args.session)
        folder = args.alert_dir
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.stat().st_mode & 0o077:
            raise ValueError("Alert directory must be private (chmod 700)")
        path = folder / "proposal-journal.json"
        with (folder / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "init":
                if path.exists():
                    raise ValueError("Journal already initialized")
                journal = new_journal(wallet, args.sender, args.weight_tolerance_bps, args.notional_tolerance_cents)
                atomic_json(path, journal)
                print("Demo-only notification journal initialized; no mail sent.")
                return 0
            journal = json.loads(path.read_text())
            if journal["schema"] != 1 or journal["mode"] != "demo_only" or journal["identity"] != identity(wallet):
                raise ValueError("Journal does not match local wallet")
            if args.action == "status":
                print(json.dumps({k: journal[k] for k in (
                    "mode", "weight_tolerance_bps", "notional_tolerance_cents",
                    "last_evaluated", "last_notified", "pending", "history")}, indent=2))
                return 0
            now = int(time.time())
            process(path, journal, demo_proposal(args.scenario, now), now, args.sendmail, args.send)
            return 0
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        # Do not log recipient, raw credentials or the mailer's command output.
        print("Proposal notification halted: " + type(exc).__name__ +
              "; inspect local configuration and pending journal", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
