#!/usr/bin/env python3
"""Read-only finalized registered ERC-20 movement journal, not a full chain indexer."""
import argparse
from contextlib import closing
import json
import fcntl
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

if __package__:
    from . import selfcustody as sc, wallet_valuation as val
else:
    import selfcustody as sc
    import wallet_valuation as val

PATH = "transactions.sqlite3"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
MAX_SPAN = 2000
DEFAULT_SPAN = MAX_SPAN
DEFAULT_BATCHES = 4
MAX_BATCHES = 16
DEFAULT_SECONDS = 40
MAX_SECONDS = 300
BACKOFF_SECONDS = 120
GROW_AFTER = 8


def hash32(value):
    if not isinstance(value,str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}",value):
        raise ValueError("Invalid block hash")
    return value.lower()


def block_info(block):
    return sc.quantity(block["number"]),hash32(block["hash"]),sc.quantity(block["timestamp"])


def topic(address):
    return "0x"+address[2:].lower().rjust(64,"0")


def signed_units(value,decimals):
    return ("-" if value<0 else "")+sc.units(abs(value),decimals)


def parse_log(log, registry, owner, first, last):
    address=log["address"].lower()
    symbol,decimals=registry[address]
    topics=log["topics"]
    if (len(topics)!=3 or topics[0].lower()!=TRANSFER or
            log.get("removed") is not False):
        raise ValueError("Invalid transfer log")
    sender,recipient=hash32(topics[1]),hash32(topics[2])
    if not sender.startswith("0x"+"0"*24) or not recipient.startswith("0x"+"0"*24):
        raise ValueError("Invalid transfer address")
    if owner not in (sender,recipient):
        raise ValueError("Unrelated transfer log")
    number=sc.quantity(log["blockNumber"])
    if not first<=number<=last:
        raise ValueError("Invalid transfer block")
    amount=sc.word(log["data"])
    return dict(hash=hash32(log["transactionHash"]),block=number,
                block_hash=hash32(log["blockHash"]),index=sc.quantity(log["logIndex"]),
                symbol=symbol,decimals=decimals,amount=amount,
                incoming=recipient==owner,outgoing=sender==owner)


def known_fee(network, receipt, own):
    if not own:
        return None,None
    # Actual receipt execution cost. Base L1 and optional explicit operator
    # fee are separate components; absence means total cost is not established.
    fee=sc.quantity(receipt["gasUsed"])*sc.quantity(receipt["effectiveGasPrice"])
    scope="execution"
    if network=="base":
        if receipt.get("l1Fee") is not None:
            fee+=sc.quantity(receipt["l1Fee"])
            scope="execution_and_l1"
            if receipt.get("operatorFee") is not None:
                fee+=sc.quantity(receipt["operatorFee"])
                scope="execution_l1_and_reported_operator"
    elif network=="ethereum" and receipt.get("blobGasUsed") is not None:
        fee+=sc.quantity(receipt["blobGasUsed"])*sc.quantity(receipt["blobGasPrice"])
        scope="execution_and_blob"
    return sc.units(fee,18),scope


