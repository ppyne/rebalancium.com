#!/usr/bin/env python3
"""Read-only shadow allocation proposals using verified paper signals and wallet marks."""
import argparse
from contextlib import closing
from decimal import Decimal, ROUND_DOWN, ROUND_UP
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import formatdate
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

if __package__:
    from . import selfcustody as sc, wallet_valuation as val, gas_reserve as gas
    from . import paper_session as paper, data_audit as audit
    from . import proposal_alerts as alerts
else:
    import selfcustody as sc
    import wallet_valuation as val
    import gas_reserve as gas
    import paper_session as paper
    import data_audit as audit
    import proposal_alerts as alerts

FILE = "advisor.json"
POLICY = "shadow-profile-unitized-v3"
DEFAULTS = dict(min_leg_cents=500, band_bps=500, swap_cost_bps=30, max_cost_bps=100)
PROFILES = dict(conservative=(.95,3),defensive=(.90,3),growth=(.80,5))
MAX_AGE = 900


class Halt(ValueError):
    pass


def check(condition, reason):
    if not condition:
        raise Halt(reason)


def validate_config(config):
    for k in DEFAULTS:
        v=config[k]
        if type(v) is not int or v<1 or (k!="min_leg_cents" and v>10000):
            raise ValueError("Invalid advisor setting")
    if config["swap_cost_bps"]>=config["max_cost_bps"]:
        raise ValueError("Assumed swap cost must be below total cost cap")
    return config


def base_budget(candles, signal, gate):
    """30-day population covariance, annualized on exact hourly returns.

    For equal BTC/ETH weights, variance is that of their mean log return.
    Same mathematical rule as the frozen C++ policy; no simulated NAV.
    """
    if not gate:
        return 0.,0.
    k=(signal-candles[0][0])//paper.HOUR
    check(k>=720 and k<len(candles) and candles[k][0]==signal,"Missing volatility history")
    returns=[]
    for i in range(k-719,k+1):
        a,b=candles[i-1],candles[i]
        check(b[0]-a[0]==paper.HOUR,"Non-contiguous volatility history")
        x=[float(val.decimal(r[j])) for r in (a,b) for j in (1,2)]
        check(all(p>0 and math.isfinite(p) for p in x),"Invalid price history")
        returns.append((math.log(x[2]/x[0])+math.log(x[3]/x[1]))/2)
    mean=math.fsum(returns)/len(returns)
    vol=math.sqrt(math.fsum((r-mean)**2 for r in returns)/len(returns)*365.25*24)
    return min(.8,.30/vol if vol>0 else .8),vol


def protected_budget(profile, budget, nav, peak):
    nav,peak=float(nav),float(peak)
    check(0<nav<=peak and math.isfinite(peak),"Invalid protection reference")
    if profile=="balanced":
        cap=budget*max(0.,min(1.,1-(1-nav/peak)/.15))
    else:
        floor,multiplier=PROFILES[profile]
        cap=multiplier*max(0.,1-floor*peak/nav)
    return min(budget,cap)


