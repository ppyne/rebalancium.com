#!/usr/bin/env python3
"""Deterministic sensitivity experiments using the C++ regime simulator."""

import argparse
import concurrent.futures
import csv
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from itertools import product
from pathlib import Path
import math
import re
import statistics
import subprocess
import sys
import tempfile


@dataclass(frozen=True)
class Parameters:
    lookback_days: int = 200
    momentum_days: int = 90
    risk_on: int = 80
    risk_off: int = 20
    step_hours: int = 24
    fee_bps: int = 10


BASE = Parameters()
AXES = {
    "lookback_days": (50, 100, 150, 200, 250, 300),
    "momentum_days": (30, 60, 90, 120, 180),
    "risk_on": (60, 70, 80, 90),
    "risk_off": (0, 10, 20, 30, 40),
    "step_hours": (4, 12, 24, 72),
    "fee_bps": (1, 5, 10, 30, 50),
}
PAIRS = (("lookback_days", "momentum_days"),
         ("risk_on", "risk_off"),
         ("step_hours", "fee_bps"))
STRATEGIES = ("sma", "ema", "momentum", "trend_combo", "trend_vol",
              "fixed_band", "buy_hold", "cash", "risky_asset")
PARAM_FIELDS = tuple(asdict(BASE))
CONTEXT_FIELDS = ("start", "end", "capital_usd", "fixed_fee_usd", "cash_apy_pct")
METRICS = ("final_usd", "return_pct", "cagr_pct", "max_drawdown_pct", "calmar",
           "trades", "turnover_usd", "fees_usd")


@dataclass(frozen=True)
class Scenario:
    name: str
    family: str
    params: Parameters


def scenarios(profile):
    """Baseline, all single-axis deviations, then nonduplicate pair deviations."""
    result = [Scenario("baseline", "baseline", BASE)]
    seen = {BASE}
    groups = [(axis,) for axis in AXES]
    if profile == "interactions":
        groups += list(PAIRS)
    for group in groups:
        for values in product(*(AXES[axis] for axis in group)):
            p = replace(BASE, **dict(zip(group, values)))
            if p in seen or p.risk_off >= p.risk_on:
                continue
            seen.add(p)
            name = "__".join(f"{axis}_{value}" for axis, value in zip(group, values))
            result.append(Scenario(name, "+".join(group), p))
    return result


def numeric(value):
    if value == "":
        return None
    n = float(value)
    if not math.isfinite(n):
        raise ValueError(f"Nonfinite simulator metric: {value}")
    return n


