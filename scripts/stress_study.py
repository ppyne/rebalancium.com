#!/usr/bin/env python3
"""Predeclared small-account and protection sensitivity scenarios."""
import argparse
import concurrent.futures
from pathlib import Path
import sys
from types import SimpleNamespace

if __package__:
    from .capital_protection import OVERLAYS, CONTROLS
    from .signal_quality import run_case, CONTROLLER_STRATEGIES
    from .signal_processing import utc_seconds
    from .robustness import validate_assets, write_reports
else:
    from capital_protection import OVERLAYS, CONTROLS
    from signal_quality import run_case, CONTROLLER_STRATEGIES
    from signal_processing import utc_seconds
    from robustness import validate_assets, write_reports

STRATEGIES=("hysteresis_vol","trailing_floor","drawdown_control",*CONTROLS,"cash")
BASE=dict(capital=1000.,fixed_fee=.1,fee_bps=10.,floor=90.,multiplier=3.,
          drawdown_limit=15.,step=24,delay=0,buy_cap_bps=None,shock_at="",shock_pct=0.)


def plan(profile,shocks):
    cases=[]
    def add(name,family,**updates):
        cases.append(dict(scenario=name,family=family,**{**BASE,**updates}))
    add("baseline","reference")
    if profile in ("micro","all"):
        for capital in (10,50,100,1000,10000,100000):
            for fee in (0,.001,.01,.1):
                add(f"micro_{capital}_fixed_{fee:g}","micro",capital=capital,fixed_fee=fee)
        for capital in (10,50,100):
            for fee in (.01,.1):
                add(f"guard_{capital}_fixed_{fee:g}","micro",capital=capital,fixed_fee=fee,buy_cap_bps=100.)
    if profile in ("stress","all"):
        for floor in (80,85,90,95):
            for multiplier in (1,2,3,5):
                add(f"floor_{floor}_m{multiplier}","floor",floor=floor,multiplier=multiplier)
        for d in (5,10,15,20):
            add(f"drawdown_{d}","drawdown",drawdown_limit=d)
        for fee in (1,25,50):
            add(f"fee_{fee}bps","fees",fee_bps=fee)
        for step in (1,4,12):
            add(f"step_{step}","frequency",step=step)
        for delay in (1,4,24):
            add(f"delay_{delay}","delay",delay=delay)
        for i,date in enumerate(shocks,1):
            for magnitude in (20,40):
                add(f"shock_{i}_{magnitude}","shock",shock_at=date,shock_pct=magnitude)
    return cases


def evaluate(case,args,assets,observers):
    parameters=SimpleNamespace(binary=args.binary,capital=case["capital"],
        cash_apy=0,fee_bps=case["fee_bps"],fixed_fee=case["fixed_fee"],
        entry_breadth=75,exit_breadth=50,entry_confirm=5,exit_confirm=1)
    opts=["--protection","1","--floor",str(case["floor"]),
          "--floor-multiplier",str(case["multiplier"]),"--drawdown-limit",str(case["drawdown_limit"]),
          "--step",str(case["step"]),"--periodic-checks",str(720//case["step"]),
          "--execution-delay",str(case["delay"])]
    # Keep entry confirmation duration approximately equal across frequencies.
    opts+=["--entry-confirm",str(120//case["step"]),"--confirm",str(120//case["step"])]
    for sensor in list(observers)[2:]:
        opts+=["--exclude-signal",sensor]
    if case["buy_cap_bps"] is not None:
        opts+=["--buy-max-cost-bps",str(case["buy_cap_bps"])]
    if case["shock_at"]:
        opts+=["--shock-at",case["shock_at"],"--shock-pct",str(case["shock_pct"])]
    stats,_=run_case(parameters,assets,observers,(args.start,args.end),"all",None,None,opts,
                     (*CONTROLLER_STRATEGIES,*OVERLAYS,*CONTROLS))
    rows=[]
    for name in STRATEGIES:
        r=stats[name]
        result={k:float(r[k]) for k in ("final_usd","return_pct","max_drawdown_pct",
                "realized_vol_pct","fees_usd","turnover_usd","mean_risky_weight_pct","full_cash_time_pct")}
        result.update(trades=int(r["trades"]),rejected_legs=int(r["rejected_legs"]))
        capital=case["capital"]
        result.update(net_gain_usd=result["final_usd"]-capital,
                      fees_pct_initial=100*result["fees_usd"]/capital,
                      excess_periodic20_pp=result["return_pct"]-float(stats["periodic_20"]["return_pct"]),
                      excess_periodic40_pp=result["return_pct"]-float(stats["periodic_40"]["return_pct"]),
                      trailing_floor_breached=result["max_drawdown_pct"]>100-case["floor"]+1e-8)
        rows.append(dict(**case,strategy=name,**result))
    return rows


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asset",action="append",required=True)
    p.add_argument("--observe",action="append",required=True)
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--shock-at",action="append",default=[])
    p.add_argument("--profile",choices=("micro","stress","all"),default="all")
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    p.add_argument("--output-dir",type=Path,default=Path("reports/stress"))
    args=p.parse_args(argv)
    try:
        combined=validate_assets(args.asset+args.observe)
        names=[s.partition("=")[0] for s in args.asset]
        assets={name:combined[name] for name in names}
        observers={name:path for name,path in combined.items() if name not in assets}
        if len(assets)!=2 or not 2<=len(observers)<=10 or not 1<=args.jobs<=64:
            raise ValueError("Two held assets, 2–10 observers and 1–64 jobs required")
        start,end=utc_seconds(args.start),utc_seconds(args.end)
        if start>=end or any(not start<utc_seconds(d)<=end for d in args.shock_at):
            raise ValueError("Invalid dates")
        args.binary=args.binary.resolve(strict=True)
        cases=plan(args.profile,args.shock_at)
        detail=[]
        print(f"{len(cases)} scenarios | {args.jobs} workers",file=sys.stderr)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for i,rows in enumerate(executor.map(lambda c:evaluate(c,args,assets,observers),cases),1):
                detail.extend(rows)
                if i%5==0 or i==len(cases):
                    print(f"Completed {i}/{len(cases)}",file=sys.stderr)
        reports={"results.csv":detail}
        if args.profile in ("micro","all"):
            reports["micro.csv"]=[r for r in detail if r["family"]=="micro"]
        write_reports(args.output_dir,reports,[args.binary,*combined.values()])
        print(f"Wrote {len(detail)} strategy observations to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