def market_signal(folder, market, now):
    # Read a checksummed paper report and require its signal reconstruction.
    # Do not copy simulated account target, holdings, profile or returns.
    if __package__:
        from . import dashboard
    else:
        import dashboard
    state=paper.read_state(folder)
    report=dashboard.read_session(folder,now)
    latest=report.get("decision_watch",{})
    check(report.get("available") and report.get("snapshot_ready") and not report["stale"]
          and not report["worker_stale"] and report["last_epoch"]==state["candles"][-1][0]
          and latest.get("available") and latest.get("trend_consistent") is True
          and latest.get("status") in ("paper_trade","cash_wait","no_trade"),"Verified paper signal unavailable")
    decision=latest["latest"]
    check(decision is not None and not decision["skipped"],"No timely completed signal")
    signal=dashboard.epoch(decision["signal_timestamp"])
    due=dashboard.epoch(decision["timestamp"])
    last=state["candles"][-1][0]
    check(due==signal+paper.HOUR and due<=last<due+24*paper.HOUR,"Scheduled signal expired")
    monitor=dashboard.read_market(market,now)
    check(monitor.get("available") and monitor["latest"].get("reference_usable_now")
          and monitor["latest"]["target"]==last,"Market reference unavailable")
    # Require exact source candle corroboration at latest close and the
    # actual signal close, not only agreement at an unrelated later time.
    index=audit.market_index(market,signal,last,now)
    for t in {signal,last}:
        i=(t-state["candles"][0][0])//paper.HOUR
        check(0<=i<len(state["candles"]) and state["candles"][i][0]==t,"Missing exact signal candle")
        result=audit.compare([state["candles"][i]],index)
        check(result["agree"]==1 and result["timely_reference_hours"]==1,"Signal/close not independently corroborated in time")
    budget,vol=base_budget(state["candles"],signal,decision["gate_open"])
    return dict(signal=signal,valid_until=due+24*paper.HOUR,gate_open=decision["gate_open"],
                breadth_pct=decision["breadth"],base_budget=budget,unscaled_vol_pct=vol*100,
                market_state=monitor["latest"]["state"],latest_close=last)


def actual_reference(folder,wallet,now):
    with closing(val.connect(folder/val.PATH,True)) as db:
        db.execute("BEGIN")
        view=val.projection(db,wallet,now,folder)
        check(view["state"]=="ready" and not view["stale"],"Wallet valuation unavailable")
        reference=view["capital_reference"]
        check(reference["state"]=="ready",reference.get("reason") or "Capital reference unavailable")
        latest=dict(view["latest"],capital_reference=reference)
        btc,eth=sc.asset_preferences(wallet)
        check(eth!="ETH","Native ETH must be reserved exclusively for gas")
        selected={btc,eth,"USDC"}
        check(set(latest["selected_assets"])==selected,"Selected assets changed; await valuation")
        check(all(val.decimal(amount)==0 for k,amount in latest["balances"].items()
                  if k not in selected|{"ETH"}|({"rUSDC"} if wallet.get("reserve_contract") else set())),"Unselected token holdings require review")
        nav=val.decimal(reference["nav_usd"])
        peak=val.decimal(reference["peak_usd"])
        check(nav>0 and peak>=nav,"Invalid selected capital")
        # Require marks for all candidate assets even if held quantity is zero.
        check(all(k in latest["quotes"] and -120<=now-latest["quotes"][k]["timestamp"]<=val.MAX_PRICE_AGE
                  for k in selected|{"ETH"}),"Missing candidate asset price")
        return latest,nav,peak,btc,eth


