#!/usr/bin/env python3
"""Compare predefined portfolio regimes across named evaluation windows."""

import argparse
import concurrent.futures
import csv
from dataclasses import asdict, dataclass, replace
from itertools import product
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys

if __package__:
    from .robustness import validate_assets, write_reports, numeric
else:
    from robustness import validate_assets, write_reports, numeric


@dataclass(frozen=True)
class Parameters:
    confirm: int = 2
    min_breadth: int = 50
    risk_on_breadth: int = 75
    risk_on: int = 80
    target_vol: int = 30
    cash_apy: int = 0


@dataclass(frozen=True)
class ControllerParameters(Parameters):
    # Reuse yesterday's five-confirmation / 75% comparator.
    confirm: int = 5
    min_breadth: int = 75
    entry_breadth: int = 75
    exit_breadth: int = 50
    entry_confirm: int = 5
    exit_confirm: int = 1
    strong_trend: int = 20
    strong_vol: int = 50


BASE = Parameters()
CONTROLLER_BASE = ControllerParameters()
CONTROLLER_AXES = {
    "entry_breadth": (50, 75, 100),
    "exit_breadth": (0, 25, 50),
    "entry_confirm": (1, 3, 5, 7),
    "exit_confirm": (1, 2, 3),
    "strong_trend": (5, 10, 20, 40),
    "strong_vol": (30, 40, 50, 60),
    "risk_on": (80, 100),
}
CONTROLLER_PAIRS = (("entry_breadth", "exit_breadth"),
                    ("exit_breadth", "entry_confirm"),
                    ("strong_trend", "strong_vol"))

AXES = {
    "confirm": (1, 2, 3, 5, 7),
    "min_breadth": (25, 50, 75, 100),
    "risk_on_breadth": (50, 75, 100),
    "risk_on": (55, 80, 100),
    "target_vol": (20, 30, 40, 50),
    "cash_apy": (0, 2, 4),
}
PAIRS = (("min_breadth", "confirm"), ("risk_on", "target_vol"))
STRATEGIES = ("trend_vol", "cash_exit", "breadth_exit", "fixed_band", "buy_hold",
              "cash", "risky_asset", "gated_band", "adaptive_band", "adaptive_vol")
CONTROLLER_STRATEGIES = STRATEGIES + ("adaptive_vol_cash", "hysteresis_vol",
                                     "strength_vol", "strength_adaptive")
METRICS = ("final_usd", "return_pct", "cagr_pct", "max_drawdown_pct", "calmar",
           "trades", "fees_usd", "turnover_usd", "final_risky_pct", "full_cash_time_pct",
           "full_cash_exits", "full_cash_entries", "rejected_legs", "realized_vol_pct",
           "sortino_rf0", "max_underwater_days", "max_drawdown_recovery_days",
           "mean_risky_weight_pct", "up_capture_pct", "down_capture_pct")
OPTIONAL = {"cagr_pct", "calmar", "sortino_rf0", "max_drawdown_recovery_days",
            "up_capture_pct", "down_capture_pct"}


def scenarios(profile):
    if profile in ("controller-baseline", "controllers"):
        result = [("baseline", CONTROLLER_BASE)]
        seen = {CONTROLLER_BASE}
        if profile == "controller-baseline":
            return result
        groups = [(axis,) for axis in CONTROLLER_AXES] + list(CONTROLLER_PAIRS)
        for group in groups:
            for values in product(*(CONTROLLER_AXES[axis] for axis in group)):
                p = replace(CONTROLLER_BASE, **dict(zip(group, values)))
                if p.entry_breadth <= p.exit_breadth or p in seen:
                    continue
                seen.add(p)
                result.append(("__".join(f"{key}_{getattr(p,key)}" for key in group), p))
        return result
    result = [("baseline", BASE)]
    seen = {BASE}
    groups = [] if profile == "baseline" else [(axis,) for axis in AXES]
    if profile == "interactions":
        groups += list(PAIRS)
    for group in groups:
        for values in product(*(AXES[axis] for axis in group)):
            p = replace(BASE, **dict(zip(group, values)))
            if p.risk_on_breadth < p.min_breadth:
                if "risk_on_breadth" in group:
                    continue
                p = replace(p, risk_on_breadth=p.min_breadth)
            if p in seen:
                continue
            seen.add(p)
            result.append(("__".join(f"{key}_{getattr(p,key)}" for key in group), p))
    return result


