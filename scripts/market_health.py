#!/usr/bin/env python3
"""Read-only multi-venue market health monitor; never drives paper or real orders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
import fcntl
from itertools import combinations
import json
import math
from pathlib import Path
import sqlite3
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

if __package__:
    from .qualify_strategies import stamp
else:
    from qualify_strategies import stamp

ASSETS = ("BTC", "ETH", "BNB", "SOL")
PROVIDERS = {
    "binance": "https://data-api.binance.vision",
    "bybit": "https://api.bybit.com",
    "okx": "https://www.okx.com",
}
HOUR = 3600
SETTLE = 60
MAX_CLOCK_SKEW = 120
MAX_POLL_AGE = 900
POLICY = "complete-venue-pair-v1"


def cutoff(now):
    return (int(now)-SETTLE)//HOUR*HOUR


def request(provider, endpoint, **params):
    url = PROVIDERS[provider]+endpoint+("?" + urlencode(params) if params else "")
    with urlopen(Request(url, headers={"User-Agent":"Rebalancium-MarketHealth/0.19.1"}),
                 timeout=8) as response:
        return json.load(response)


def integer(value):
    if type(value) is int or (isinstance(value,str) and value.isascii() and value.isdigit()):
        return int(value)
    raise ValueError("Invalid integer timestamp")


def checked_payload(provider, data):
    if not isinstance(data,dict):
        raise ValueError("Invalid response object")
    if provider=="bybit" and data.get("retCode")!=0:
        raise ValueError("Bybit API error: "+str(data.get("retCode")))
    if provider=="okx" and data.get("code")!="0":
        raise ValueError("OKX API error: "+str(data.get("code")))
    return data


def server_time(provider):
    if provider=="binance":
        return integer(request(provider,"/api/v3/time")["serverTime"])/1000
    if provider=="bybit":
        data=checked_payload(provider,request(provider,"/v5/market/time"))
        return integer(data["result"]["timeNano"])/1e9
    data=checked_payload(provider,request(provider,"/api/v5/public/time"))
    return integer(data["data"][0]["ts"])/1000


def price(value):
    if not isinstance(value,str):
        raise ValueError("Price must be a decimal string")
    p=Decimal(value)
    if not p.is_finite() or p<=0 or not math.isfinite(float(p)) or float(p)==0:
        raise ValueError("Invalid close price")
    return str(p)


def exact_close(provider, asset, target):
    """Select the exact hour, never the latest potentially unfinished candle."""
    opening=(target-HOUR)*1000
    ending=target*1000
    if provider=="binance":
        rows=request(provider,"/api/v3/klines",symbol=asset+"USDT",interval="1h",
                     startTime=opening,endTime=ending-1,limit=1)
    elif provider=="bybit":
        data=checked_payload(provider,request(provider,"/v5/market/kline",category="spot",
                symbol=asset+"USDT",interval="60",start=opening,end=ending-1,limit=2))
        if data["result"].get("symbol")!=asset+"USDT" or data["result"].get("category")!="spot":
            raise ValueError("Incorrect Bybit market")
        rows=data["result"]["list"]
    else:
        data=checked_payload(provider,request(provider,"/api/v5/market/history-candles",
                instId=asset+"-USDT",bar="1H",after=ending,limit=2))
        rows=data["data"]
    if not isinstance(rows,list) or any(not isinstance(r,list) or not r for r in rows):
        raise ValueError("Invalid candle response")
    matches=[r for r in rows if integer(r[0])==opening]
    if len(matches)!=1:
        raise ValueError("Missing or duplicate exact hourly candle")
    row=matches[0]
    if provider=="binance" and (len(row)!=12 or integer(row[6])!=ending-1):
        raise ValueError("Invalid Binance close timestamp")
    if provider=="bybit" and len(row)!=7:
        raise ValueError("Invalid Bybit candle")
    if provider=="okx" and (len(row)!=9 or row[8]!="1"):
        raise ValueError("Unconfirmed or invalid OKX candle")
    return price(row[4])


def provider_poll(provider,target):
    started=time.monotonic()
    result=dict(state="unavailable",clock_skew_seconds=None,prices={},errors={})
    try:
        remote=server_time(provider)
        skew=remote-time.time()
        result["clock_skew_seconds"]=round(skew,3)
        if abs(skew)>MAX_CLOCK_SKEW or remote<target+SETTLE:
            raise ValueError("Clock mismatch or candle not settled")
        for asset in ASSETS:
            try:
                result["prices"][asset]=exact_close(provider,asset,target)
            except Exception as exc:
                result["errors"][asset]=str(exc)[:300]
        count=len(result["prices"])
        result["state"]="ready" if count==len(ASSETS) else "partial" if count else "unavailable"
    except Exception as exc:
        result["errors"]["clock"]=str(exc)[:300]
    result["elapsed_ms"]=round((time.monotonic()-started)*1000)
    return result


def distance(a,b):
    a,b=Decimal(a),Decimal(b)
    return float(Decimal(20000)*abs(a-b)/(a+b))


def decide(providers,max_bps):
    """Require one unambiguous complete agreeing venue pair, never mix legs."""
    complete=[name for name in PROVIDERS if providers[name]["state"]=="ready"]
    pairs={}
    for a,b in combinations(PROVIDERS,2):
        distances={asset:distance(providers[a]["prices"][asset],providers[b]["prices"][asset])
                   for asset in ASSETS if asset in providers[a]["prices"] and asset in providers[b]["prices"]}
        pairs[a+"/"+b]=dict(deviation_bps=distances,
                            agree=a in complete and b in complete and len(distances)==len(ASSETS)
                            and max(distances.values())<=max_bps)
    agreeing=[tuple(k.split("/")) for k,v in pairs.items() if v["agree"]]
    state="halted"
    selected=None
    reason="insufficient_complete_providers"
    if len(agreeing)==3:
        state,selected,reason="healthy","binance","all_providers_agree"
    elif len(agreeing)==1:
        selected=agreeing[0][0]
        if selected=="binance":
            state,reason="degraded","primary_confirmed_by_one_peer"
        else:
            state,reason="fallback","secondary_pair_agrees"
    elif len(agreeing)==2:
        reason="ambiguous_agreement"
    elif len(complete)>=2:
        reason="price_disagreement"
    return dict(state=state,reason=reason,selected_provider=selected,
                reference_prices=providers[selected]["prices"] if selected else None,pairs=pairs)


def collect(max_bps):
    started=int(time.time())
    target=cutoff(started)
    with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
        providers=dict(zip(PROVIDERS,pool.map(lambda n:provider_poll(n,target),PROVIDERS)))
    ended=int(time.time())
    result=decide(providers,max_bps)
    if ended<started or cutoff(ended)!=target:
        result.update(state="halted",reason="clock_or_hour_changed_during_poll",
                      selected_provider=None,reference_prices=None)
    return dict(observed_at=ended,target=target,started_at=started,providers=providers,
                max_deviation_bps=max_bps,**result)


@contextmanager
def connect(path):
    db=sqlite3.connect(path,timeout=10)
    try:
        db.row_factory=sqlite3.Row
        db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS polls (id INTEGER PRIMARY KEY, observed_at INTEGER NOT NULL,
            target INTEGER NOT NULL, state TEXT NOT NULL, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS polls_target ON polls(target);
        CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, poll_id INTEGER NOT NULL,
            observed_at INTEGER NOT NULL, component TEXT NOT NULL, previous TEXT, current TEXT NOT NULL,
            reason TEXT NOT NULL);
        """)
        yield db
    finally:
        db.close()


