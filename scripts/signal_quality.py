#!/usr/bin/env python3
"""Paired sensor ablation, calibrated passive controls, and realized trade cycles."""

import argparse
import concurrent.futures
import csv
import math
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

if __package__:
    from .portfolio_study import windows, CONTROLLER_STRATEGIES, METRICS, OPTIONAL
    from .robustness import validate_assets, write_reports, numeric
else:
    from portfolio_study import windows, CONTROLLER_STRATEGIES, METRICS, OPTIONAL
    from robustness import validate_assets, write_reports, numeric

CONTROLLERS = CONTROLLER_STRATEGIES[-4:]
YEAR = 365.25 * 86400
MATCH_METRICS = ("mean_risky_weight_pct", "realized_vol_pct", "max_drawdown_pct")
CYCLE_FIELDS = ("window", "mode", "strategy", "entry", "exit_or_mark", "status",
                "duration_days", "entry_nav", "exit_nav", "return_pct",
                "cash_return_pct", "excess_cash_pp", "relative_cash_return_pct",
                "trades", "fees_usd")


def passive_metrics(times, cash, risky, weight):
    """Same initial allocation and centered elapsed-time log volatility as C++."""
    start = previous = peak = (1-weight)*cash[0] + weight*risky[0]
    prev_risky = weight*risky[0]/start
    worst = logs = squares = log_time = time_square = exposure = 0.0
    elapsed = times[-1]-times[0]
    for i in range(1,len(times)):
        dt = times[i]-times[i-1]
        value = (1-weight)*cash[i] + weight*risky[i]
        r = math.log(value/previous)
        logs += r
        squares += r*r
        log_time += r*dt
        time_square += dt*dt
        exposure += prev_risky*dt
        if value > peak:
            peak = value
        worst = max(worst,1-value/peak)
        previous = value
        prev_risky = weight*risky[i]/value
    drift = logs/elapsed
    variance = max(0.0,squares-2*drift*log_time+drift*drift*time_square)
    return dict(initial_weight_pct=100*weight,return_pct=100*(previous/start-1),
                mean_risky_weight_pct=100*exposure/elapsed,
                realized_vol_pct=100*math.sqrt(variance*YEAR/elapsed),
                max_drawdown_pct=100*worst)


def calibrated_control(times, cash, risky, grid, metric, target):
    # Grid search is valid even when volatility/drawdown is not monotone.
    i = min(range(len(grid)),key=lambda k:abs(grid[k][metric]-target))
    candidates = [grid[i]]
    # Refine any crossing adjacent to nearest grid point; report residual.
    for a,b in ((i-1,i),(i,i+1)):
        if a<0 or b>=len(grid):
            continue
        x,y=grid[a][metric],grid[b][metric]
        if x!=y and min(x,y)<=target<=max(x,y):
            w=(grid[a]["initial_weight_pct"]+
               (target-x)/(y-x)*(grid[b]["initial_weight_pct"]-grid[a]["initial_weight_pct"]))/100
            candidates.append(passive_metrics(times,cash,risky,w))
    return min(candidates,key=lambda x:abs(x[metric]-target))


def cycle_rows(window,mode,strategy,rows):
    """Identify actual zero-to-positive-to-zero holding cycles, not target changes."""
    out=[]
    nav,exposed,trades,fees=(strategy+"_"+x for x in ("nav","exposed","trades","fees"))
    start=None
    def finish(end,status):
        before,entry=start
        a,b=rows[before],rows[end]
        gross=float(b[nav])/float(a[nav])
        reference=float(b["cash_nav"])/float(a["cash_nav"])
        out.append(dict(window=window,mode=mode,strategy=strategy,
                        entry=rows[entry]["timestamp"],exit_or_mark=b["timestamp"],status=status,
                        duration_days=(int(b["seconds"])-int(rows[entry]["seconds"]))/86400,
                        entry_nav=float(a[nav]),exit_nav=float(b[nav]),
                        return_pct=100*(gross-1),cash_return_pct=100*(reference-1),
                        excess_cash_pp=100*(gross-reference),
                        relative_cash_return_pct=100*(gross/reference-1),
                        trades=int(b[trades])-int(a[trades]),
                        fees_usd=float(b[fees])-float(a[fees])))
    if rows[0][exposed]!="0":
        raise RuntimeError("Controller did not start in cash")
    for i in range(1,len(rows)):
        old,new=rows[i-1][exposed],rows[i][exposed]
        if old=="0" and new=="1":
            start=(i-1,i)
        elif old=="1" and new=="0":
            if start is None:
                raise RuntimeError("Exit without entry")
            finish(i,"closed")
            start=None
    if start is not None:
        finish(len(rows)-1,"open")
    return out