def plan(latest,nav,peak,btc,eth,profile,signal,gas_view,config,now):
    validate_config(config)
    check(gas_view["state"]=="sufficient" and not gas_view["stale"],"Gas reserve unavailable or insufficient")
    g=gas_view["snapshot"]
    check(val.decimal(g["balance_eth"])==val.decimal(latest["balances"]["ETH"]),
          "Gas and valuation balances do not reconcile")
    reference=latest.get("capital_reference",{})
    provisional=val.decimal(reference.get("provisional_usd","0"))
    check(provisional<nav,"Provisional credits exceed selected capital")
    budget=protected_budget(profile,signal["base_budget"],nav,peak)
    # Retain provisional credits in cash, including in the cash available
    # to fund proposed purchases. They are not confirmed earnings.
    budget*=float((nav-provisional)/nav)
    # Round risky targets down, assign remainder to USDC.
    weight=math.floor(budget*5000+1e-9)
    targets={btc:weight,eth:weight,"USDC":10000-2*weight}
    current={a:val.decimal(latest["values_usd"][a]) for a in targets}
    spendable = current["USDC"]
    declared = val.decimal(latest["values_usd"].get("rUSDC","0"))
    current["USDC"] += declared
    info=dict(policy=POLICY,profile=profile,signal=signal,nav_usd=str(nav),peak_usd=str(peak),
              drawdown_pct=float((1-nav/peak)*100),targets_bps=targets,
              actual_pct={a:float(current[a]/nav*100) for a in targets},legs_cents={},
              estimated_cost_usd=None,expires_at=min(now+600,signal["valid_until"]),
              reference_revision=reference.get("revision"),provisional_usd=str(provisional),
              wallet_usdc_usd=str(spendable), declared_reserve_usd=str(declared), funding_required_usd="0", funding_required_usdc="0")
    check(info["expires_at"]>now,"Scheduled signal expired")
    legs={}
    # Dollar marks are indicative; min trade and fee cap are extra live guards.
    for a in (btc,eth):
        actual=current[a]/nav
        target=Decimal(targets[a])/10000
        delta=target*nav-current[a]
        force=target==0 and current[a]>0 or target>0 and current[a]==0 or (
            budget<signal["base_budget"] and actual>target)
        if force or abs(actual-target)*10000>=config["band_bps"]:
            cents=int((delta*100).to_integral_value(rounding=ROUND_DOWN))
            if abs(cents)>=config["min_leg_cents"]:
                legs[a]=cents
    if not legs:
        return dict(info,state="waiting",reason="No material allocation change within planning constraints")
    # Reserve two transactions per leg (approval + swap) at the gas worker's
    # safety multiplier. Include a configurable non-gas friction assumption.
    per_leg=val.decimal(g["per_tx_eth"])*gas_view["config"]["safety"]*2
    eth_mark=val.decimal(latest["quotes"]["ETH"]["price_usd"])
    gas_cost=per_leg*eth_mark
    swap_rate=Decimal(config["swap_cost_bps"])/10000
    total_cost=Decimal(0)
    buys=sells=Decimal(0)
    for cents in legs.values():
        amount=Decimal(abs(cents))/100
        cost=gas_cost+amount*swap_rate
        if cost/amount*10000>config["max_cost_bps"]:
            return dict(info,state="blocked",reason="Indicative leg cost exceeds configured cap")
        total_cost+=cost
        if cents>0: buys+=amount
        else: sells+=amount
    check(val.decimal(g["balance_eth"])>=per_leg*len(legs),"Insufficient native gas for planned legs")
    if buys and buys+total_cost>current["USDC"]-provisional+sells:
        return dict(info,state="blocked",reason="Indicative buys exceed real and declared USDC after estimated friction")
    shortfall=max(Decimal(0),buys+total_cost-(spendable-provisional+sells)) if buys else Decimal(0)
    info["funding_required_usd"]=str(shortfall)
    if shortfall:
        mark=val.decimal(latest["quotes"]["USDC"]["price_usd"])
        info["funding_required_usdc"]=str((shortfall/mark).quantize(Decimal("0.000001"),rounding=ROUND_UP))
    return dict(info,state="proposal",reason=("Conditional proposal: repatriate declared reserve and burn corresponding rUSDC before trading" if shortfall else "Indicative allocation change; verify actual executable quotes"),
                legs_cents=legs,estimated_cost_usd=str(total_cost))


def evaluate(folder,wallet,saved,now):
    try:
        # Local reads only; API collectors run separately.
        latest,nav,peak,btc,eth=actual_reference(folder,wallet,now)
        signal=market_signal(Path(saved["paper_session"]),Path(saved["market_db"]),now)
        return plan(latest,nav,peak,btc,eth,wallet["profile"],signal,
                    gas.dashboard_gas(folder,now),saved["config"],now)
    except Halt as exc:
        return dict(state="blocked",reason=str(exc),profile=wallet["profile"],legs_cents={})
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,ArithmeticError,IndexError):
        return dict(state="blocked",reason="Validated inputs unavailable or inconsistent",profile=wallet["profile"],legs_cents={})


