#!/usr/bin/env python3
"""Prospective individual paper accounts. No wallet, keys or order API."""
import argparse
import csv
from decimal import Decimal
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

if __package__:
    from .qualify_strategies import PROFILES, sha, stamp
else:
    from qualify_strategies import PROFILES, sha, stamp

SOURCE = "https://data-api.binance.vision"
ASSETS = ("BTC", "ETH", "BNB", "SOL")
NAMES = tuple(p["profile"] for p in PROFILES)
HOUR = 3600
WARMUP = 4802
SETTLE = 60
MAX_FILL_AGE = 600


def request(endpoint, **params):
    url = SOURCE + endpoint + ("?" + urlencode(params) if params else "")
    with urlopen(Request(url, headers={"User-Agent": "Rebalancium/0.18.0"}), timeout=20) as result:
        return json.load(result)


def server_now():
    result = request("/api/v3/time")
    value = result["serverTime"]
    if type(value) is not int or abs(value / 1000 - time.time()) > 120:
        raise ValueError("Exchange clock differs from local UTC by more than two minutes")
    return value // 1000


def cutoff(now):
    return (now - SETTLE) // HOUR * HOUR


def prices(symbol, first, last):
    """Fetch exact closed hourly candles, rejecting missing or malformed rows."""
    data = []
    for begin in range(first, last + 1, 1000 * HOUR):
        finish = min(last, begin + 999 * HOUR)
        rows = request("/api/v3/klines", symbol=symbol + "USDT", interval="1h",
                       startTime=(begin-HOUR)*1000, endTime=finish*1000-1, limit=1000)
        expected = list(range(begin, finish+1, HOUR))
        if not isinstance(rows, list) or len(rows) != len(expected):
            raise ValueError(f"{symbol}: incomplete hourly candles")
        for t, row in zip(expected, rows):
            if (not isinstance(row, list) or len(row) != 12 or
                    row[0] != (t-HOUR)*1000 or row[6] != t*1000-1):
                raise ValueError(f"{symbol}: missing, reordered or invalid candle at {stamp(t)}")
            price = Decimal(row[4])
            if not price.is_finite() or price <= 0 or not math.isfinite(float(price)) or float(price) == 0:
                raise ValueError(f"{symbol}: invalid price")
            data.append(str(price))
    return data


def fetch_rows(first, last):
    series = [prices(symbol, first, last) for symbol in ASSETS]
    return [[t, *values] for t, values in zip(range(first, last+1, HOUR), zip(*series))]


