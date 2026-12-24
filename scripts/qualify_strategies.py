#!/usr/bin/env python3
"""Frozen research profiles, common stress scenarios and offline paper replay."""
import argparse
from bisect import bisect_left
import concurrent.futures
import csv
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import statistics
import sys
import tempfile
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

# Fixed before qualification; selected retrospectively from 0.16.0.
PROFILES=(
    dict(profile="conservative",strategy="trailing_floor",floor=95,multiplier=3,drawdown_limit=15,risk_budget=5),
    dict(profile="defensive",strategy="trailing_floor",floor=90,multiplier=3,drawdown_limit=15,risk_budget=10),
    dict(profile="balanced",strategy="drawdown_control",floor=90,multiplier=3,drawdown_limit=15,risk_budget=15),
    dict(profile="growth",strategy="trailing_floor",floor=80,multiplier=5,drawdown_limit=15,risk_budget=20),
)
BASE=dict(capital=1000.,fee_bps=10.,fixed_fee=.1,delay=0,shock_at="",shock_pct=0.,
          evaluation_start="",evaluation_end="")


def calendar(paths):
    common=None
    for path in paths:
        with path.open(encoding="utf-8") as f:
            dates={utc_seconds(line.split(",",1)[0]) for line in f
                   if line.strip() and not line.startswith(("#","timestamp,"))}
        common=dates if common is None else common & dates
    return sorted(common)