def scan(wallet,call,cursor,span):
    if sc.quantity(call("eth_chainId",[]))!=sc.NETWORKS[wallet["network"]][0]:
        raise ValueError("RPC chain mismatch")
    head,_,_=block_info(call("eth_getBlockByNumber",["finalized",False]))
    start=cursor["block"]
    current=block_info(call("eth_getBlockByNumber",[hex(start),False]))
    if current[:2]!=(start,cursor["hash"]):
        raise ValueError("Block changed during observation")
    if head<=start:
        return dict(cursor=cursor,finalized=head,rows=[])
    end=min(head,start+span)
    end_block=block_info(call("eth_getBlockByNumber",[hex(end),False]))
    if end_block[0]!=end:
        raise ValueError("Block changed during observation")
    registry={address.lower():(symbol,decimals) for symbol,(address,decimals) in sc.tokens(wallet["network"]).items()}
    owner=topic(wallet["address"])
    found={}
    for topics in ([TRANSFER,owner],[TRANSFER,None,owner]):
        logs=call("eth_getLogs",[dict(fromBlock=hex(start+1),toBlock=hex(end),
                                      address=list(registry),topics=topics)])
        if not isinstance(logs,list):
            raise ValueError("Invalid RPC response")
        for log in logs:
            item=parse_log(log,registry,owner,start+1,end)
            key=(item["hash"],item["index"])
            if key in found and found[key]!=item:
                raise ValueError("Inconsistent duplicate log")
            found[key]=item
    grouped={}
    for item in found.values():
        grouped.setdefault(item["hash"],[]).append(item)
    rows=[]
    for tx_hash,items in grouped.items():
        first=items[0]
        receipt=call("eth_getTransactionReceipt",[tx_hash])
        tx=call("eth_getTransactionByHash",[tx_hash])
        height,canonical,timestamp=block_info(call("eth_getBlockByNumber",[hex(first["block"]),False]))
        if (height!=first["block"] or canonical!=first["block_hash"] or
                hash32(receipt["transactionHash"])!=tx_hash or hash32(tx["hash"])!=tx_hash or
                hash32(receipt["blockHash"])!=canonical or hash32(tx["blockHash"])!=canonical or
                sc.quantity(receipt["blockNumber"])!=height or sc.quantity(tx["blockNumber"])!=height or
                sc.quantity(receipt["status"])!=1 or
                receipt["from"].lower()!=tx["from"].lower() or (receipt.get("to") or "").lower()!=(tx.get("to") or "").lower()):
            raise ValueError("Inconsistent transaction receipt")
        # Cross-check every matching registered transfer in the receipt. This
        # detects partial or conflicting log results for discovered transactions.
        confirmed=[]
        for log in receipt["logs"]:
            ts=log.get("topics",[])
            if log["address"].lower() in registry and len(ts)==3 and ts[0].lower()==TRANSFER and owner in [t.lower() for t in ts[1:]]:
                confirmed.append(parse_log(dict(log,removed=log.get("removed",False)),registry,owner,start+1,end))
        if sorted(confirmed,key=lambda x:x["index"])!=sorted(items,key=lambda x:x["index"]):
            raise ValueError("Incomplete transfer logs")
        deltas={}
        legs=[]
        for item in sorted(items,key=lambda x:x["index"]):
            symbol=item["symbol"]
            delta=item["amount"]*(int(item["incoming"])-int(item["outgoing"]))
            deltas[symbol]=deltas.get(symbol,0)+delta
            legs.append(dict(asset=symbol,amount=sc.units(item["amount"],item["decimals"]),
                             direction="self" if item["incoming"] and item["outgoing"] else "in" if item["incoming"] else "out",
                             log_index=item["index"]))
        own=tx["from"].lower()==wallet["address"].lower()
        direct_in=(tx.get("to") or "").lower()==wallet["address"].lower()
        native=sc.quantity(tx["value"])*(int(direct_in)-int(own))
        if native:
            deltas["ETH"]=native
        pos=any(x>0 for x in deltas.values())
        neg=any(x<0 for x in deltas.values())
        kind="exchange_candidate" if pos and neg else "inflow_candidate" if pos else "outflow_candidate" if neg else "net_zero"
        fee,scope=known_fee(wallet["network"],receipt,own)
        decimals={symbol:d for symbol,d in registry.values()}
        decimals["ETH"]=18
        rows.append(dict(hash=tx_hash,block=height,timestamp=timestamp,
                         index=sc.quantity(receipt["transactionIndex"]),kind=kind,
                         deltas={k:signed_units(v,decimals[k]) for k,v in deltas.items()},
                         transfers=legs,known_fee_eth=fee,fee_scope=scope,
                         wallet_originated=own))
    if (block_info(call("eth_getBlockByNumber",[hex(end),False]))!=end_block or
            block_info(call("eth_getBlockByNumber",[hex(start),False]))!=current):
        raise ValueError("Block changed during observation")
    return dict(cursor=dict(block=end,hash=end_block[1]),finalized=head,rows=rows)