def windows(specs):
    result = {}
    seen = set()
    for spec in specs:
        name, sep, values = spec.partition("=")
        dates = values.split(",")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or len(dates)!=2 or not all(dates):
            raise ValueError("Window must be NAME=START,END")
        if name in result or tuple(dates) in seen:
            raise ValueError(f"Duplicate window: {name}")
        seen.add(tuple(dates))
        result[name] = tuple(dates)
    return result


def evaluate(binary, assets, window, dates, scenario, p, args):
    cmd = [str(binary), "portfolio"]
    for name, path in assets.items():
        cmd.extend(["--asset", f"{name}={path}"])
    cmd.extend(["--start", dates[0], "--end", dates[1],
                "--weight", "55", "--risk-off", "20",
                "--lookback", "4800", "--momentum", "2160", "--vol-window", "720",
                "--step", "24", "--band", "5",
                "--min-breadth", str(p.min_breadth), "--risk-on-breadth", str(p.risk_on_breadth),
                "--confirm", str(p.confirm), "--risk-on", str(p.risk_on),
                "--target-vol", str(p.target_vol), "--cash-apy", str(p.cash_apy),
                "--capital", str(args.capital), "--fee-bps", str(args.fee_bps),
                "--fixed-fee", str(args.fixed_fee)])
    controllers = isinstance(p, ControllerParameters)
    if controllers:
        cmd.extend(["--controllers", "1"])
        for key in ("entry_breadth", "exit_breadth", "entry_confirm", "exit_confirm",
                    "strong_trend", "strong_vol"):
            cmd.extend(["--" + key.replace("_", "-"), str(getattr(p, key))])
    completed = subprocess.run(cmd, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError(f"{scenario}/{window}: {completed.stderr.strip()}")
    raw = list(csv.DictReader(completed.stdout.splitlines()))
    if tuple(r["strategy"] for r in raw)!=(CONTROLLER_STRATEGIES if controllers else STRATEGIES):
        raise RuntimeError("Unexpected portfolio strategy list")
    by_name = {r["strategy"]:r for r in raw}
    hold = float(by_name["buy_hold"]["return_pct"])
    hold_dd = float(by_name["buy_hold"]["max_drawdown_pct"])
    cash = float(by_name["cash"]["return_pct"])
    risky = float(by_name["risky_asset"]["return_pct"])
    result = []
    for r in raw:
        m = {key:numeric(r[key]) for key in METRICS}
        if any(m[key] is None for key in METRICS if key not in OPTIONAL):
            raise RuntimeError("Missing simulator metric")
        if (r["start"],r["end"])!=(raw[0]["start"],raw[0]["end"]):
            raise RuntimeError("Inconsistent evaluation boundaries")
        result.append(dict(window=window,scenario=scenario,strategy=r["strategy"],
                           start=r["start"],end=r["end"],assets=len(assets),
                           capital_usd=args.capital,fee_bps=args.fee_bps,fixed_fee_usd=args.fixed_fee,
                           **asdict(p),**m,
                           excess_hold_pp=m["return_pct"]-hold,
                           excess_cash_pp=m["return_pct"]-cash,
                           excess_risky_pp=m["return_pct"]-risky,
                           drawdown_vs_hold_pp=m["max_drawdown_pct"]-hold_dd))
    return result


def summarize(rows):
    def med(key):
        valid = [r[key] for r in rows if r[key] is not None]
        return statistics.median(valid) if valid else None
    def win(r):
        return r["excess_hold_pp"]>1e-8 and r["drawdown_vs_hold_pp"] < -1e-8
    return dict(observations=len(rows),
                beat_hold_count=sum(r["excess_hold_pp"]>1e-8 for r in rows),
                beat_cash_count=sum(r["excess_cash_pp"]>1e-8 for r in rows),
                beat_risky_count=sum(r["excess_risky_pp"]>1e-8 for r in rows),
                hold_and_lower_dd_count=sum(win(r) for r in rows),
                hold_cash_and_lower_dd_count=sum(win(r) and r["excess_cash_pp"]>1e-8 for r in rows),
                median_return_pct=med("return_pct"), median_cagr_pct=med("cagr_pct"),
                worst_return_pct=min(r["return_pct"] for r in rows),
                worst_drawdown_pct=max(r["max_drawdown_pct"] for r in rows),
                median_calmar=med("calmar"), median_sortino=med("sortino_rf0"),
                median_up_capture_pct=med("up_capture_pct"), median_down_capture_pct=med("down_capture_pct"),
                median_cash_time_pct=med("full_cash_time_pct"),
                median_risky_weight_pct=med("mean_risky_weight_pct"),
                median_fees_usd=med("fees_usd"), median_turnover_usd=med("turnover_usd"))


def reports(details):
    by_window = {}
    by_scenario = {}
    for r in details:
        by_window.setdefault((r["window"],r["strategy"]),[]).append(r)
        by_scenario.setdefault((r["scenario"],r["strategy"]),[]).append(r)
    window_rows = [dict(window=w,strategy=s,**summarize(rs))
                   for (w,s),rs in by_window.items()]
    scenario_rows = [dict(scenario=c,strategy=s,
                          **{k:rs[0][k] for k in asdict(CONTROLLER_BASE if "entry_breadth" in rs[0] else BASE)},**summarize(rs))
                     for (c,s),rs in by_scenario.items()]
    return {"detail.csv":details,"windows.csv":window_rows,"scenarios.csv":scenario_rows}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset",action="append",required=True,metavar="NAME=CSV")
    parser.add_argument("--window",action="append",required=True,metavar="NAME=START,END")
    parser.add_argument("--profile",choices=("baseline","axes","interactions","controller-baseline","controllers"),default="interactions")
    parser.add_argument("--jobs",type=int,default=4)
    parser.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    parser.add_argument("--output-dir",type=Path,default=Path("reports/portfolio-study"))
    parser.add_argument("--capital",type=float,default=1000)
    parser.add_argument("--fee-bps",type=float,default=10)
    parser.add_argument("--fixed-fee",type=float,default=.10)
    args=parser.parse_args(argv)
    try:
        if not 1<=args.jobs<=64:
            raise ValueError("--jobs must be between 1 and 64")
        if not all(math.isfinite(x) for x in (args.capital,args.fee_bps,args.fixed_fee)) or not (
                args.capital>0 and 0<=args.fee_bps<10000 and args.fixed_fee>=0):
            raise ValueError("Invalid account parameters")
        assets=validate_assets(args.asset)
        if not 2<=len(assets)<=12:
            raise ValueError("Portfolio requires 2-12 assets")
        dates=windows(args.window)
        plan=scenarios(args.profile)
        binary=args.binary.resolve(strict=True)
        tasks=[(w,t,s,p) for s,p in plan for w,t in dates.items()]
        print(f"{len(plan)} scenarios | {len(dates)} windows | {len(tasks)} runs | {args.jobs} workers",
              file=sys.stderr)
        def work(task):
            return evaluate(binary,assets,*task,args)
        details=[]
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for i,rs in enumerate(executor.map(work,tasks),1):
                details.extend(rs)
                if i%10==0 or i==len(tasks):
                    print(f"Completed {i}/{len(tasks)} runs",file=sys.stderr)
        write_reports(args.output_dir,reports(details),[binary,*assets.values()])
        print(f"Wrote {len(details)} strategy observations to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