def record(db,result):
    policy=json.dumps(dict(policy=POLICY,providers=list(PROVIDERS),assets=list(ASSETS),
                           max_deviation_bps=result["max_deviation_bps"]),sort_keys=True)
    with db:
        previous=db.execute("SELECT payload FROM polls ORDER BY id DESC LIMIT 1").fetchone()
        old=json.loads(previous["payload"]) if previous else None
        configured=db.execute("SELECT value FROM metadata WHERE key='policy'").fetchone()
        if configured and configured["value"]!=policy:
            raise ValueError("Monitor policy changed; use a new database")
        if old and (result["target"]<old["target"] or result["observed_at"]<old["observed_at"]):
            raise ValueError("Local time moved backwards; no observation committed")
        if not configured:
            db.execute("INSERT INTO metadata VALUES('policy',?)",(policy,))
        # Prices from a previously observed finalized candle must not silently change.
        # Compare with ALL prior observations of the same target, including failed polls.
        seen={}
        for row in db.execute("SELECT payload FROM polls WHERE target=?",(result["target"],)):
            for name,p in json.loads(row["payload"])["providers"].items():
                for asset,value in p["prices"].items():
                    seen.setdefault((name,asset),set()).add(Decimal(value))
        revised=False
        for name,p in result["providers"].items():
            for asset,value in p["prices"].items():
                prior=seen.get((name,asset),set())
                if prior and (len(prior)>1 or Decimal(value) not in prior):
                    p["errors"][asset]="Previously observed close changed"
                    p["state"]="revised"
                    revised=True
        if revised and result["reason"]!="clock_or_hour_changed_during_poll":
            result.update(decide(result["providers"],result["max_deviation_bps"]))
        cursor=db.execute("INSERT INTO polls(observed_at,target,state,payload) VALUES(?,?,?,?)",
                          (result["observed_at"],result["target"],result["state"],
                           json.dumps(result,allow_nan=False)))
        components={"monitor":(result["state"],result["reason"])}
        components.update({name:(p["state"],json.dumps(p["errors"],sort_keys=True))
                           for name,p in result["providers"].items()})
        for component,(current,reason) in components.items():
            prior=(old["state"] if component=="monitor" else old["providers"][component]["state"]) if old else None
            if prior!=current or (component=="monitor" and old and old["reason"]!=reason):
                db.execute("INSERT INTO events(poll_id,observed_at,component,previous,current,reason) VALUES(?,?,?,?,?,?)",
                           (cursor.lastrowid,result["observed_at"],component,prior,current,reason))
    return result