def initialize(db,wallet,baseline):
    db.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE transactions (hash TEXT PRIMARY KEY, block INTEGER NOT NULL,
            tx_index INTEGER NOT NULL, data TEXT NOT NULL);
        CREATE INDEX transaction_block ON transactions(block,tx_index);
    """)
    cursor=dict(block=baseline["block"],hash=hash32(baseline["block_hash"]))
    meta=dict(schema="1",identity=val.digest_identity(wallet),baseline=cursor,
              cursor=cursor,status=dict(state="waiting"))
    db.executemany("INSERT INTO meta VALUES (?,?)",[(k,json.dumps(v)) for k,v in meta.items()])


def meta_read(db,wallet):
    meta={k:json.loads(v) for k,v in db.execute("SELECT key,value FROM meta")}
    if meta["schema"]!="1" or meta["identity"]!=val.digest_identity(wallet):
        raise ValueError("Wallet identity changed")
    return meta


def save(db,key,value):
    db.execute("UPDATE meta SET value=? WHERE key=?",(json.dumps(value),key))


def update(db,wallet,now,span):
    meta=meta_read(db,wallet)
    try:
        result,status=sc.provider_poll(wallet,now,os.environ.get("REBALANCIUM_RPC_URL") or None,
                        observer=lambda w,c,t:scan(w,c,meta["cursor"],span))
    except sc.ObservationFailure as exc:
        previous=meta["status"]
        # Retain the last observed finalized head, not an invented new one.
        retained={k:previous[k] for k in ("finalized","finalized_observed_at") if k in previous}
        if "finalized" in retained:
            retained.setdefault("finalized_observed_at",previous.get("observed_at"))
        save(db,"status",dict(state="halted",observed_at=now,error=str(exc),
                              failure_stage=exc.stage,failure_reason=exc.reason,**retained))
        return 1
    for row in result["rows"]:
        db.execute("INSERT INTO transactions VALUES (?,?,?,?)",
                   (row["hash"],row["block"],row["index"],json.dumps(row)))
    save(db,"cursor",result["cursor"])
    save(db,"status",dict(state="waiting_finality" if result["cursor"]["block"]>result["finalized"] else "ready" if result["cursor"]["block"]==result["finalized"] else "catching_up",
                          observed_at=now,finalized=result["finalized"],finalized_observed_at=now,provider=status["provider"]))
    return 0



def catch_up(db,wallet,span=DEFAULT_SPAN,batches=DEFAULT_BATCHES,seconds=DEFAULT_SECONDS,
             clock=time.time,monotonic=time.monotonic):
    """Bound each invocation; commit each verified range before fetching another.

    The time budget is checked between RPC batches, not inside an in-flight call.
    A generic log RPC error may be a provider limit; reduce the next span but
    do not retry immediately. Integrity errors never trigger range reduction.
    """
    if not 1<=span<=MAX_SPAN or not 1<=batches<=MAX_BATCHES or not 1<=seconds<=MAX_SECONDS:
        raise ValueError("Invalid catch-up limits")
    deadline=monotonic()+seconds
    progress=0
    completed=0
    for _ in range(batches):
        if completed and monotonic()>=deadline:
            break
        now=int(clock())
        with db:
            db.execute("BEGIN IMMEDIATE")
            meta=meta_read(db,wallet)
            before=meta["status"]
            if now<before.get("retry_at",0):
                return 1
            old_span=before.get("next_span",span)
            effective=min(span,max(1,int(old_span)))
            successes=before.get("full_span_successes",0) if effective==old_span else 0
            start=meta["cursor"]["block"]
            code=update(db,wallet,now,effective)
            after=meta_read(db,wallet)
            status=after["status"]
            advanced=after["cursor"]["block"]-start
            progress+=advanced
            completed+=1
            next_span=effective
            if code:
                successes=0
                reason=status.get("failure_reason")
                if status.get("failure_stage")=="eth_getLogs" and reason in ("HTTP 413","RPC request failed","RPC response exceeds size limit"):
                    next_span=max(1,effective//2)
                    # Unknown RPC error may also be throttling. Defer retry.
                    status["retry_at"]=now+BACKOFF_SECONDS
                elif reason in ("HTTP 408","HTTP 429","HTTP 500","HTTP 502","HTTP 503","HTTP 504",
                                "request timed out","network connection failed","network or I/O failure",
                                "RPC receipt unavailable","RPC transaction unavailable","RPC block unavailable",
                                "RPC response truncated","Malformed RPC JSON","RPC transport failure"):
                    status["retry_at"]=now+BACKOFF_SECONDS
            elif advanced==effective and effective<span:
                successes+=1
                if successes>=GROW_AFTER:
                    next_span=min(span,effective*2)
                    successes=0
            status.update(next_span=next_span,last_span=effective,span_ceiling=span,
                          full_span_successes=successes,batches_this_run=completed,
                          blocks_this_run=progress)
            save(db,"status",status)
        if code:
            return code
        if status["state"]!="catching_up" or advanced<=0:
            break
    return 0


def projection(db,wallet,now):
    meta=meta_read(db,wallet)
    status=meta["status"]
    state=status["state"]
    if "observed_at" in status and not -120<=now-status["observed_at"]<=sc.MAX_AGE:
        state="stale"
    rows=[json.loads(r[0]) for r in db.execute("SELECT data FROM transactions ORDER BY block DESC,tx_index DESC LIMIT 100")]
    count=db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    baseline=meta["baseline"]["block"]
    cursor=meta["cursor"]["block"]
    head=status.get("finalized")
    backlog=max(0,head-cursor) if head is not None else None
    coverage=100*min(cursor-baseline,head-baseline)/(head-baseline) if head is not None and head>baseline else None
    return dict(state=state,status=status,first_block=baseline+1,
                backlog_blocks=backlog,coverage_pct=coverage,
                scanned_through=meta["cursor"]["block"],count=count,transactions=rows,
                scope="registered_erc20_logs_only")


def dashboard_ledger(folder,now,movements=()):
    path=folder/PATH
    if not path.exists():
        return dict(state="not_configured")
    try:
        with closing(val.connect(path,True)) as db:
            db.execute("BEGIN")
            result=projection(db,sc.read_state(folder),now)
            matches={}
            for movement in movements:
                first,last=movement["previous_block"]+1,movement["block"]
                count=db.execute("SELECT COUNT(*) FROM transactions WHERE block BETWEEN ? AND ?",(first,last)).fetchone()[0]
                hashes=[r[0] for r in db.execute("SELECT hash FROM transactions WHERE block BETWEEN ? AND ? ORDER BY block,tx_index LIMIT 10",(first,last))]
                matches[str(last)]=dict(count=count,hashes=hashes,covered=first>=result["first_block"] and last<=result["scanned_through"])
            result["matches"]=matches
            return result
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        return dict(state="unavailable")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session",required=True,type=Path)
    sub=parser.add_subparsers(dest="action",required=True)
    for action in ("init","status","history"):
        sub.add_parser(action)
    p=sub.add_parser("update")
    p.add_argument("--span",type=int,default=DEFAULT_SPAN,help="Maximum blocks per RPC batch")
    p.add_argument("--batches",type=int,default=DEFAULT_BATCHES,help="Maximum batches per invocation")
    p.add_argument("--seconds",type=int,default=DEFAULT_SECONDS,help="Soft time budget between batches")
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
            with closing(val.connect(folder/val.PATH,True)) as vdb:
                val.verify(vdb,wallet)
                baseline=vdb.execute("SELECT data FROM observations WHERE total_usd IS NOT NULL ORDER BY block LIMIT 1").fetchone()
                if not baseline:
                    raise ValueError("Complete valuation baseline required")
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd)
            with closing(val.connect(path)) as db,db:
                initialize(db,wallet,json.loads(baseline[0]))
                print(json.dumps(projection(db,wallet,now),indent=2))
            return 0
        if not path.is_file():
            raise ValueError("Initialize transaction journal first")
        if args.action=="update":
            # Separate from any external cron flock filename. Lock manual and
            # scheduled invocations alike across the independently committed batches.
            with (folder/".ledger-worker.lock").open("a") as lock:
                try:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    print(json.dumps(dict(state="worker_busy")))
                    return 0
                with closing(val.connect(path)) as db:
                    code=catch_up(db,wallet,args.span,args.batches,args.seconds)
                    print(json.dumps(projection(db,wallet,int(time.time())),indent=2))
                    return code
        with closing(val.connect(path,True)) as db,db:
            db.execute("BEGIN")
            meta_read(db,wallet)
            if args.action=="history":
                output=[json.loads(r[0]) for r in db.execute("SELECT data FROM transactions ORDER BY block,tx_index")]
            else:
                output=projection(db,wallet,now)
            print(json.dumps(output,indent=2))
            return 0
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        print("Transaction ledger unavailable: check private session, baseline and configuration",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