def message(journal,event,now):
    proposal=event["proposal"]
    mail=EmailMessage(policy=SMTP)
    mail["From"]=alerts.address(journal["sender"])
    mail["To"]=alerts.address(journal["recipient"])
    mail["Date"]=formatdate(now,usegmt=True)
    mail["Message-ID"]="<"+event["id"]+"@rebalancium.local>"
    mail["Subject"]="[Rebalancium] Shadow allocation "+("changed" if proposal["kind"]=="proposal" else "withdrawn")
    lines=["Experimental shadow calculation, not an executable quote or order.",
           "Review the current local observatory and verify actual prices, gas, slippage and token contracts.",
           "No transaction was constructed, signed or submitted.",
           "Declared rUSDC is not spendable. Review current funding required on the dashboard; repatriate USDC and reconcile before trading.",
           "Expires (UTC): "+paper.stamp(proposal["expires_at"])]
    if proposal["context"].endswith("-funding"):
        lines.append("CONDITIONAL: actual USDC funding is insufficient. Verify the amount, repatriate and reconcile, then obtain a fresh proposal.")
    if proposal["kind"]=="cancel":
        lines.append("The previous indicative proposal is no longer actionable.")
    for asset,weight in sorted(proposal["targets_bps"].items()):
        lines.append(f"{asset}: {weight/100:.2f}% indicative target")
    for asset,cents in sorted(proposal["legs_cents"].items()):
        lines.append(f"{asset}: {cents/100:+.2f} USD indicative change")
    mail.set_content("\n".join(lines))
    return mail


def notify(path,saved,now,program):
    journal=saved.get("notifications")
    if not journal:
        return
    r=saved["result"]
    valid=r["state"]=="proposal" and r["expires_at"]>now
    proposal=dict(kind="proposal" if valid else "cancel",
                  context=(r["profile"]+"-shadow"+("-funding" if val.decimal(r.get("funding_required_usd","0"))>0 else "")) if valid else "shadow",
                  targets_bps=r["targets_bps"] if valid else {},
                  legs_cents=r["legs_cents"] if valid else {},
                  expires_at=r["expires_at"] if valid else now+600)
    alerts.prepare(journal,proposal,now)
    paper.atomic_json(path,saved)
    if journal["pending"]:
        alerts.send(message(journal,journal["pending"],now),program)
        alerts.accepted(journal,now)


def fingerprint(wallet):
    snapshot=wallet.get("snapshot")
    if not snapshot:
        return None
    content=[sc.asset_preferences(wallet),snapshot["balances"],wallet.get("reserve_contract")]
    return hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()


def public(saved,wallet,now):
    result=saved.get("result") or dict(state="waiting",reason="Advisor not evaluated")
    if saved.get("evaluated_at") is not None and (
        not 0<=now-saved["evaluated_at"]<=MAX_AGE or result.get("profile")!=wallet["profile"]
        or result.get("expires_at",now+1)<=now or
        (result["state"]=="proposal" and (result.get("policy")!=POLICY or saved.get("balance_fingerprint")!=fingerprint(wallet)
         or wallet["status"]["state"]!="ready" or not wallet.get("snapshot")
         or not -120<=now-wallet["snapshot"]["timestamp"]<=sc.MAX_AGE))):
        result=dict(result,state="stale",reason="Advisor evaluation expired or profile changed",legs_cents={})
    j=saved.get("notifications")
    return dict(**result,evaluated_at=saved.get("evaluated_at"),notifications_enabled=bool(j),
                notification_pending=bool(j and j["pending"]),mail_error=saved.get("mail_error"))


