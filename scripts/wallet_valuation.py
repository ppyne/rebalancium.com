#!/usr/bin/env python3
"""Read-only USD valuation and conservative wallet cash-flow reconciliation."""
import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from urllib.request import Request, urlopen

if __package__:
    from . import selfcustody as sc
else:
    import selfcustody as sc

MAX_PRICE_AGE = 3600
SOURCE = "DefiLlama"
PATH = "valuation.sqlite3"


def decimal(value, signed=False):
    if isinstance(value, bool):
        raise ValueError("Invalid decimal")
    try:
        n = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not n.is_finite() or (not signed and n < 0) or abs(n) > Decimal("1e78") or abs(n.as_tuple().exponent) > 100:
        raise ValueError("Invalid decimal")
    return n


def fmt(value):
    return format(value, "f")


def quote_keys(network):
    return {"ETH": "coingecko:ethereum",
            **{name: network+":"+address.lower()
               for name,(address,_) in sc.tokens(network).items()}}


def fetch_quotes(keys):
    # Request every registered contract, irrespective of individual holdings.
    # No account address, balances, or email are sent to the pricing service.
    url = "https://coins.llama.fi/prices/current/"+",".join(keys.values())
    req = Request(url, headers={"User-Agent":"Rebalancium/0.27.0","Accept":"application/json"})
    with urlopen(req, timeout=15) as response:
        return json.loads(response.read(1024*1024), parse_float=Decimal)["coins"]


def quotes(network, raw, now):
    if not isinstance(raw, dict):
        raise ValueError("Invalid price response")
    # Require the requested contract key; no ticker or wrapped-token substitute.
    normalized = {k.lower():v for k,v in raw.items()}
    result = {}
    for symbol,key in quote_keys(network).items():
        try:
            q = normalized[key.lower()]
            price = decimal(q["price"])
            timestamp = q["timestamp"]
            if (price <= 0 or type(timestamp) is not int or
                    not -120 <= now-timestamp <= MAX_PRICE_AGE):
                continue
            if "confidence" in q and decimal(q["confidence"]) < Decimal("0.5"):
                continue
            result[symbol] = dict(price_usd=fmt(price), timestamp=timestamp)
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
    return result


def wallet_snapshot(wallet, now):
    snap = wallet.get("snapshot")
    if (wallet["status"]["state"] != "ready" or not snap or
            not -120 <= now-snap["timestamp"] <= sc.MAX_AGE):
        raise ValueError("Wallet observation unavailable or stale")
    keys = quote_keys(wallet["network"])
    balances = {symbol: fmt(decimal(snap["balances"][symbol])) for symbol in keys}
    return dict(block=snap["block"], block_hash=snap["block_hash"],
                timestamp=snap["timestamp"], balances=balances)


def valuation(snap, prices, wallet):
    values, missing = {}, []
    btc,eth = sc.asset_preferences(wallet)
    with localcontext() as ctx:
        ctx.prec = 100
        for symbol, amount in snap["balances"].items():
            amount = decimal(amount)
            if amount == 0:
                values[symbol] = "0"
            elif symbol in prices:
                values[symbol] = fmt(amount*decimal(prices[symbol]["price_usd"]))
            else:
                missing.append(symbol)
        subtotal = sum((decimal(v) for v in values.values()), Decimal(0))
        selected = {btc,eth,"USDC"}
        selected_value = None if selected.intersection(missing) else fmt(sum(
            (decimal(values[k]) for k in selected), Decimal(0)))
        return dict(**snap, quotes=prices, values_usd=values, missing=missing,
                    subtotal_usd=fmt(subtotal), total_usd=None if missing else fmt(subtotal),
                    selected_usd=selected_value, selected_assets=sorted(selected),
                    gas_usd=values.get("ETH") if eth!="ETH" else None)


def digest_identity(wallet):
    return hashlib.sha256((wallet["network"]+":"+wallet["address"].lower()).encode()).hexdigest()


