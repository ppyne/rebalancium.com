#!/usr/bin/env python3
"""Compare causal capital protection overlays with their unprotected controller."""
import argparse
import concurrent.futures
import math
from pathlib import Path
import sys
import tempfile

if __package__:
    from .signal_processing import utc_seconds, segment_metrics
    from .signal_quality import run_case, passive_metrics, calibrated_control, CONTROLLER_STRATEGIES
    from .robustness import validate_assets, write_reports
else:
    from signal_processing import utc_seconds, segment_metrics
    from signal_quality import run_case, passive_metrics, calibrated_control, CONTROLLER_STRATEGIES
    from robustness import validate_assets, write_reports

OVERLAYS = ("capital_floor", "trailing_floor", "drawdown_control", "recovery_control")
CONTROLS = ("periodic_20", "periodic_40")
NAMES = ("hysteresis_vol", *OVERLAYS, *CONTROLS)
CASES = (
    ("n2_sma_smooth", "held", "sma", 168),
    ("n4_sma_raw", "all", "sma", 1),
    ("n4_ema_raw", "all", "ema", 1),
)


def protection_metrics(nav, fraction):
    """Observe violations at sampled closes; these are not guaranteed floors."""
    peak=nav[0]
    fixed_breaches=trailing_breaches=0
    worst_fixed=worst_trailing=0.
    for value in nav:
        peak=max(peak,value)
        fixed_gap=max(0.,fraction*nav[0]-value)
        trailing_gap=max(0.,fraction*peak-value)
        fixed_breaches+=fixed_gap>1e-9
        trailing_breaches+=trailing_gap>1e-9
        worst_fixed=max(worst_fixed,fixed_gap)
        worst_trailing=max(worst_trailing,trailing_gap)
    return dict(fixed_floor_breach_closes=fixed_breaches,
                trailing_floor_breach_closes=trailing_breaches,
                worst_fixed_shortfall_usd=worst_fixed,
                worst_trailing_shortfall_usd=worst_trailing)


def evaluate(args,assets,observers,bounds,case):
    name,mode,ma,span=case
    excluded=[]
    if mode=="all":
        for sensor in list(observers)[2:]:
            excluded.extend(("--exclude-signal",sensor))
    with tempfile.TemporaryDirectory() as tmp:
        stats,curve=run_case(args,assets,observers,(args.boundary[0],args.boundary[-1]),mode,None,
            Path(tmp)/"curve.csv",["--ma",ma,"--momentum-filter",str(span),"--protection","1",
            "--floor",str(args.floor),"--floor-multiplier",str(args.multiplier),
            "--drawdown-limit",str(args.drawdown_limit),"--recovery-increment",str(args.recovery_increment),*excluded],
            (*CONTROLLER_STRATEGIES,*OVERLAYS,*CONTROLS))
    times=[int(r["seconds"]) for r in curve]
    lookup={t:i for i,t in enumerate(times)}
    if any(t not in lookup for t in bounds):
        raise ValueError("Every boundary must be an exact common close")
    indices=[lookup[t] for t in bounds]
    cash=[float(r["cash_nav"]) for r in curve]
    risky=[float(r["risky_asset_nav"]) for r in curve]
    controls=[passive_metrics(times,cash,risky,i/200) for i in range(201)]
    result,segments=[],[]
    for strategy in NAMES:
        nav=[float(r[strategy+"_nav"]) for r in curve]
        weights=[float(r[strategy+"_risky_pct"]) for r in curve]
        fees=[float(r[strategy+"_fees"]) for r in curve]
        trades=[int(r[strategy+"_trades"]) for r in curve]
        full=segment_metrics(times,nav,weights,fees,trades,0,len(times)-1)
        for k in ("return_pct","max_drawdown_pct","realized_vol_pct","mean_risky_weight_pct","fees_usd"):
            if not math.isclose(full[k],float(stats[strategy][k]),rel_tol=1e-7,abs_tol=1e-7):
                raise RuntimeError(f"Metric mismatch: {name}/{strategy}/{k}")
        control=calibrated_control(times,cash,risky,controls,"realized_vol_pct",full["realized_vol_pct"])
        result.append(dict(configuration=name,strategy=strategy,**full,
            **protection_metrics(nav,args.floor/100),
            vol_matched_return_pct=control["return_pct"],
            vol_match_gap_pp=full["realized_vol_pct"]-control["realized_vol_pct"],
            excess_vol_matched_pp=full["return_pct"]-control["return_pct"],
            rejected_legs=int(stats[strategy]["rejected_legs"])))
        for j,(a,b) in enumerate(zip(indices,indices[1:]),1):
            segments.append(dict(configuration=name,strategy=strategy,segment=j,
                start=args.boundary[j-1],end=args.boundary[j],**segment_metrics(times,nav,weights,fees,trades,a,b)))
    base=result[0]
    for row in result:
        row.update(delta_return_pp=row["return_pct"]-base["return_pct"],
                   delta_drawdown_pp=row["max_drawdown_pct"]-base["max_drawdown_pct"])
    return result,segments,(times,cash,risky)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asset",action="append",required=True)
    p.add_argument("--observe",action="append",required=True)
    p.add_argument("--boundary",action="append",required=True)
    p.add_argument("--jobs",type=int,default=3)
    p.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    p.add_argument("--output-dir",type=Path,default=Path("reports/capital-protection"))
    p.add_argument("--floor",type=float,default=90.)
    p.add_argument("--multiplier",type=float,default=3.)
    p.add_argument("--drawdown-limit",type=float,default=15.)
    p.add_argument("--recovery-increment",type=float,default=5.)
    args=p.parse_args(argv)
    args.capital=1000
    args.cash_apy=0
    args.fee_bps=10
    args.fixed_fee=.10
    args.entry_breadth=75
    args.exit_breadth=50
    args.entry_confirm=5
    args.exit_confirm=1
    try:
        combined=validate_assets(args.asset+args.observe)
        names=[s.partition("=")[0] for s in args.asset]
        assets={name:combined[name] for name in names}
        observers={name:path for name,path in combined.items() if name not in assets}
        if len(assets)!=2 or not 2<=len(observers)<=10:
            raise ValueError("Two held assets and 2–10 observers required")
        bounds=[utc_seconds(d) for d in args.boundary]
        if len(bounds)<2 or any(a>=b for a,b in zip(bounds,bounds[1:])) or not 1<=args.jobs<=64:
            raise ValueError("Invalid boundaries or jobs")
        args.binary=args.binary.resolve(strict=True)
        detail,segments=[],[]
        reference=None
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for rows,part,series in executor.map(lambda c:evaluate(args,assets,observers,bounds,c),CASES):
                if reference is not None and reference!=series:
                    raise RuntimeError("Reference series or calendar changed")
                reference=series
                detail.extend(rows)
                segments.extend(part)
                print("Completed "+rows[0]["configuration"],file=sys.stderr)
        write_reports(args.output_dir,{"continuous.csv":detail,"segments.csv":segments},
                      [args.binary,*combined.values()])
        print(f"Wrote {len(detail)} continuous paths to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