def display(result,now=None):
    now=int(time.time()) if now is None else now
    view=dict(result)
    view["target_close"]=stamp(result["target"])
    view["observed_at_utc"]=stamp(result["observed_at"])
    view["data_age_seconds"]=now-result["target"]
    view["poll_age_seconds"]=now-result["observed_at"]
    stale=(now<result["observed_at"] or cutoff(now)!=result["target"] or
           now-result["observed_at"]>MAX_POLL_AGE)
    view["stale"]=stale
    view["reference_usable_now"]=not stale and result["selected_provider"] is not None
    return view


def summary(db,now=None):
    now=int(time.time()) if now is None else now
    rows=list(db.execute("SELECT target,state,payload FROM polls ORDER BY id"))
    if not rows:
        raise ValueError("No market observations")
    latest=json.loads(rows[-1]["payload"])
    observed={r["target"] for r in rows}
    usable={r["target"] for r in rows if r["state"]!="halted"}
    healthy={r["target"] for r in rows if r["state"]=="healthy"}
    expected=max(1,(cutoff(now)-min(observed))//HOUR+1)
    counts={s:sum(r["state"]==s for r in rows) for s in ("healthy","degraded","fallback","halted")}
    providers={n:{s:0 for s in ("ready","partial","unavailable","revised")} for n in PROVIDERS}
    for r in rows:
        for n,p in json.loads(r["payload"])["providers"].items():
            providers[n][p["state"]]+=1
    return dict(first_target=stamp(min(observed)),last_target=stamp(max(observed)),polls=len(rows),
                poll_states=counts,provider_poll_states=providers,expected_hours=expected,
                observed_hours=len(observed),missing_hours=max(0,expected-len(observed)),
                usable_hours_at_least_once=len(usable),healthy_hours_at_least_once=len(healthy),
                usable_hour_coverage_pct=100*len(usable)/expected,
                last=display(latest,now))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=Path("reports/market-health/health.sqlite3"))
    sub=parser.add_subparsers(dest="action",required=True)
    poll=sub.add_parser("poll")
    poll.add_argument("--max-deviation-bps",type=float,default=50)
    for action in ("status","summary"):
        sub.add_parser(action)
    for action in ("events","history"):
        sub.add_parser(action).add_argument("--limit",type=int,default=20)
    args=parser.parse_args(argv)
    try:
        if args.action=="poll":
            if not math.isfinite(args.max_deviation_bps) or not 0<args.max_deviation_bps<10000:
                raise ValueError("Invalid deviation threshold")
            args.db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            with args.db.with_suffix(args.db.suffix+".lock").open("a") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with connect(args.db) as db:
                    result=record(db,collect(args.max_deviation_bps))
                    print(json.dumps(display(result),indent=2))
                    return 1 if result["state"]=="halted" else 0
        if not args.db.is_file():
            raise ValueError("No monitor database; run poll first")
        with connect(args.db) as db:
            if args.action=="summary":
                result=summary(db)
            elif args.action=="status":
                row=db.execute("SELECT payload FROM polls ORDER BY id DESC LIMIT 1").fetchone()
                if not row:
                    raise ValueError("No market observations")
                result=display(json.loads(row["payload"]))
            else:
                if not 1<=args.limit<=10000:
                    raise ValueError("Invalid report limit")
                if args.action=="events":
                    result=[dict(r) for r in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?",(args.limit,))]
                else:
                    result=[display(json.loads(r["payload"])) for r in db.execute(
                        "SELECT payload FROM polls ORDER BY id DESC LIMIT ?",(args.limit,))]
            print(json.dumps(result,indent=2))
        return 0
    except Exception as exc:
        print("Market monitor: "+str(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