def connect(path, readonly=False):
    db = sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=10) if readonly else sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def initialize(db, wallet):
    db.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE observations (
          block INTEGER PRIMARY KEY, timestamp INTEGER NOT NULL,
          data TEXT NOT NULL, total_usd TEXT, movement TEXT);
        CREATE TABLE reconciliations (
          id INTEGER PRIMARY KEY, block INTEGER NOT NULL,
          recorded INTEGER NOT NULL, deposit TEXT NOT NULL, withdrawal TEXT NOT NULL);
        CREATE INDEX reconciliation_block ON reconciliations(block,id);
    """)
    db.executemany("INSERT INTO meta VALUES (?,?)",
                   [("identity",digest_identity(wallet)),("schema","1"),
                    ("status",json.dumps({"state":"waiting"}))])


def verify(db, wallet):
    meta = dict(db.execute("SELECT key,value FROM meta"))
    if meta["schema"]!="1" or meta["identity"]!=digest_identity(wallet):
        raise ValueError("Wallet identity changed")
    return meta


def set_status(db, state, now, reason=None):
    value = dict(state=state, observed_at=now)
    if reason:
        value["reason"] = reason
    db.execute("UPDATE meta SET value=? WHERE key='status'",(json.dumps(value),))


def record(db, snap, prices, wallet, now):
    previous = db.execute("SELECT * FROM observations ORDER BY block DESC LIMIT 1").fetchone()
    movement = None
    if previous:
        older = json.loads(previous["data"])
        if snap["block"] < previous["block"] or (
            snap["block"] == previous["block"] and snap["block_hash"] != older["block_hash"]):
            raise ValueError("Block regression or reorganization; review required")
        if snap["block"] == previous["block"]:
            if snap["balances"] != older["balances"]:
                raise ValueError("Inconsistent balances for the same block")
            # No invented new sample or duplicate movement; retry partial quotes.
            if previous["total_usd"] is None:
                value = valuation(snap, prices, wallet)
                db.execute("UPDATE observations SET data=?,total_usd=? WHERE block=?",
                           (json.dumps(value),value["total_usd"],snap["block"]))
            return
        with localcontext() as ctx:
            ctx.prec = 100
            changes = {k:fmt(decimal(v)-decimal(older["balances"][k]))
                       for k,v in snap["balances"].items()
                       if decimal(v)!=decimal(older["balances"][k])}
        if changes:
            signs = {decimal(v, signed=True)>0 for v in changes.values()}
            kind = "mixed" if len(signs)==2 else "inflow_candidate" if True in signs else "outflow_candidate"
            movement = dict(kind=kind, changes=changes, previous_block=previous["block"])
    value = valuation(snap, prices, wallet)
    db.execute("INSERT INTO observations VALUES (?,?,?,?,?)",
               (snap["block"],snap["timestamp"],json.dumps(value),value["total_usd"],
                json.dumps(movement) if movement else None))


def update(db, wallet, now, fetch=fetch_quotes):
    try:
        snap = wallet_snapshot(wallet,now)
    except (ValueError, KeyError, TypeError):
        set_status(db,"unavailable",now,"Wallet observation unavailable or stale")
        return 1
    try:
        raw = fetch(quote_keys(wallet["network"]))
        prices = quotes(wallet["network"],raw,now)
        reason = None
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
        prices = {}
        reason = "Price service unavailable"
    try:
        record(db,snap,prices,wallet,now)
    except (ValueError, KeyError, TypeError):
        set_status(db,"unavailable",now,"Block regression, reorganization or inconsistent observation; review required")
        return 1
    latest = db.execute("SELECT total_usd FROM observations ORDER BY block DESC LIMIT 1").fetchone()
    complete = latest["total_usd"] is not None and reason is None
    set_status(db,"ready" if complete else "partial",now,reason or (
        None if complete else "Missing, stale or low-confidence token prices"))
    return int(not complete)


MOVEMENTS_SQL = """
    SELECT o.block,o.timestamp,o.movement,r.deposit,r.withdrawal
    FROM observations o LEFT JOIN reconciliations r
    ON r.id=(SELECT MAX(id) FROM reconciliations WHERE block=o.block)
    WHERE o.movement IS NOT NULL