def dashboard_advisor(folder,now,valuation=None,gas_view=None):
    path=folder/FILE
    if not path.exists():
        return dict(state="not_configured")
    try:
        saved=json.loads(path.read_text())
        wallet=sc.read_state(folder)
        check(saved["identity"]==val.digest_identity(wallet),"Wallet identity changed")
        result=public(saved,wallet,now)
        if result["state"]=="proposal" and (not valuation or valuation.get("state")!="ready"
                or valuation.get("stale") or valuation.get("capital_reference",{}).get("state")!="ready"
                or valuation["capital_reference"].get("revision")!=result.get("reference_revision")
                or val.decimal(valuation["capital_reference"].get("provisional_usd","0"))!=val.decimal(result.get("provisional_usd","0"))
                or not gas_view or gas_view.get("stale") or gas_view.get("state")!="sufficient"):
            result.update(state="stale",reason="Current wallet valuation or gas state changed",legs_cents={})
        return result
    except (OSError,ValueError,KeyError,TypeError):
        return dict(state="unavailable")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session",required=True,type=Path)
    parser.add_argument("--sendmail",default="/usr/sbin/sendmail")
    sub=parser.add_subparsers(dest="action",required=True)
    p=sub.add_parser("init")
    p.add_argument("--paper-session",required=True,type=Path)
    p.add_argument("--market-db",type=Path,default=Path("reports/market-health/health.sqlite3"))
    for k,v in DEFAULTS.items():
        p.add_argument("--"+k.replace("_","-"),type=int,default=v)
    p=sub.add_parser("enable-mail")
    p.add_argument("--from",dest="sender",required=True)
    for action in ("update","status","disable-mail"):
        sub.add_parser(action)
    args=parser.parse_args(argv)
    path=args.session/FILE
    try:
        if args.session.stat().st_mode & 0o077:
            raise ValueError("Session directory must be private")
        os.umask(0o077)
        with (args.session/".advisor-lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            wallet=sc.read_state(args.session)
            now=int(time.time())
            code=0
            if args.action=="init":
                if path.exists():
                    raise ValueError("Already initialized")
                saved=dict(schema=1,identity=val.digest_identity(wallet),paper_session=str(args.paper_session.resolve()),
                           market_db=str(args.market_db.resolve()),config=validate_config({k:getattr(args,k) for k in DEFAULTS}),
                           result=None,evaluated_at=None,notifications=None)
            else:
                saved=json.loads(path.read_text())
                if saved["schema"]!=1 or saved["identity"]!=val.digest_identity(wallet):
                    raise ValueError("Invalid advisor identity")
                if args.action=="enable-mail":
                    if saved["notifications"]:
                        raise ValueError("Mail already enabled")
                    saved["notifications"]=alerts.new_journal(wallet,args.sender)
                    saved["notifications"]["mode"]="wallet_shadow"
                elif args.action=="disable-mail":
                    saved["notifications"]=None
                    saved["mail_error"]=None
                elif args.action=="update":
                    if saved.get("notifications") and saved["notifications"]["identity"]!=alerts.identity(wallet):
                        raise ValueError("Mail identity changed; disable and re-enable mail")
                    saved.update(result=evaluate(args.session,wallet,saved,now),evaluated_at=now,
                                 balance_fingerprint=fingerprint(wallet),mail_error=None)
                    fresh=sc.read_state(args.session)
                    if fresh["profile"]!=wallet["profile"] or fingerprint(fresh)!=fingerprint(wallet):
                        saved["result"]=dict(state="blocked",reason="Wallet changed during evaluation",profile=fresh["profile"],legs_cents={})
                    # Write evaluation before any mail; retry with stable event ID.
                    paper.atomic_json(path,saved)
                    try:
                        notify(path,saved,now,args.sendmail)
                    except (OSError,ValueError,subprocess.SubprocessError):
                        saved["mail_error"]="Local mail submission failed; pending notification retained"
                        code=1
            if args.action!="status":
                paper.atomic_json(path,saved)
            print(json.dumps(public(saved,wallet,now),indent=2))
            return code
    except (OSError,ValueError,KeyError,TypeError):
        print("Advisor unavailable: check private session and configuration",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
