#!/usr/bin/env python3
"""Local read-only observer for Rebalancium paper sessions and market health."""
import argparse
from contextlib import closing
import csv
from datetime import datetime
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import ipaddress
import json
import math
from pathlib import Path
import re
import sqlite3
import time

if __package__:
    from .paper_session import read_state, cutoff, stamp, HOUR
    from .market_health import display
    from .data_audit import audit
    from .decision_watch import explain
    from .selfcustody import dashboard_wallet
else:
    from paper_session import read_state, cutoff, stamp, HOUR
    from market_health import display
    from data_audit import audit
    from decision_watch import explain
    from selfcustody import dashboard_wallet

WEB=Path(__file__).resolve().parents[1]/"web"
STATIC={"/":("index.html","text/html; charset=utf-8"),
        "/style.css":("style.css","text/css; charset=utf-8"),
        "/app.js":("app.js","text/javascript; charset=utf-8"),
        "/rebalancium.svg":("rebalancium.svg","image/svg+xml"),
        "/rusdc.svg":("rusdc.svg","image/svg+xml")}
METRICS=("initial_usd","final_usd","return_pct","max_drawdown_pct","trades",
         "fees_usd","final_cash","final_risky_pct","turnover_usd","rejected_legs",
         "full_cash_time_pct","realized_vol_pct","max_underwater_days")


def number(value):
    if value is None or value=="":
        return None
    n=float(value)
    if not math.isfinite(n):
        raise ValueError("Non-finite snapshot number")
    return n


def epoch(date):
    return int(datetime.fromisoformat(date.replace("Z","+00:00")).timestamp())


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verified_csv(folder,name,hashes):
    data=(folder/name).read_bytes()
    if hashlib.sha256(data).hexdigest()!=hashes[name]:
        raise ValueError("Snapshot checksum mismatch: "+name)
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


def thin(points):
    """Preserve recent hourly points and older bucket NAV extrema, in time order."""
    if len(points)<=900:
        return points
    old,recent=points[:-168],points[-168:]
    step=math.ceil(len(old)/350)
    result=[]
    for i in range(0,len(old),step):
        batch=old[i:i+step]
        picks={0,len(batch)-1} if i==0 or i+step>=len(old) else set()
        picks.update((min(range(len(batch)),key=lambda j:batch[j]["nav"]),
                      max(range(len(batch)),key=lambda j:batch[j]["nav"])))
        result.extend(batch[j] for j in sorted(picks))
    return result+recent


