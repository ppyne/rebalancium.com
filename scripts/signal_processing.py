#!/usr/bin/env python3
"""Continuous filter comparisons and chronological selection diagnostics."""

import argparse
import concurrent.futures
import csv
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
import subprocess
import sys
import tempfile

if __package__:
    from .signal_quality import run_case, passive_metrics, calibrated_control, YEAR
    from .robustness import validate_assets, write_reports
else:
    from signal_quality import run_case, passive_metrics, calibrated_control, YEAR
    from robustness import validate_assets, write_reports

STRATEGY = "hysteresis_vol"


def utc_seconds(text):
    t=datetime.fromisoformat(text.replace("Z","+00:00"))
    if t.tzinfo is None:
        t=t.replace(tzinfo=timezone.utc)
    return int(t.timestamp())


def plan(held, observers):
    """Fixed nested universes; ablations keep all prices aligned."""
    names=tuple(held)+tuple(observers)
    sizes=sorted({len(held),min(len(names),len(held)+1),
                  min(len(names),len(held)+2),len(names)})
    cases=[]
    for size in sizes:
        omitted=names[size:]
        for ma in ("sma","ema"):
            for span in (1,168):
                opts=["--ma",ma,"--momentum-filter",str(span)]
                for name in omitted:
                    opts.extend(["--exclude-signal",name])
                cases.append(dict(name=f"n{size}_{ma}_{'raw' if span==1 else 'smooth'}",
                                  family="filter",sensors=size,omitted=";".join(omitted),
                                  ma=ma,span=span,quorum="proportional",args=opts))
    n=len(names)
    entry,exit=math.ceil(.75*n),math.floor(.5*n)
    for name in names:
        for fixed in (False,True):
            opts=["--exclude-signal",name]
            if fixed:
                opts+=["--entry-quorum",str(entry),"--exit-quorum",str(exit)]
            cases.append(dict(name=f"without_{name}_{'fixed' if fixed else 'proportional'}",
                              family="ablation",sensors=n-1,omitted=name,ma="sma",span=1,
                              quorum="fixed" if fixed else "proportional",args=opts))
    return cases


def segment_metrics(times,nav,weights,fees,trades,begin,end):
    previous=peak=nav[begin]
    worst=logs=squares=log_time=time_square=exposure=0.
    elapsed=times[end]-times[begin]
    for i in range(begin+1,end+1):
        dt=times[i]-times[i-1]
        value=nav[i]
        r=math.log(value/previous)
        logs+=r
        squares+=r*r
        log_time+=r*dt
        time_square+=dt*dt
        exposure+=weights[i-1]*dt
        peak=max(peak,value)
        worst=max(worst,1-value/peak)
        previous=value
    drift=logs/elapsed
    variance=max(0.,squares-2*drift*log_time+drift*drift*time_square)
    return dict(initial_usd=nav[begin],final_usd=nav[end],
                return_pct=100*(nav[end]/nav[begin]-1),
                max_drawdown_pct=100*worst,realized_vol_pct=100*math.sqrt(variance*YEAR/elapsed),
                mean_risky_weight_pct=exposure/elapsed,fees_usd=fees[end]-fees[begin],
                trades=trades[end]-trades[begin])


def evaluate(args,assets,observers,bounds,case):
    with tempfile.TemporaryDirectory() as tmp:
        stats,rows=run_case(args,assets,observers,(args.boundary[0],args.boundary[-1]),"all",
                            None,Path(tmp)/"curve.csv",case["args"])
    times=[int(r["seconds"]) for r in rows]
    lookup={t:i for i,t in enumerate(times)}
    if any(t not in lookup for t in bounds):
        raise ValueError("Every boundary must be an exact common close")
    indices=[lookup[t] for t in bounds]
    nav=[float(r[STRATEGY+"_nav"]) for r in rows]
    weights=[float(r[STRATEGY+"_risky_pct"]) for r in rows]
    fees=[float(r[STRATEGY+"_fees"]) for r in rows]
    trades=[int(r[STRATEGY+"_trades"]) for r in rows]
    cash=[float(r["cash_nav"]) for r in rows]
    risky=[float(r["risky_asset_nav"]) for r in rows]
    checksum=hashlib.sha256()
    for r in rows:
        checksum.update(("\t".join(r[k] for k in ("seconds","cash_nav","risky_asset_nav"))+"\n").encode())
    metadata={k:v for k,v in case.items() if k!="args"}
    full=segment_metrics(times,nav,weights,fees,trades,0,len(times)-1)
    for k in ("return_pct","max_drawdown_pct","realized_vol_pct","mean_risky_weight_pct","fees_usd"):
        if abs(full[k]-float(stats[STRATEGY][k]))>1e-7*max(1,abs(full[k])):
            raise RuntimeError(f"Continuous metric does not reconcile: {case['name']}/{k}")
    segments=[dict(segment=i+1,start=args.boundary[i],end=args.boundary[i+1],
                   **metadata,**segment_metrics(times,nav,weights,fees,trades,a,b))
              for i,(a,b) in enumerate(zip(indices,indices[1:]))]
    ref=(times,cash,risky,indices) if case["name"]==args.reference_case else None
    return dict(**metadata,**full),segments,checksum.hexdigest(),ref


