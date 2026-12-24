#!/usr/bin/env python3
"""Local opt-in email notifications for new committed paper position changes."""
import argparse
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
import fcntl
import hashlib
from itertools import groupby
import json
from pathlib import Path
import re
import subprocess
import sys
import time

if __package__:
    from .dashboard import epoch, read_json, verified_csv
    from .paper_session import atomic_json, read_state, stamp, MAX_FILL_AGE
else:
    from dashboard import epoch, read_json, verified_csv
    from paper_session import atomic_json, read_state, stamp, MAX_FILL_AGE


def address(value):
    # A single simple mailbox; no recipient lists, flags or header injection.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.!#$%&'*+/=?^_~+-]*@[A-Za-z0-9][A-Za-z0-9.-]*", value):
        raise ValueError("Expected one email address")
    return value


def snapshot(session):
    for attempt in range(3):
        try:
            state = read_state(session)
            identity = dict(session=str(session.resolve()),start=state["start"],
                            engine=state["engine_sha256"],capital=state["capital"])
            last = state["candles"][-1][0]
            name = state["report"]
            if not name:
                if last != state["start"]:
                    raise ValueError("Missing committed report")
                return identity, []
            if not re.fullmatch(r"snapshot-[A-Za-z0-9_-]+",name):
                raise ValueError("Invalid snapshot directory")
            folder = session/name
            if folder.is_symlink():
                raise ValueError("Unexpected snapshot symlink")
            manifest = read_json(folder/"manifest.json")
            if (manifest["engine_sha256"] != identity["engine"] or
                    manifest["start"] != stamp(identity["start"]) or manifest["end"] != stamp(last) or
                    manifest["capital"] != identity["capital"]):
                raise ValueError("Snapshot does not match session")
            rows = verified_csv(folder,"trades.csv",manifest["hashes"])
            ordered = [epoch(r["timestamp"]) for r in rows]
            if ordered != sorted(ordered) or any(t<=state["start"] or t>last for t in ordered):
                raise ValueError("Invalid trade chronology")
            if any(r["strategy"]!="individual" or r["asset"] not in ("BTC","ETH") or
                   r["side"] not in ("buy","sell") or epoch(r["signal_timestamp"])>=epoch(r["timestamp"])
                   for r in rows):
                raise ValueError("Invalid individual trade record")
            return identity, rows
        except FileNotFoundError:
            if attempt==2:
                raise
            time.sleep(.025)


def digest(rows):
    return hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def cursor(identity, rows, recipient, sender):
    return dict(schema=1,identity=identity,count=len(rows),prefix_sha256=digest(rows),
                recipient=address(recipient),sender=address(sender))


def pending(saved, identity, rows):
    if saved["schema"]!=1 or saved["identity"]!=identity:
        raise ValueError("Alert session identity changed; initialize a separate alert directory")
    count=saved["count"]
    if type(count) is not int or not 0<=count<=len(rows) or digest(rows[:count])!=saved["prefix_sha256"]:
        raise ValueError("Committed trade prefix changed; refusing to send")
    for _, batch in groupby(rows[count:], key=lambda r:(r["timestamp"],r["signal_timestamp"])):
        yield list(batch)


def message(saved, batch, now):
    name=Path(saved["identity"]["session"]).name
    first=batch[0]
    recent=0<=now-epoch(first["timestamp"])<=MAX_FILL_AGE
    event=hashlib.sha256((json.dumps(saved["identity"],sort_keys=True)+digest(batch)).encode()).hexdigest()
    result=EmailMessage(policy=SMTP)
    result["From"]=address(saved["sender"])
    result["To"]=address(saved["recipient"])
    result["Subject"]="[Rebalancium] "+("Recent" if recent else "Historical")+" paper position change: "+name
    result["Date"]=formatdate(now,usegmt=True)
    result["Message-ID"]="<"+event+"@rebalancium.local>"
    lines=["PAPER TRADING ONLY — simulated position change, not an order or live recommendation.",
           "Reference account: "+name,"Signal (UTC): "+first["signal_timestamp"],
           "Simulated fill (UTC): "+first["timestamp"],"Notification (UTC): "+stamp(now),
           "Event: "+("recent (within 10 minutes)" if recent else "historical; not a current trading signal"),
           "", "Recorded simulated legs:"]
    for r in batch:
        lines.append(f'{r["side"].upper()} {r["asset"]}: USD {r["notional"]} notional, simulated price '
                     f'USD {r["price"]}, fee USD {r["fee"]}, target weight {r["target_weight_pct"]}%')
    lines+=["","Review the local portfolio observatory. Actual wallet balances, token prices, "
            "slippage and on-chain fees are not known. No transaction was sent to any blockchain.",
            "Event ID: "+event]
    result.set_content("\n".join(lines))
    return result


def send(mail, program):
    subprocess.run([program,"-i","-t"],input=mail.as_bytes(),check=True,timeout=30)


def poll(path, saved, identity, rows, now, program, preview=False):
    count=0
    for batch in pending(saved,identity,rows):
        mail=message(saved,batch,now)
        if preview:
            print(mail.as_string())
        else:
            send(mail,program)
            # Advance only after successful local submission. A crash between
            # submission and this checkpoint may repeat the stable Message-ID.
            end=saved["count"]+len(batch)
            updated=dict(saved,count=end,prefix_sha256=digest(rows[:end]))
            atomic_json(path,updated)
            saved=updated
        count+=1
    return count


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session",type=Path,required=True,help="Reference paper account directory")
    parser.add_argument("--alert-dir",type=Path,required=True,help="Private local notification cursor")
    parser.add_argument("--sendmail",default="/usr/sbin/sendmail",help="Local sendmail-compatible executable")
    sub=parser.add_subparsers(dest="action",required=True)
    init=sub.add_parser("init",help="Baseline existing trades without sending")
    init.add_argument("--to",required=True)
    init.add_argument("--from",dest="sender",required=True)
    sub.add_parser("preview",help="Print pending messages without sending or advancing")
    sub.add_parser("poll",help="Send only newly committed paper trade batches")
    sub.add_parser("test",help="Submit an explicit test email to the local mail agent")
    args=parser.parse_args(argv)
    folder=args.alert_dir.resolve()
    try:
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        with (folder/".lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            path=folder/"cursor.json"
            if args.action=="init":
                if path.exists():
                    raise ValueError("Alerts already initialized; use a different directory")
                identity,rows=snapshot(args.session.resolve())
                atomic_json(path,cursor(identity,rows,args.to,args.sender))
                print(f"Initialized; baselined {len(rows)} historical legs. No mail sent.")
                return 0
            saved=read_json(path)
            identity,rows=snapshot(args.session.resolve())
            if args.action=="test":
                # Validate identity before transmitting anything.
                list(pending(saved,identity,rows))
                mail=EmailMessage(policy=SMTP)
                mail["From"]=address(saved["sender"])
                mail["To"]=address(saved["recipient"])
                mail["Subject"]="[Rebalancium] Notification test"
                mail.set_content("Test of local mail submission. No position change or transaction.")
                send(mail,args.sendmail)
                print("Test accepted by local mail agent; delivery is not verified.")
            else:
                n=poll(path,saved,identity,rows,int(time.time()),args.sendmail,args.action=="preview")
                print(f"{n} paper event(s) "+("previewed; no mail sent." if args.action=="preview"
                                                    else "submitted to local mail agent."))
        return 0
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as exc:
        print("Alert worker halted: "+str(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