def stamp(seconds):
    return datetime.fromtimestamp(seconds,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plan(times,start,end,shock_days=90):
    """Schedule shocks by elapsed time, not by inspecting prices or exposure."""
    cases=[]
    def add(name,family,**updates):
        cases.append(dict(scenario=name,family=family,**{**BASE,**updates}))
    add("baseline","reference")
    add("cost_delay","stress",fee_bps=50.,delay=24)
    seen=set()
    for scheduled in range(start+shock_days*86400,end,shock_days*86400):
        i=bisect_left(times,scheduled)
        if i==len(times) or times[i]>=end or times[i] in seen:
            continue
        shock=stamp(times[i])
        seen.add(times[i])
        for magnitude,combined in ((20,False),(40,False),(40,True)):
            add(f"shock_{shock}_{magnitude}"+("_combined" if combined else ""),"stress",
                shock_at=shock,shock_pct=magnitude,
                fee_bps=50. if combined else 10.,delay=24 if combined else 0)
    # Fresh cash-start cohorts, approximately one year long, six months apart.
    # Overlapping observations are descriptive, not independent samples.
    cohort_starts=set()
    for scheduled in range(start,end-365*86400+1,180*86400):
        a=bisect_left(times,scheduled)
        if a==len(times) or times[a] in cohort_starts:
            continue
        b=bisect_left(times,times[a]+365*86400)
        if b==len(times) or times[b]>end:
            continue
        cohort_starts.add(times[a])
        add("cohort_"+stamp(times[a]),"cohort",
            evaluation_start=stamp(times[a]),evaluation_end=stamp(times[b]))
    for fee in (.001,.01,.1):
        for capital in (10,50,100,250,500,1000):
            add(f"micro_{capital}_fixed_{fee:g}","micro",capital=capital,fixed_fee=fee)
    return cases


def milestones(times,nav):
    """First observed crossing, not a promise of retained profits."""
    t0=times[0]
    result={}
    for days in (30,90,180,365,730):
        i=bisect_left(times,t0+days*86400)
        result[f"return_at_{days}d_pct"]=100*(nav[i]/nav[0]-1) if i<len(times) else ""
    for pct in (5,10,20):
        target=nav[0]*(1+pct/100)
        first=next((t for t,v in zip(times,nav) if v>=target),None)
        result[f"first_gain_{pct}pct_days"]=(first-t0)/86400 if first is not None else ""
        result[f"terminal_gain_{pct}pct_met"]=nav[-1]>=target
    return result


def evaluate(profile,case,args,assets,observers):
    parameters=SimpleNamespace(binary=args.binary,capital=case["capital"],cash_apy=0,
        fee_bps=case["fee_bps"],fixed_fee=case["fixed_fee"],entry_breadth=75,
        exit_breadth=50,entry_confirm=5,exit_confirm=1)
    opts=["--protection","1","--ma","sma","--momentum-filter","1",
          "--floor",str(profile["floor"]),"--floor-multiplier",str(profile["multiplier"]),
          "--drawdown-limit",str(profile["drawdown_limit"]),"--execution-delay",str(case["delay"])]
    for sensor in list(observers)[2:]:
        opts+=["--exclude-signal",sensor]
    if case["shock_at"]:
        opts+=["--shock-at",case["shock_at"],"--shock-pct",str(case["shock_pct"])]
    dates=(case["evaluation_start"] or args.start,case["evaluation_end"] or args.end)
    with tempfile.TemporaryDirectory() as tmp:
        diag=Path(tmp)/"curve.csv" if case["family"] in ("reference","cohort","paper") else None
        journal=Path(tmp)/"trades.csv" if case["family"]=="paper" else None
        if journal is not None:
            opts+=["--trades",str(journal)]
        stats,curve=run_case(parameters,assets,observers,dates,"all",None,diag,opts,
                             (*CONTROLLER_STRATEGIES,*OVERLAYS,*CONTROLS))
        events=[]
        if journal is not None:
            with journal.open() as f:
                events=[dict(profile=profile["profile"],**r) for r in csv.DictReader(f)
                        if r["strategy"]==profile["strategy"]]
    name=profile["strategy"]
    r=stats[name]
    row=dict(**profile,**case)
    row.update(evaluation_start=dates[0],evaluation_end=dates[1])
    for k in ("final_usd","return_pct","cagr_pct","max_drawdown_pct","realized_vol_pct",
              "fees_usd","turnover_usd","mean_risky_weight_pct","full_cash_time_pct","max_underwater_days"):
        row[k]=float(r[k])
    row.update(trades=int(r["trades"]),rejected_legs=int(r["rejected_legs"]),
               recovery_days=float(r["max_drawdown_recovery_days"]) if r["max_drawdown_recovery_days"] else "",
               recovery_status=("no_drawdown" if row["max_drawdown_pct"]==0 else
                                "recovered" if r["max_drawdown_recovery_days"] else "not_recovered"),
               net_gain_usd=row["final_usd"]-case["capital"],
               fees_pct_initial=100*row["fees_usd"]/case["capital"],
               periodic20_return_pct=float(stats["periodic_20"]["return_pct"]),
               periodic40_return_pct=float(stats["periodic_40"]["return_pct"]),
               budget_breached=row["max_drawdown_pct"]>profile["risk_budget"]+1e-8)
    row["excess_periodic20_pp"]=row["return_pct"]-row["periodic20_return_pct"]
    milestone=None
    equity=[]
    if curve is not None:
        times=[int(v["seconds"]) for v in curve]
        nav=[float(v[name+"_nav"]) for v in curve]
        if abs(nav[-1]-row["final_usd"])>1e-7*max(1,nav[-1]):
            raise RuntimeError("NAV reconciliation failed")
        milestone=dict(profile=profile["profile"],scenario=case["scenario"],family=case["family"],
                       start=dates[0],end=dates[1],**milestones(times,nav))
        if case["family"]=="paper":
            equity=[dict(profile=profile["profile"],timestamp=v["timestamp"],nav_usd=v[name+"_nav"],
                         risky_pct=v[name+"_risky_pct"],trades=v[name+"_trades"],fees_usd=v[name+"_fees"])
                    for v in curve]
    return row,milestone,equity,events


def summarize(rows):
    summaries=[]
    for p in PROFILES:
        group=[r for r in rows if r["profile"]==p["profile"]]
        base=next(r for r in group if r["family"]=="reference")
        stress=[r for r in group if r["family"]=="stress"]
        if not stress:
            continue
        worst=min(stress,key=lambda r:r["return_pct"])
        risk=max(stress,key=lambda r:r["max_drawdown_pct"])
        summaries.append(dict(profile=p["profile"],baseline_return_pct=base["return_pct"],
            baseline_cagr_pct=base["cagr_pct"],baseline_drawdown_pct=base["max_drawdown_pct"],
            stress_cases=len(stress),profitable_cases=sum(r["return_pct"]>0 for r in stress),
            budget_breaches=sum(r["budget_breached"] for r in stress),
            beat_periodic20_cases=sum(r["excess_periodic20_pp"]>0 for r in stress),
            median_stress_return_pct=statistics.median(r["return_pct"] for r in stress),
            worst_stress_return_pct=worst["return_pct"],worst_return_scenario=worst["scenario"],
            worst_stress_drawdown_pct=risk["max_drawdown_pct"],worst_drawdown_scenario=risk["scenario"],
            longest_underwater_days=max(r["max_underwater_days"] for r in stress),
            unrecovered_cases=sum(r["recovery_status"]=="not_recovered" for r in stress)))
    return summaries


def minimums(rows):
    result=[]
    for p in PROFILES:
        for fee in (.001,.01,.1):
            group=sorted((r for r in rows if r["family"]=="micro" and
                          r["profile"]==p["profile"] and r["fixed_fee"]==fee),key=lambda r:r["capital"])
            eligible=lambda r:r["return_pct"]>1e-8 and r["trades"]>0 and not r["budget_breached"]
            viable=[r["capital"] for r in group if eligible(r)]
            suffix=[r["capital"] for i,r in enumerate(group) if all(eligible(x) for x in group[i:])]
            result.append(dict(profile=p["profile"],fixed_fee=fee,capital_points=len(group),
                min_tested_profitable_within_budget_usd=min(viable) if viable else "",
                min_tested_consistent_suffix_usd=min(suffix) if suffix else "",
                eligible_points=len(viable)))
    return result


def sha(path):
    digest=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asset",action="append",required=True)
    p.add_argument("--observe",action="append",required=True)
    p.add_argument("--start",required=True)
    p.add_argument("--end",required=True)
    p.add_argument("--mode",choices=("qualify","paper"),default="qualify")
    p.add_argument("--shock-days",type=int,default=90)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--capital",type=float,default=1000.)
    p.add_argument("--fee-bps",type=float,default=10.)
    p.add_argument("--fixed-fee",type=float,default=.1)
    p.add_argument("--binary",type=Path,default=Path("./rebalancium"))
    p.add_argument("--output-dir",type=Path,default=None)
    args=p.parse_args(argv)
    if args.output_dir is None:
        args.output_dir=Path("reports/qualification" if args.mode=="qualify" else "reports/paper")
    try:
        combined=validate_assets(args.asset+args.observe)
        names=[s.partition("=")[0] for s in args.asset]
        assets={name:combined[name] for name in names}
        observers={name:path for name,path in combined.items() if name not in assets}
        if len(assets)!=2 or not 2<=len(observers)<=10 or not 1<=args.jobs<=64 or args.shock_days<1:
            raise ValueError("Invalid assets, workers or shock interval")
        start,end=utc_seconds(args.start),utc_seconds(args.end)
        times=calendar(combined.values())
        if start>=end or start not in times or end not in times:
            raise ValueError("Evaluation requires exact common start/end closes")
        args.binary=args.binary.resolve(strict=True)
        if args.mode=="qualify":
            if (args.capital,args.fee_bps,args.fixed_fee)!=(1000.,10.,.1):
                raise ValueError("Capital and fee overrides are for paper replay only")
            cases=plan(times,start,end,args.shock_days)
        else:
            cases=[dict(scenario="paper",family="paper",**{**BASE,"capital":args.capital,
                         "fee_bps":args.fee_bps,"fixed_fee":args.fixed_fee})]
        manifest=[dict(kind="engine",name="rebalancium",sha256=sha(args.binary)),
                  *[dict(kind="price",name=name,sha256=sha(path)) for name,path in combined.items()]]
        work=[(profile,case) for profile in PROFILES for case in cases]
        rows,marks,equity,events=[],[],[],[]
        print(f"{len(work)} frozen-profile simulations | {args.jobs} workers",file=sys.stderr)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as executor:
            for i,(r,m,eq,ev) in enumerate(executor.map(lambda pair:evaluate(*pair,args,assets,observers),work),1):
                rows.append(r)
                equity.extend(eq)
                events.extend(ev)
                if m is not None:
                    marks.append(m)
                if i%10==0 or i==len(work):
                    print(f"Completed {i}/{len(work)}",file=sys.stderr)
        sensor_names=";".join([*assets,*list(observers)[:2]])
        after=[sha(args.binary),*[sha(path) for path in combined.values()]]
        if after!=[r["sha256"] for r in manifest]:
            raise RuntimeError("Inputs changed during study; no reports published")
        definitions=[dict(**profile,market="sma_raw",sensors=sensor_names,step=24,
                          entry_confirm=5,exit_confirm=1,entry_breadth=75,exit_breadth=50,
                          lookback=4800,momentum=2160,vol_window=720,target_vol=30,
                          risk_on=80,band=5,cash_apy=0,start=args.start,end=args.end,mode=args.mode) for profile in PROFILES]
        reports={"results.csv":rows,"milestones.csv":marks,"profiles.csv":definitions,"manifest.csv":manifest}
        if args.mode=="qualify":
            reports["summary.csv"]=summarize(rows)
            reports["minimums.csv"]=minimums(rows)
            cohorts=[r for r in rows if r["family"]=="cohort"]
            if cohorts:
                reports["cohorts.csv"]=cohorts
                summaries=[]
                for profile in PROFILES:
                    name=profile["profile"]
                    group=[r for r in cohorts if r["profile"]==name]
                    ms=[r for r in marks if r["profile"]==name and r["family"]=="cohort"]
                    summaries.append(dict(profile=name,cohorts=len(group),
                        profitable=sum(r["return_pct"]>0 for r in group),
                        beat_periodic20=sum(r["excess_periodic20_pp"]>0 for r in group),
                        budget_breaches=sum(r["budget_breached"] for r in group),
                        median_return_pct=statistics.median(r["return_pct"] for r in group),
                        worst_return_pct=min(r["return_pct"] for r in group),
                        worst_drawdown_pct=max(r["max_drawdown_pct"] for r in group),
                        reached_5pct=sum(r["first_gain_5pct_days"]!="" for r in ms),
                        retained_5pct=sum(r["terminal_gain_5pct_met"] for r in ms),
                        retained_10pct=sum(r["terminal_gain_10pct_met"] for r in ms)))
                reports["cohort_summary.csv"]=summaries
        else:
            reports["paper_equity.csv"]=equity
            reports["paper_trades.csv"]=events
        trade_headers="profile,timestamp,signal_timestamp,strategy,asset,side,price,notional,fee,asset_units_after,cash_after,nav_before,nav_after,target_weight_pct".split(",")
        write_reports(args.output_dir,reports,[args.binary,*combined.values()],
                      empty_headers={"paper_trades.csv":trade_headers})
        print(f"Wrote {len(rows)} profile observations to {args.output_dir}",file=sys.stderr)
        return 0
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(f"Error: {e}",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