def walkforward(segments,passive):
    """Select by prior segment only; do not pretend independently held paths can be switched."""
    groups={}
    for r in segments:
        if r["family"]=="filter":
            groups.setdefault(r["segment"],[]).append(r)
    result=[]
    for i in range(1,len(groups)):
        training=groups[i]
        winner=max(training,key=lambda r:r["return_pct"]-r["max_drawdown_pct"])
        test=next(r for r in groups[i+1] if r["name"]==winner["name"])
        benchmark=passive[i+1]
        result.append(dict(train_start=winner["start"],train_end=winner["end"],
                           validation_start=test["start"],validation_end=test["end"],
                           selected=winner["name"],train_score=winner["return_pct"]-winner["max_drawdown_pct"],
                           train_return_pct=winner["return_pct"],train_drawdown_pct=winner["max_drawdown_pct"],
                           validation_return_pct=test["return_pct"],validation_drawdown_pct=test["max_drawdown_pct"],
                           hold20_return_pct=benchmark["return_pct"],
                           excess_hold20_pp=test["return_pct"]-benchmark["return_pct"]))
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asset",action="append",required=True)
    p.add_argument("--observe",action="append",required=True)
    p.add_argument("--boundary",action="append",required=True,help="Exact UTC common close; repeat in chronological order")
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    p.add_argument("--output-dir",type=Path,default=Path("reports/signal-processing"))
    args=p.parse_args(argv)
    # Frozen reference settings. No ranking or tuning on the validation segment.
    args.capital=1000
    args.cash_apy=0
    args.fee_bps=10
    args.fixed_fee=.10
    args.entry_breadth=75
    args.exit_breadth=50
    args.entry_confirm=5
    args.exit_confirm=1
    try:
        if not 1<=args.jobs<=64:
            raise ValueError("Invalid worker count")
        bounds=[utc_seconds(d) for d in args.boundary]
        if len(bounds)<3 or any(a>=b for a,b in zip(bounds,bounds[1:])):
            raise ValueError("Need at least three increasing boundaries")
        combined=validate_assets(args.asset+args.observe)
        names=[s.partition("=")[0] for s in args.asset]
        assets={name:combined[name] for name in names}
        observers={name:path for name,path in combined.items() if name not in assets}
        if len(assets)!=2 or not 4<=len(combined)<=12:
            raise ValueError("This study requires two tradable assets and 2–10 extra observers")
        args.binary=args.binary.resolve(strict=True)
        cases=plan(assets,observers)
        args.reference_case=f"n{len(combined)}_sma_raw"
        print(f"{len(cases)} continuous runs | {len(bounds)-1} segments | {args.jobs} workers",file=sys.stderr)
        full,segments=[],[]
        reference=None
        digest=None
        def work(case):
            return evaluate(args,assets,observers,bounds,case)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for i,(row,part,d,ref) in enumerate(executor.map(work,cases),1):
                if digest is not None and d!=digest:
                    raise RuntimeError("Reference series or common calendar changed")
                digest=d
                full.append(row)
                segments.extend(part)
                if ref is not None:
                    reference=ref
                if i%5==0 or i==len(cases):
                    print(f"Completed {i}/{len(cases)}",file=sys.stderr)
        times,cash,risky,indices=reference
        hold=[.8*c+.2*r for c,r in zip(cash,risky)]
        weight=[100*.2*r/v for r,v in zip(risky,hold)]
        zero=[0]*len(times)
        passive={i+1:segment_metrics(times,hold,weight,zero,zero,a,b)
                 for i,(a,b) in enumerate(zip(indices,indices[1:]))}
        passive_rows=[dict(segment=i,start=args.boundary[i-1],end=args.boundary[i],**m)
                      for i,m in passive.items()]
        full_control=segment_metrics(times,hold,weight,zero,zero,0,len(times)-1)
        grid=[passive_metrics(times,cash,risky,i/200) for i in range(201)]
        for row in full:
            match=calibrated_control(times,cash,risky,grid,"realized_vol_pct",row["realized_vol_pct"])
            row.update(hold20_return_pct=full_control["return_pct"],
                       vol_matched_initial_weight_pct=match["initial_weight_pct"],
                       vol_matched_vol_pct=match["realized_vol_pct"],
                       vol_match_gap_pp=row["realized_vol_pct"]-match["realized_vol_pct"],
                       vol_matched_return_pct=match["return_pct"],
                       excess_vol_matched_pp=row["return_pct"]-match["return_pct"])
        by_name={r["name"]:r for r in full}
        baseline=by_name[args.reference_case]
        ablations=[]
        for name in combined:
            a=by_name[f"without_{name}_proportional"]
            b=by_name[f"without_{name}_fixed"]
            ablations.append(dict(sensor=name,full_return_pct=baseline["return_pct"],
                                  proportional_return_pct=a["return_pct"],fixed_return_pct=b["return_pct"],
                                  proportional_contribution_pp=baseline["return_pct"]-a["return_pct"],
                                  fixed_contribution_pp=baseline["return_pct"]-b["return_pct"],
                                  quorum_effect_pp=b["return_pct"]-a["return_pct"],
                                  full_drawdown_pct=baseline["max_drawdown_pct"],
                                  proportional_drawdown_pct=a["max_drawdown_pct"],
                                  fixed_drawdown_pct=b["max_drawdown_pct"]))
        reports={"continuous.csv":full,"segments.csv":segments,"passive_segments.csv":passive_rows,
                 "walkforward.csv":walkforward(segments,passive),"quorum.csv":ablations}
        write_reports(args.output_dir,reports,[args.binary,*combined.values()])
        print(f"Wrote {len(full)} continuous paths to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