def evaluate(binary, asset, path, scenario, args):
    p = scenario.params
    cmd = [str(binary), "regime", str(path),
           "--start", args.start, "--end", args.end,
           "--lookback", str(p.lookback_days * 24),
           "--momentum", str(p.momentum_days * 24),
           "--vol-window", "720", "--step", str(p.step_hours),
           "--risk-on", str(p.risk_on), "--risk-off", str(p.risk_off),
           "--fee-bps", str(p.fee_bps), "--weight", "55",
           "--target-vol", "30", "--band", "5",
           "--capital", str(args.capital), "--fixed-fee", str(args.fixed_fee),
           "--cash-apy", str(args.cash_apy)]
    completed = subprocess.run(cmd, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError(f"{asset}/{scenario.name}: {completed.stderr.strip()}")
    raw = list(csv.DictReader(completed.stdout.splitlines()))
    if tuple(r["strategy"] for r in raw) != STRATEGIES:
        raise RuntimeError("Unexpected simulator strategy list")
    if any((r["start"], r["end"]) != (raw[0]["start"], raw[0]["end"]) for r in raw):
        raise RuntimeError("Inconsistent simulator evaluation dates")
    by_name = {r["strategy"]: r for r in raw}
    hold = float(by_name["buy_hold"]["return_pct"])
    risky = float(by_name["risky_asset"]["return_pct"])
    hold_dd = float(by_name["buy_hold"]["max_drawdown_pct"])
    rows = []
    for r in raw:
        metrics = {k: numeric(r[k]) for k in METRICS}
        if any(metrics[k] is None for k in METRICS if k not in ("calmar", "cagr_pct")):
            raise RuntimeError("Missing simulator metric")
        rows.append(dict(scenario=scenario.name, family=scenario.family, asset=asset,
                         **asdict(p), strategy=r["strategy"], start=r["start"], end=r["end"],
                         capital_usd=args.capital, fixed_fee_usd=args.fixed_fee, cash_apy_pct=args.cash_apy,
                         **metrics, excess_hold_pp=metrics["return_pct"] - hold,
                         excess_risky_pp=metrics["return_pct"] - risky,
                         drawdown_vs_hold_pp=metrics["max_drawdown_pct"] - hold_dd))
    return rows


def aggregate(rows):
    """Descriptive counts and medians, not independent statistical trials."""
    def median(key):
        values = [r[key] for r in rows if r[key] is not None]
        return statistics.median(values) if values else None

    wins = [r["excess_hold_pp"] > 1e-8 for r in rows]
    risky_wins = [r["excess_risky_pp"] > 1e-8 for r in rows]
    lower_dd = [r["drawdown_vs_hold_pp"] < -1e-8 for r in rows]
    return dict(observations=len(rows),
                beat_hold_count=sum(wins), beat_risky_count=sum(risky_wins),
                lower_drawdown_count=sum(lower_dd),
                beat_hold_and_lower_drawdown_count=sum(w and d for w, d in zip(wins, lower_dd)),
                median_return_pct=median("return_pct"), median_cagr_pct=median("cagr_pct"),
                median_calmar=median("calmar"), median_excess_hold_pp=median("excess_hold_pp"),
                worst_excess_hold_pp=min(r["excess_hold_pp"] for r in rows),
                median_excess_risky_pp=median("excess_risky_pp"),
                worst_excess_risky_pp=min(r["excess_risky_pp"] for r in rows),
                worst_drawdown_pct=max(r["max_drawdown_pct"] for r in rows),
                median_fees_usd=median("fees_usd"), median_turnover_usd=median("turnover_usd"))


def summaries(details):
    by_scenario = {}
    by_asset = {}
    for r in details:
        by_scenario.setdefault((r["scenario"], r["strategy"]), []).append(r)
        by_asset.setdefault((r["asset"], r["strategy"]), []).append(r)
        by_asset.setdefault(("ALL", r["strategy"]), []).append(r)
    scenario_rows = [dict(scenario=s, family=rs[0]["family"], strategy=t,
                          **{k: rs[0][k] for k in (*PARAM_FIELDS, *CONTEXT_FIELDS)}, **aggregate(rs))
                     for (s, t), rs in by_scenario.items()]
    overview_rows = [dict(asset=a, strategy=t,
                          **{k: rs[0][k] for k in CONTEXT_FIELDS}, **aggregate(rs))
                     for (a, t), rs in by_asset.items()]
    return scenario_rows, overview_rows


def validate_hourly(path):
    """Reject daily/minute data; permit missing hourly candles on one UTC grid."""
    previous = None
    hourly = intervals = 0
    with path.open(encoding="utf-8", newline="") as stream:
        for line in stream:
            if not line.strip() or line.startswith("#") or line.strip() == "timestamp,price":
                continue
            stamp = line.split(",", 1)[0]
            current = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
            if previous is not None:
                seconds = (current - previous).total_seconds()
                if seconds <= 0 or seconds % 3600:
                    raise ValueError(f"{path}: expected increasing hourly UTC closes")
                intervals += 1
                hourly += seconds == 3600
            previous = current
    if not intervals or hourly * 2 <= intervals:
        raise ValueError(f"{path}: most adjacent closes must be one hour apart")


def validate_assets(specs):
    result = {}
    paths = set()
    for spec in specs:
        name, sep, path = spec.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name.upper() == "ALL":
            raise ValueError("Asset must be NAME=CSV with a unique name (not ALL)")
        if name in result:
            raise ValueError(f"Duplicate asset name: {name}")
        p = Path(path).resolve(strict=True)
        if not p.is_file():
            raise ValueError(f"Asset input is not a file: {p}")
        stat = p.stat()
        identity = (stat.st_dev, stat.st_ino)
        if identity in paths:
            raise ValueError(f"Duplicate asset input: {p}")
        paths.add(identity)
        validate_hourly(p)
        result[name] = p
    return result


def write_reports(destination, reports, protected):
    # Stage complete files before replacing reports. Reject input aliases.
    destination.mkdir(parents=True, exist_ok=True)
    for name in reports:
        target = destination / name
        for source in protected:
            if target.resolve() == source.resolve() or (target.exists() and target.samefile(source)):
                raise ValueError(f"Report conflicts with input: {target}")
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        for name, rows in reports.items():
            with (Path(tmp) / name).open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        for name in reports:
            (Path(tmp) / name).replace(destination / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", action="append", required=True, metavar="NAME=CSV",
                        help="Hourly price CSV; repeat for each asset")
    parser.add_argument("--start", required=True, help="Common exact evaluation close (UTC)")
    parser.add_argument("--end", required=True, help="Common exact evaluation close (UTC)")
    parser.add_argument("--profile", choices=("axes", "interactions"), default="interactions")
    parser.add_argument("--jobs", type=int, default=4, help="Parallel simulator processes")
    parser.add_argument("--binary", type=Path, default=Path("./rebalancium"))
    parser.add_argument("--output-dir", type=Path, default=Path("reports/robustness"))
    parser.add_argument("--capital", type=float, default=1000)
    parser.add_argument("--fixed-fee", type=float, default=.10)
    parser.add_argument("--cash-apy", type=float, default=0)
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.jobs <= 64:
            raise ValueError("--jobs must be between 1 and 64")
        if (not all(math.isfinite(x) for x in (args.capital, args.fixed_fee, args.cash_apy))
                or args.capital <= 0 or args.fixed_fee < 0 or args.cash_apy <= -100):
            raise ValueError("Invalid account parameters")
        assets = validate_assets(args.asset)
        binary = args.binary.resolve(strict=True)
        plan = scenarios(args.profile)
        tasks = [(asset, path, s) for s in plan for asset, path in assets.items()]
        print(f"{len(plan)} scenarios | {len(assets)} assets | {len(tasks)} runs | "
              f"{args.jobs} workers", file=sys.stderr)

        def work(task):
            return evaluate(binary, *task, args)

        details = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            # map preserves the plan order regardless of process completion order.
            for i, rows in enumerate(executor.map(work, tasks), 1):
                details.extend(rows)
                if i == len(tasks) or i % 20 == 0:
                    print(f"Completed {i}/{len(tasks)} runs", file=sys.stderr)
        if len({(r["start"], r["end"]) for r in details}) != 1:
            raise RuntimeError("Assets must share the same evaluation dates")
        per_scenario, overview = summaries(details)
        write_reports(args.output_dir, {"detail.csv": details,
                                       "scenarios.csv": per_scenario,
                                       "overview.csv": overview},
                      [binary, *assets.values()])
        print(f"Wrote {len(details)} strategy observations to {args.output_dir}", file=sys.stderr)
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
