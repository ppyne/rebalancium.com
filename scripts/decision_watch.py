"""Explain the frozen 0.18 paper policy without changing execution."""
from decimal import Decimal
import math

if __package__:
    from .paper_session import ASSETS, HOUR, MAX_FILL_AGE, stamp
else:
    from paper_session import ASSETS, HOUR, MAX_FILL_AGE, stamp

STEP = 24 * HOUR
LOOKBACK = 4800
MOMENTUM = 2160
REQUIRED = 5


def trends(state, target):
    """Explain a committed signal using only candles available at its close."""
    rows = state["candles"]
    i = (target - rows[0][0]) // HOUR
    if i < LOOKBACK-1 or i >= len(rows) or rows[i][0] != target:
        raise ValueError("Missing signal history")
    result = []
    for j, asset in enumerate(ASSETS, 1):
        close = Decimal(rows[i][j])
        sma = sum(Decimal(r[j]) for r in rows[i-LOOKBACK+1:i+1]) / LOOKBACK
        previous = Decimal(rows[i-MOMENTUM][j])
        if min(close, sma, previous) <= 0:
            raise ValueError("Invalid signal price")
        gap = float((close/sma-1)*100)
        momentum = float((close/previous-1)*100)
        if not all(math.isfinite(x) for x in (gap,momentum)):
            raise ValueError("Invalid trend metric")
        result.append(dict(asset=asset,close=float(close),sma=float(sma),
                           gap_pct=gap,momentum_pct=momentum,bullish=close>sma and close>previous))
    return result


def watch(state, session, decisions, trades, now, epoch):
    """Audit the last completed decision and its exact simulated trade legs."""
    start = state["start"]
    gate, count = False, 0
    for i, decision in enumerate(decisions):
        if (epoch(decision["signal_timestamp"]) != start+i*STEP or
                epoch(decision["timestamp"]) != start+i*STEP+HOUR):
            raise ValueError("Unexpected paper decision schedule")
        breadth = decision["breadth"]
        if breadth not in (0,25,50,75,100):
            raise ValueError("Invalid breadth")
        if gate:
            if breadth <= 50:
                gate, count = False, 0
        else:
            count = count+1 if breadth >= 75 else 0
            if count >= REQUIRED:
                gate, count = True, 0
        if gate != decision["gate_open"]:
            raise ValueError("Gate reconstruction mismatch")
    latest = decisions[-1] if decisions else None
    next_signal = start+len(decisions)*STEP
    result = dict(available=True, status="waiting", confirmation_count=None if gate else count,
                  confirmation_required=REQUIRED, next_signal=stamp(next_signal),
                  next_execution=stamp(next_signal+HOUR), latest=latest,
                  trends=[], legs=[], recent=False, trend_consistent=None)
    if latest:
        result["trends"] = trends(state,epoch(latest["signal_timestamp"]))
        result["trend_consistent"] = 25*sum(r["bullish"] for r in result["trends"]) == latest["breadth"]
        result["legs"] = [{k:r[k] for k in ("asset","side","price","notional","fee","target_weight_pct","timestamp")}
                          for r in trades if r["timestamp"]==latest["timestamp"] and
                          r["signal_timestamp"]==latest["signal_timestamp"]]
        result["recent"] = 0 <= now-epoch(latest["timestamp"]) <= MAX_FILL_AGE
        if latest["skipped"]:
            result["status"] = "skipped"
        elif result["legs"]:
            result["status"] = "paper_trade"
        elif not gate and session["metrics"]["final_risky_pct"] <= 1e-8:
            result["status"] = "cash_wait"
        else:
            result["status"] = "no_trade"
    if (session["stale"] or session["worker_stale"] or
            not session.get("status") or session["status"]["state"] != "ready" or
            result["trend_consistent"] is False):
        result["status"] = "data_unavailable"
        result["recent"] = False
    return result


def explain(state, session, decisions, trades, now, epoch):
    try:
        return watch(state,session,decisions,trades,now,epoch)
    except (ValueError,TypeError,KeyError,ArithmeticError,IndexError) as exc:
        return dict(available=False,status="data_unavailable",error=str(exc))