def session_snapshot(folder,now,market=None):
    state=read_state(folder)
    last=state["candles"][-1][0]
    start=state["start"]
    if last<start:
        raise ValueError("Invalid session time")
    base=dict(name=folder.name,available=True,start=stamp(start),last_close=stamp(last),
              last_epoch=last,stale=now<last or last!=cutoff(now),capital=state["capital"],
              initial_profile=state["initial_profile"],active_profile=state["initial_profile"],
              requested_profile=state["changes"][-1][1] if state["changes"] else state["initial_profile"],
              cash_apy=state["cash_apy"],fee_bps=state["fee_bps"],fixed_fee=state["fixed_fee"],
              skipped_hours=sum((b-a)//HOUR+1 for a,b in state["skipped"]),
              profile_changes=[dict(timestamp=stamp(t),profile=p) for t,p in state["changes"]],
              engine_sha256=state["engine_sha256"],status=None,worker_stale=True,snapshot_ready=False)
    status=folder/"status.json"
    if status.is_file():
        value=read_json(status)
        base["status"]={k:value.get(k) for k in ("state","observed_at","action","error")}
        if value.get("observed_at"):
            age=now-epoch(value["observed_at"])
            base["worker_stale"]=not 0<=age<=900
    if not state["report"]:
        if last!=start:
            raise ValueError("Missing committed snapshot")
        base.update(metrics=dict(initial_usd=state["capital"],final_usd=state["capital"],
                                 final_cash=state["capital"],return_pct=0,max_drawdown_pct=0,
                                 trades=0,fees_usd=0,final_risky_pct=0,rejected_legs=0),
                    equity=[dict(timestamp=stamp(start),nav=state["capital"])],
                    equity_count=1,allocation=dict(cash=100,BTC=0,ETH=0),decisions=[],trades=[])
        base["decision_watch"]=explain(state,base,[],[],now,epoch)
        if market is not None:
            base["data_audit"]=audit(state,market,now)
        return base
    name=state["report"]
    if not re.fullmatch(r"snapshot-[A-Za-z0-9_-]+",name):
        raise ValueError("Invalid snapshot directory name")
    report=folder/name
    if report.is_symlink() or not report.is_dir():
        raise FileNotFoundError("Committed snapshot unavailable")
    manifest=read_json(report/"manifest.json")
    if (manifest["engine_sha256"]!=state["engine_sha256"] or manifest["start"]!=stamp(start)
            or manifest["end"]!=stamp(last) or manifest["capital"]!=state["capital"]):
        raise ValueError("Snapshot does not match session")
    equity=verified_csv(report,"equity.csv",manifest["hashes"])
    trades=verified_csv(report,"trades.csv",manifest["hashes"])
    # The summary is a committed CSV as well; compare its individual row to the manifest.
    selected=next(r for r in verified_csv(report,"summary.csv",manifest["hashes"]) if r["strategy"]=="individual")
    if selected!=manifest["summary"] or not equity or equity[0]["timestamp"]!=stamp(start) or equity[-1]["timestamp"]!=stamp(last):
        raise ValueError("Inconsistent report summary or history")
    points=[dict(timestamp=r["timestamp"],nav=number(r["individual_nav"])) for r in equity]
    if any(p["nav"] is None or p["nav"]<=0 for p in points):
        raise ValueError("Invalid NAV")
    if abs(points[-1]["nav"]-number(selected["final_usd"]))>max(1e-6,points[-1]["nav"]*1e-5):
        raise ValueError("NAV reconciliation failed")
    latest=equity[-1]
    b,e=number(latest["individual_BTC_weight_pct"]),number(latest["individual_ETH_weight_pct"])
    decisions=[]
    for r in equity:
        if r["signal_timestamp"]:
            decisions.append(dict(timestamp=r["timestamp"],signal_timestamp=r["signal_timestamp"],
                   profile=r["individual_profile"],breadth=number(r["bullish_breadth_pct"]),
                   gate_open=r["hysteresis_open"]=="1",skipped=r["individual_execution_skipped"]=="1",
                   forecast_vol=number(r["individual_forecast_vol_pct"]),
                   target_risky=number(r["individual_target_risky_pct"])))
    base.update(snapshot_ready=True,metrics={k:number(selected.get(k)) for k in METRICS},
                active_profile=manifest["active_profile"],equity=thin(points),equity_count=len(points),
                allocation=dict(cash=max(0,100-b-e),BTC=b,ETH=e),
                decisions=decisions[-20:][::-1],
                trades=[{k:r[k] for k in ("timestamp","signal_timestamp","asset","side","price","notional","fee",
                                           "target_weight_pct")} for r in trades[-30:]][::-1])
    base["decision_watch"]=explain(state,base,decisions,trades,now,epoch)
    if market is not None:
        base["data_audit"]=audit(state,market,now)
    return base


def read_session(folder,now,market=None):
    # The writer publishes a new immutable generation before atomically replacing
    # state.json, then removes the previous generation. Retry a read racing it.
    for attempt in range(3):
        try:
            return session_snapshot(folder,now,market)
        except FileNotFoundError as exc:
            if attempt==2:
                return dict(name=folder.name,available=False,error=str(exc).replace(str(folder),"session"))
            time.sleep(.025)
        except (ValueError,TypeError,KeyError,StopIteration,OSError) as exc:
            return dict(name=folder.name,available=False,error=str(exc).replace(str(folder),"session"))


def read_market(path,now):
    try:
        # Never use the monitor's writer connection or initialize its schema.
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            row=db.execute("SELECT payload FROM polls ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                raise ValueError("No market polls yet")
            latest=display(json.loads(row["payload"]),now)
            counts={r["state"]:r["n"] for r in db.execute("SELECT state,COUNT(*) n FROM polls GROUP BY state")}
            coverage=db.execute("SELECT MIN(target) first,MAX(target) last,COUNT(DISTINCT target) seen,"
                                "COUNT(DISTINCT CASE WHEN state!='halted' THEN target END) usable FROM polls").fetchone()
            expected=max(1,(max(cutoff(now),coverage["last"])-coverage["first"])//HOUR+1)
            events=[dict(r) for r in db.execute("SELECT observed_at,component,previous,current,reason "
                                               "FROM events ORDER BY id DESC LIMIT 15")]
            for event in events:
                event["timestamp"]=stamp(event["observed_at"])
            return dict(available=True,latest=latest,poll_states=counts,events=events,
                        expected_hours=expected,observed_hours=coverage["seen"],usable_hours=coverage["usable"],
                        coverage_pct=100*coverage["usable"]/expected)
    except (sqlite3.Error,ValueError,KeyError,TypeError,OSError) as exc:
        return dict(available=False,error=str(exc).replace(str(path),"market database"))


def payload(sessions,market,now=None,wallets=()):
    now=int(time.time()) if now is None else now
    return dict(version="0.32.0",mode="paper_and_wallet_observation" if wallets else "paper_only",generated_at=stamp(now),
                sessions=[read_session(folder,now,market) for folder in sessions],
                market=read_market(market,now),
                wallets=[dashboard_wallet(folder,now) for folder in wallets])


class Handler(BaseHTTPRequestHandler):
    server_version="RebalanciumDashboard/0.32.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def send_content(self,code,body,kind):
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        if self.command!="HEAD":
            self.wfile.write(body)

    def do_GET(self):
        # Reject arbitrary Host values (including DNS rebinding to loopback).
        hosts=self.headers.get_all("Host",[])
        if len(hosts)!=1 or hosts[0].lower() not in self.server.allowed_hosts:
            self.send_content(403,b"Forbidden host","text/plain")
            return
        if self.path in STATIC:
            name,kind=STATIC[self.path]
            self.send_content(200,(WEB/name).read_bytes(),kind)
        elif self.path=="/api/dashboard":
            body=json.dumps(payload(self.server.sessions,self.server.market,wallets=self.server.wallets),allow_nan=False).encode()
            self.send_content(200,body,"application/json; charset=utf-8")
        else:
            self.send_content(404,b"Not found","text/plain")

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        self.send_content(405,b"Read-only dashboard","text/plain")


def server(port,sessions,market,listen="127.0.0.1",allow_hosts=(),wallets=()):
    address=ipaddress.IPv4Address(listen)
    names=set()
    for name in allow_hosts:
        if len(name)>253 or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",label)
                                    for label in name.split(".")):
            raise ValueError("Allowed hosts must be IPv4 addresses or DNS names without a port")
        names.add(name.lower())
    if not address.is_loopback and not names:
        raise ValueError("Non-loopback listening requires at least one explicit --allow-host")
    if address.is_loopback:
        names.update((str(address),"localhost"))
    http=ThreadingHTTPServer((str(address),port),Handler)
    http.sessions=tuple(sessions)
    http.market=market
    http.wallets=tuple(wallets)
    http.allowed_hosts={f"{name}:{http.server_port}" for name in names}
    if http.server_port==80:
        http.allowed_hosts.update(names)
    return http


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    parser.add_argument("--listen",default="127.0.0.1",help="IPv4 bind address; loopback by default")
    parser.add_argument("--allow-host",action="append",default=[],help="Allowed HTTP Host name without port; repeat as needed")
    parser.add_argument("--session",type=Path,action="append",help="Repeat for selected local session directories")
    parser.add_argument("--wallet-session",type=Path,action="append",default=[],help="Opt-in display of actual wallet balances on this dashboard")
    parser.add_argument("--market-db",type=Path,default=Path("reports/market-health/health.sqlite3"))
    args=parser.parse_args()
    sessions=args.session or [Path("reports/paper-personal"),Path("reports/paper-productive")]
    try:
        http=server(args.port,[p.resolve() for p in sessions],args.market_db.resolve(),args.listen,args.allow_host,[p.resolve() for p in args.wallet_session])
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
    with http:
        if not ipaddress.IPv4Address(args.listen).is_loopback:
            print("Warning: unauthenticated, unencrypted read-only LAN access; use only on a trusted network.",flush=True)
        for host in sorted(http.allowed_hosts):
            print(f"Visit http://{host}",flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