"""


def movement_row(row):
    return dict(block=row["block"],timestamp=row["timestamp"],**json.loads(row["movement"]),
                deposit_usd=row["deposit"],withdrawal_usd=row["withdrawal"],
                reconciled=row["deposit"] is not None)


def reconcile(db, block, deposit, withdrawal, now, replace=False):
    row = db.execute(MOVEMENTS_SQL+" AND o.block=?",(block,)).fetchone()
    if not row:
        raise ValueError("No detected movement at this block")
    if row["deposit"] is not None and not replace:
        raise ValueError("Already reconciled; use --replace to append a correction")
    db.execute("INSERT INTO reconciliations(block,recorded,deposit,withdrawal) VALUES (?,?,?,?)",
               (block, now, fmt(decimal(deposit)), fmt(decimal(withdrawal))))


def projection(db,wallet,now):
    meta = verify(db,wallet)
    status = json.loads(meta["status"])
    row = db.execute("SELECT * FROM observations ORDER BY block DESC LIMIT 1").fetchone()
    baseline = db.execute("SELECT * FROM observations WHERE total_usd IS NOT NULL ORDER BY block LIMIT 1").fetchone()
    latest = json.loads(row["data"]) if row else None
    start = baseline["block"] if baseline else -1
    stale = not latest or not -120 <= now-latest["timestamp"] <= sc.MAX_AGE
    if latest:
        stale = stale or any(not -120<=now-q["timestamp"]<=MAX_PRICE_AGE
                             for k,q in latest["quotes"].items()
                             if decimal(latest["balances"][k])>0)
        # A newer wallet snapshot with different balances has not yet been valued.
        current = wallet.get("snapshot")
        stale = stale or wallet["status"]["state"]!="ready" or not current or (
            current["balances"]!=latest["balances"] or (current["block"]==latest["block"] and current["block_hash"]!=latest["block_hash"]))
    with localcontext() as ctx:
        ctx.prec=100
        pending=0
        deposits=withdrawals=Decimal(0)
        for m in db.execute(MOVEMENTS_SQL+" AND o.block>?",(start,)):
            if m["deposit"] is None:
                pending+=1
            else:
                deposits+=decimal(m["deposit"])
                withdrawals+=decimal(m["withdrawal"])
        valid=bool(latest and not stale and status["state"]=="ready" and baseline and row["total_usd"] is not None)
        pnl=fmt(decimal(row["total_usd"])-decimal(baseline["total_usd"])-deposits+withdrawals) if valid and not pending else None
    recent=[movement_row(r) for r in db.execute(MOVEMENTS_SQL+" ORDER BY o.block DESC LIMIT 15")]
    history=[dict(block=r["block"],timestamp=r["timestamp"],total_usd=r["total_usd"])
             for r in db.execute("SELECT block,timestamp,total_usd FROM observations ORDER BY block DESC LIMIT 96")]
    return dict(state="unavailable" if stale else status["state"],stale=stale,source=SOURCE,status=status,
                latest=latest,baseline_usd=baseline["total_usd"] if baseline else None,
                baseline_timestamp=baseline["timestamp"] if baseline else None,
                pending_movements=pending,confirmed_deposits_usd=fmt(deposits),
                confirmed_withdrawals_usd=fmt(withdrawals),estimated_pnl_usd=pnl,
                movements=recent,history=list(reversed(history)))


def dashboard_valuation(folder,now):
    path=folder/PATH
    if not path.exists():
        return dict(state="not_configured")
    try:
        with closing(connect(path,True)) as db:
            db.execute("BEGIN")
            return projection(db,sc.read_state(folder),now)
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        return dict(state="unavailable")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session",required=True,type=Path)
    sub=parser.add_subparsers(dest="action",required=True)
    for action in ("init","update","status","movements","history"):
        sub.add_parser(action)
    p=sub.add_parser("reconcile")
    p.add_argument("--block",required=True,type=int)
    p.add_argument("--deposit-usd",required=True)
    p.add_argument("--withdrawal-usd",required=True)
    p.add_argument("--replace",action="store_true")
    args=parser.parse_args(argv)
    folder=args.session
    path=folder/PATH
    try:
        if folder.stat().st_mode & 0o077:
            raise ValueError("Session directory must be private")
        os.umask(0o077)
        wallet=sc.read_state(folder)
        now=int(time.time())
        if args.action=="init":
            # Exclusive create, never overwrite a history.
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd)
            with closing(connect(path)) as db, db:
                initialize(db,wallet)
                print(json.dumps(projection(db,wallet,now),indent=2))
            return 0
        if not path.is_file():
            raise ValueError("Initialize valuation first")
        readonly=args.action in ("status","movements","history")
        with closing(connect(path,readonly)) as db, db:
            db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
            verify(db,wallet)
            result=0
            if args.action=="update":
                result=update(db,wallet,now)
            elif args.action=="reconcile":
                reconcile(db,args.block,args.deposit_usd,args.withdrawal_usd,now,args.replace)
            if args.action=="movements":
                output=[movement_row(r) for r in db.execute(MOVEMENTS_SQL+" ORDER BY o.block")]
            elif args.action=="history":
                output=[json.loads(r["data"]) for r in db.execute("SELECT data FROM observations ORDER BY block")]
            else:
                output=projection(db,wallet,now)
            print(json.dumps(output,indent=2))
            return result
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,InvalidOperation):
        print("Wallet valuation unavailable: check private session, command and configuration",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