def atomic_json(path, value):
    fd, tmp = tempfile.mkstemp(prefix=".partial-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(value, stream, indent=None, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_state(folder):
    with (folder / "state.json").open() as f:
        state = json.load(f)
    if state["schema"] != 1 or state["source"] != SOURCE or state["assets"] != list(ASSETS):
        raise ValueError("Unsupported session format")
    rows = state["candles"]
    if (len(rows) < WARMUP or rows[WARMUP-1][0] != state["start"] or
            any(len(row)!=5 or row[0] != rows[0][0]+i*HOUR for i,row in enumerate(rows))):
        raise ValueError("Invalid stored candle sequence")
    return state


def new_session(args, now, binary):
    values = (args.capital, args.fee_bps, args.fixed_fee, args.cash_apy)
    if not all(math.isfinite(x) for x in values) or not (
            args.capital > 0 and 0 <= args.fee_bps < 10000 and args.fixed_fee >= 0
            and args.cash_apy > -100):
        raise ValueError("Invalid capital, costs or hypothetical cash APY")
    start = cutoff(now)
    return dict(schema=1, source=SOURCE, assets=list(ASSETS), start=start,
                created=now, engine_sha256=sha(binary), initial_profile=args.profile,
                changes=[], skipped=[], capital=args.capital, fee_bps=args.fee_bps,
                fixed_fee=args.fixed_fee, cash_apy=args.cash_apy, report=None,
                candles=fetch_rows(start-(WARMUP-1)*HOUR, start))


def plan_update(state, now):
    last = state["candles"][-1][0]
    end = cutoff(now)
    if end < last:
        raise ValueError("Market clock moved backwards")
    if end == last:
        return False
    rows = fetch_rows(last+HOUR, end)
    # Every past close other than the latest is unavailable for new fills.
    # A late poll may not invent a current-close fill either.
    finished = server_now()
    if finished < now or cutoff(finished) != end:
        raise ValueError("Hourly boundary changed during download; retry")
    skip_end = end if finished-end > MAX_FILL_AGE else end-HOUR
    if skip_end >= last+HOUR:
        state["skipped"].append([last+HOUR, skip_end])
    state["candles"].extend(rows)
    return True


def report(state, folder, binary):
    """Rebuild deterministically using only previously accepted closes and decisions."""
    if sha(binary) != state["engine_sha256"]:
        raise ValueError("Engine changed; preserve this session and initialize a new one")
    if state["candles"][-1][0] == state["start"]:
        return
    with tempfile.TemporaryDirectory(dir=folder, prefix=".work-") as tmp:
        tmp = Path(tmp)
        stage = tmp / "report"
        stage.mkdir()
        cmd = [str(binary), "portfolio", "--individual", state["initial_profile"],
               "--controllers", "1", "--protection", "1", "--start", stamp(state["start"]),
               "--end", stamp(state["candles"][-1][0]), "--lookback", "4800",
               "--momentum", "2160", "--vol-window", "720", "--step", "24",
               "--risk-on", "80", "--risk-off", "20", "--target-vol", "30",
               "--band", "5", "--min-breadth", "75", "--confirm", "5",
               "--entry-breadth", "75", "--exit-breadth", "50",
               "--entry-confirm", "5", "--exit-confirm", "1"]
        for flag, key in (("--capital","capital"),("--fee-bps","fee_bps"),
                          ("--fixed-fee","fixed_fee"),("--cash-apy","cash_apy")):
            cmd += [flag, str(state[key])]
        for j,symbol in enumerate(ASSETS,1):
            path = tmp / (symbol + ".csv")
            with path.open("w") as f:
                writer = csv.writer(f)
                writer.writerow(("timestamp","price"))
                writer.writerows((stamp(row[0]),row[j]) for row in state["candles"])
            cmd += ["--asset" if j<=2 else "--observe", symbol+"="+str(path)]
        for t, name in state["changes"]:
            cmd += ["--profile-at",stamp(t)+"="+name]
        for a,b in state["skipped"]:
            cmd += ["--individual-skip",stamp(a)+","+stamp(b)]
        cmd += ["--equity",str(tmp/"equity.csv"),"--trades",str(tmp/"trades.csv")]
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if cp.returncode:
            raise RuntimeError(cp.stderr.strip())
        if sha(binary) != state["engine_sha256"]:
            raise ValueError("Engine changed during replay")
        summaries = list(csv.DictReader(cp.stdout.splitlines()))
        selected = next(r for r in summaries if r["strategy"]=="individual")
        (stage/"summary.csv").write_text(cp.stdout)
        with (tmp/"equity.csv").open() as f, (stage/"equity.csv").open("w") as out:
            reader = csv.DictReader(f)
            fields = ["timestamp","signal_timestamp","bullish_breadth_pct","hysteresis_open",
                      "individual_profile","individual_execution_skipped","individual_forecast_vol_pct",
                      "individual_target_risky_pct","individual_nav","individual_cash",
                      "individual_risky_pct","individual_BTC_weight_pct","individual_ETH_weight_pct"]
            writer = csv.DictWriter(out,fieldnames=fields,extrasaction="ignore")
            writer.writeheader()
            for latest in reader:
                writer.writerow(latest)
        with (tmp/"trades.csv").open() as f, (stage/"trades.csv").open("w") as out:
            reader = csv.DictReader(f)
            writer = csv.DictWriter(out,fieldnames=reader.fieldnames)
            writer.writeheader()
            writer.writerows(row for row in reader if row["strategy"]=="individual")
        # A previous committed history must never change on replay.
        if state["report"] is not None:
            for name in ("equity.csv","trades.csv"):
                old = (folder/state["report"]/name).read_bytes()
                if not (stage/name).read_bytes().startswith(old):
                    raise ValueError("Previously committed paper history changed")
        atomic_json(stage/"manifest.json",dict(source=SOURCE,engine_sha256=state["engine_sha256"],
                    start=stamp(state["start"]),end=stamp(state["candles"][-1][0]),
                    profile=state["initial_profile"],changes=state["changes"],skipped=state["skipped"],
                    capital=state["capital"],fee_bps=state["fee_bps"],fixed_fee=state["fixed_fee"],
                    hypothetical_cash_apy=state["cash_apy"],summary=selected,
                    active_profile=latest["individual_profile"],
                    hashes={p.name:sha(p) for p in stage.glob("*.csv")}))
        # Publish immutable generation first; the state file points to it only on success.
        destination = Path(tempfile.mkdtemp(prefix="snapshot-",dir=folder))
        destination.rmdir()
        for file in stage.iterdir():
            with file.open("rb") as stream:
                os.fsync(stream.fileno())
        fd=os.open(stage,os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(stage,destination)
        state["report"] = destination.name


def show(folder, state):
    last = state["candles"][-1][0]
    manifest=json.loads((folder/state["report"]/"manifest.json").read_text()) if state["report"] else {}
    print(json.dumps(dict(mode="paper_only",start=stamp(state["start"]),last_close=stamp(last),
          age_seconds=max(0,int(time.time())-last),
          stale=int(time.time())-last>HOUR+SETTLE,
          active_profile=manifest.get("active_profile",state["initial_profile"]),
          initial_profile=state["initial_profile"],
          portfolio=manifest.get("summary",{"final_usd":state["capital"],"trades":0}),
          requested_profile=state["changes"][-1][1] if state["changes"] else state["initial_profile"],
          changes=[[stamp(t),p] for t,p in state["changes"]],
          skipped_hours=sum((b-a)//HOUR+1 for a,b in state["skipped"]),
          hypothetical_cash_apy=state["cash_apy"],report=str(folder/state["report"]) if state["report"] else None,
          status=json.loads((folder/"status.json").read_text()) if (folder/"status.json").exists() else None),
          indent=2))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session",type=Path,required=True,help="Local private session directory")
    parser.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    sub=parser.add_subparsers(dest="action",required=True)
    init=sub.add_parser("init")
    init.add_argument("--profile",choices=NAMES,required=True)
    init.add_argument("--capital",type=float,default=1000)
    init.add_argument("--fee-bps",type=float,default=10)
    init.add_argument("--fixed-fee",type=float,default=.1)
    init.add_argument("--cash-apy",type=float,default=0,help="Hypothetical fixed APY, not a live yield")
    sub.add_parser("update")
    sub.add_parser("status")
    change=sub.add_parser("set-profile")
    change.add_argument("profile",choices=NAMES)
    args=parser.parse_args(argv)
    folder=args.session.resolve()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/".lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("Session already running",file=sys.stderr)
            return 1
        try:
            path=folder/"state.json"
            if args.action=="status":
                show(folder,read_state(folder))
                return 0
            binary=args.binary.resolve(strict=True)
            now=server_now()
            previous_report=None
            if args.action=="init":
                if path.exists():
                    raise ValueError("Session already initialized")
                state=new_session(args,now,binary)
                # The initial close may not be usable if setup crossed an hour.
                if cutoff(server_now())!=state["start"]:
                    raise ValueError("Hourly boundary changed during initialization; retry")
            else:
                state=read_state(folder)
                previous_report=state["report"]
                if sha(binary)!=state["engine_sha256"]:
                    raise ValueError("Engine changed; initialize a new session")
                if args.action=="set-profile":
                    latest=state["changes"][-1][0] if state["changes"] else state["start"]
                    effective=now+1
                    if effective<=latest or effective<=state["candles"][-1][0]:
                        raise ValueError("Profile request is not strictly prospective; retry")
                    state["changes"].append([effective,args.profile])
                elif plan_update(state,now):
                    report(state,folder,binary)
            atomic_json(path,state)
            # Keep only the latest committed replay; state carries the full history.
            if previous_report and previous_report!=state["report"]:
                shutil.rmtree(folder/previous_report,ignore_errors=True)
            atomic_json(folder/"status.json",dict(state="ready",observed_at=stamp(now),action=args.action))
            show(folder,state)
            return 0
        except Exception as exc:
            atomic_json(folder/"status.json",dict(state="halted",observed_at=stamp(int(time.time())),
                                                  action=args.action,error=str(exc)))
            print(f"Paper session halted: {exc}",file=sys.stderr)
            return 1


if __name__=="__main__":
    sys.exit(main())