def cycle_summary(window,mode,strategy,cycles):
    closed=[r for r in cycles if r["status"]=="closed"]
    losses=sum(r["relative_cash_return_pct"] < -1e-8 for r in closed)
    wins=sum(r["relative_cash_return_pct"] > 1e-8 for r in closed)
    return dict(window=window,mode=mode,strategy=strategy,entries=len(cycles),
                closed_cycles=len(closed),open_cycles=len(cycles)-len(closed),
                winning_cycles=wins,losing_cycles=losses,tied_cycles=len(closed)-wins-losses,
                losing_cycle_pct=100*losses/len(closed) if closed else None,
                median_closed_days=statistics.median(r["duration_days"] for r in closed) if closed else None,
                median_closed_relative_cash_pct=statistics.median(
                    r["relative_cash_return_pct"] for r in closed) if closed else None,
                total_cycle_fees_usd=sum(r["fees_usd"] for r in cycles))


def run_case(args,assets,observers,dates,mode,omitted,diagnostics,extra_options=(),expected_strategies=CONTROLLER_STRATEGIES):
    cmd=[str(args.binary),"portfolio"]
    for flag,items in (("--asset",assets),("--observe",observers)):
        for name,path in items.items():
            cmd.extend([flag,f"{name}={path}"])
    cmd.extend(["--start",dates[0],"--end",dates[1],"--controllers","1",
                "--signal-universe","held" if mode=="held" else "all",
                "--weight","55","--risk-off","20","--risk-on","80",
                "--lookback","4800","--momentum","2160","--vol-window","720",
                "--step","24","--band","5","--target-vol","30",
                "--min-breadth","75","--risk-on-breadth","75","--confirm",str(args.entry_confirm),
                "--entry-breadth",str(args.entry_breadth),"--exit-breadth",str(args.exit_breadth),
                "--entry-confirm",str(args.entry_confirm),"--exit-confirm",str(args.exit_confirm),
                "--strong-trend","20","--strong-vol","50",
                "--cash-apy",str(args.cash_apy),"--capital",str(args.capital),
                "--fee-bps",str(args.fee_bps),"--fixed-fee",str(args.fixed_fee)])
    if diagnostics is not None:
        cmd.extend(["--diagnostics",str(diagnostics)])
    if omitted is not None:
        cmd.extend(["--exclude-signal",omitted])
    cmd.extend(extra_options)
    cp=subprocess.run(cmd,capture_output=True,text=True)
    if cp.returncode:
        raise RuntimeError(f"{mode}/{dates}: {cp.stderr.strip()}")
    raw=list(csv.DictReader(cp.stdout.splitlines()))
    if tuple(r["strategy"] for r in raw)!=expected_strategies:
        raise RuntimeError("Unexpected simulator strategy list")
    if diagnostics is None:
        return {r["strategy"]:r for r in raw},None
    with diagnostics.open() as f:
        curve=list(csv.DictReader(f))
    if len(curve)<2:
        raise RuntimeError("Missing diagnostic observations")
    return {r["strategy"]:r for r in raw},curve


def evaluate_window(args,assets,observers,window,dates):
    modes=[("all",None),("held",None)]+[
        ("without_"+name,name) for name in sorted((*assets,*observers))]
    detail,calibrated,cycles,summaries,contribution=[],[],[],[],[]
    base=None
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"curve.csv"
        for mode,omitted in modes:
            stats,curve=run_case(args,assets,observers,dates,mode,omitted,path)
            series=tuple((int(r["seconds"]),float(r["cash_nav"]),float(r["risky_asset_nav"]))
                         for r in curve)
            if base is None:
                base=series
                times,cash,risky=map(list,zip(*base))
                grid=[passive_metrics(times,cash,risky,i/args.grid_intervals)
                      for i in range(args.grid_intervals+1)]
                full=stats
            elif series!=base:
                raise RuntimeError("Reference series or common calendar changed during ablation")
            for strategy in CONTROLLERS:
                r=stats[strategy]
                m={k:numeric(r[k]) for k in METRICS}
                if any(m[k] is None for k in METRICS if k not in OPTIONAL):
                    raise RuntimeError("Missing simulator metrics")
                detail.append(dict(window=window,mode=mode,strategy=strategy,
                                   signal_assets=len(assets) if mode=="held" else
                                   len(assets)+len(observers)-(omitted is not None),
                                   entry_breadth=args.entry_breadth,exit_breadth=args.exit_breadth,
                                   entry_confirm=args.entry_confirm,exit_confirm=args.exit_confirm,
                                   capital_usd=args.capital,fee_bps=args.fee_bps,
                                   fixed_fee_usd=args.fixed_fee,cash_apy_pct=args.cash_apy,
                                   **m))
                for metric in MATCH_METRICS:
                    b=calibrated_control(times,cash,risky,grid,metric,m[metric])
                    lo=min(x[metric] for x in grid)
                    hi=max(x[metric] for x in grid)
                    calibrated.append(dict(window=window,mode=mode,strategy=strategy,
                        match_metric=metric,target=m[metric],benchmark_value=b[metric],
                        match_gap=m[metric]-b[metric],grid_min=lo,grid_max=hi,
                        outside_grid_range=int(m[metric]<lo-1e-8 or m[metric]>hi+1e-8),
                        benchmark_initial_weight_pct=b["initial_weight_pct"],
                        return_pct=m["return_pct"],benchmark_return_pct=b["return_pct"],
                        excess_return_pp=m["return_pct"]-b["return_pct"],
                        mean_risky_pct=m["mean_risky_weight_pct"],benchmark_mean_risky_pct=b["mean_risky_weight_pct"],
                        realized_vol_pct=m["realized_vol_pct"],benchmark_realized_vol_pct=b["realized_vol_pct"],
                        drawdown_pct=m["max_drawdown_pct"],benchmark_drawdown_pct=b["max_drawdown_pct"]))
                c=cycle_rows(window,mode,strategy,curve)
                cycles.extend(c)
                summary=cycle_summary(window,mode,strategy,c)
                # All actual controller fees must belong to a closed or marked open cycle.
                if abs(summary["total_cycle_fees_usd"]-m["fees_usd"])>1e-7*max(1,m["fees_usd"]):
                    raise RuntimeError("Cycle fee reconciliation failed")
                summaries.append(summary)
                if mode!="all":
                    f=full[strategy]
                    contribution.append(dict(window=window,mode=mode,
                        excluded_sensor=omitted or "(all extra observers)",strategy=strategy,
                        full_return_pct=float(f["return_pct"]),reduced_return_pct=m["return_pct"],
                        sensor_return_contribution_pp=float(f["return_pct"])-m["return_pct"],
                        full_drawdown_pct=float(f["max_drawdown_pct"]),reduced_drawdown_pct=m["max_drawdown_pct"],
                        sensor_drawdown_contribution_pp=float(f["max_drawdown_pct"])-m["max_drawdown_pct"]))
    return dict(detail=detail,calibrated=calibrated,cycles=cycles,
                cycle_summary=summaries,sensor_contribution=contribution)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset",action="append",required=True,metavar="NAME=CSV")
    parser.add_argument("--observe",action="append",required=True,metavar="NAME=CSV")
    parser.add_argument("--window",action="append",required=True,metavar="NAME=START,END")
    parser.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    parser.add_argument("--output-dir",type=Path,default=Path("reports/signal-quality"))
    parser.add_argument("--jobs",type=int,default=4)
    parser.add_argument("--grid-intervals",type=int,default=200)
    parser.add_argument("--entry-breadth",type=float,default=75)
    parser.add_argument("--exit-breadth",type=float,default=50)
    parser.add_argument("--entry-confirm",type=int,default=5)
    parser.add_argument("--exit-confirm",type=int,default=1)
    parser.add_argument("--capital",type=float,default=1000)
    parser.add_argument("--fee-bps",type=float,default=10)
    parser.add_argument("--fixed-fee",type=float,default=.10)
    parser.add_argument("--cash-apy",type=float,default=0)
    args=parser.parse_args(argv)
    try:
        if not (1<=args.jobs<=64 and 10<=args.grid_intervals<=1000 and
                0<=args.exit_breadth<args.entry_breadth<=100 and
                args.entry_confirm>0 and args.exit_confirm>0 and
                args.capital>0 and 0<=args.fee_bps<10000 and args.fixed_fee>=0 and args.cash_apy>-100
                and all(math.isfinite(x) for x in (args.capital,args.fee_bps,args.fixed_fee,args.cash_apy))):
            raise ValueError("Invalid study parameters")
        combined=validate_assets(args.asset+args.observe)
        names=[s.partition("=")[0] for s in args.asset]
        assets={name:combined[name] for name in names}
        observers={name:path for name,path in combined.items() if name not in assets}
        if len(assets)<2 or len(combined)>12:
            raise ValueError("Requires 2 or more tradable assets and at most 12 total series")
        dates=windows(args.window)
        args.binary=args.binary.resolve(strict=True)
        print(f"{len(dates)} windows | {len(combined)+2} signal modes | "
              f"{len(dates)*(len(combined)+2)} runs | {args.grid_intervals+1} passive allocations per window",
              file=sys.stderr)
        output={name+".csv":[] for name in ("detail","calibrated","cycles","cycle_summary","sensor_contribution")}
        def work(item):
            return evaluate_window(args,assets,observers,*item)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for window,reports in zip(dates,executor.map(work,dates.items())):
                for name,rows in reports.items():
                    output[name+".csv"].extend(rows)
                print(f"Completed {window}",file=sys.stderr)
        write_reports(args.output_dir,output,[args.binary,*combined.values()],
                      empty_headers={"cycles.csv":CYCLE_FIELDS})
        print(f"Wrote {len(output['detail.csv'])} controller observations to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
