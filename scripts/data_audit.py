"""Retrospective shadow comparison of committed paper candles and market polls."""
from contextlib import closing
from decimal import Decimal
import json
import sqlite3

if __package__:
    from .market_health import ASSETS, HOUR, SETTLE, distance, price
    from .paper_session import MAX_FILL_AGE, stamp
else:
    from market_health import ASSETS, HOUR, SETTLE, distance, price
    from paper_session import MAX_FILL_AGE, stamp

WINDOW = 168
STATES = ("healthy", "degraded", "fallback", "halted")


def market_index(path, first, last, now):
    """Read the latest poll and earliest timely usable poll per exact close."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            WITH hourly AS (
                SELECT target, MAX(id) AS latest_id,
                    MIN(CASE WHEN state IN ('healthy','degraded','fallback')
                         AND observed_at BETWEEN target + ? AND target + ?
                         THEN id END) AS timely_id
                FROM polls WHERE target BETWEEN ? AND ? AND observed_at <= ?
                GROUP BY target
            )
            SELECT hourly.target, latest.payload, timely.observed_at AS timely_at
            FROM hourly JOIN polls AS latest ON latest.id = hourly.latest_id
            LEFT JOIN polls AS timely ON timely.id = hourly.timely_id
            ORDER BY hourly.target
        """, (SETTLE, MAX_FILL_AGE, first, last, now))
        return {r["target"]: (json.loads(r["payload"]), r["timely_at"]) for r in rows}


def compare(candles, index):
    """Evaluate every committed hour; no warm-up, forward fill or price substitution."""
    counts = dict(agree=0, divergent=0, halted=0, missing=0,
                  timely_reference_hours=0, binance_comparable_hours=0,
                  binance_mismatch_hours=0)
    detail = []
    worst = None
    for candle in candles:
        target = candle[0]
        paper = dict(zip(ASSETS, map(price, candle[1:])))
        poll, timely = index.get(target, (None, None))
        entry = dict(timestamp=stamp(target), status="missing", reference=None,
                     max_deviation_bps=None, timely_at=stamp(timely) if timely is not None else None,
                     binance_exact=None, monitor_state=None, observed_at=None)
        if poll is not None:
            if poll["target"] != target or poll["state"] not in STATES:
                raise ValueError("Invalid market poll identity or state")
            entry.update(monitor_state=poll["state"], observed_at=stamp(poll["observed_at"]))
            if timely is not None:
                counts["timely_reference_hours"] += 1
            primary = poll["providers"]["binance"]["prices"]
            if all(asset in primary for asset in ASSETS):
                exact = all(Decimal(paper[a]) == Decimal(price(primary[a])) for a in ASSETS)
                entry["binance_exact"] = exact
                counts["binance_comparable_hours"] += 1
                counts["binance_mismatch_hours"] += int(not exact)
            if poll["state"] == "halted":
                entry["status"] = "halted"
            else:
                reference = poll["reference_prices"]
                threshold = float(poll["max_deviation_bps"])
                if not 0 < threshold < float("inf"):
                    raise ValueError("Invalid monitor tolerance")
                deviation = max(distance(paper[a], price(reference[a])) for a in ASSETS)
                entry.update(reference=poll["selected_provider"], max_deviation_bps=deviation,
                             status="agree" if deviation <= threshold else "divergent")
                worst = deviation if worst is None else max(worst, deviation)
        counts[entry["status"]] += 1
        detail.append(entry)
    compared = counts["agree"] + counts["divergent"]
    return dict(available=True, hours=len(candles), compared_hours=compared,
                comparison_coverage_pct=100*compared/len(candles) if candles else None,
                max_deviation_bps=worst, **counts, rows=detail[-12:][::-1],
                start=stamp(candles[0][0]) if candles else None,
                end=stamp(candles[-1][0]) if candles else None)


def audit(state, market, now):
    """Use only the committed session state and the independent read-only database."""
    candles = [row for row in state["candles"][-WINDOW:] if row[0] >= state["start"]]
    try:
        index = market_index(market, candles[0][0], candles[-1][0], now) if candles else {}
        return compare(candles, index)
    except (sqlite3.Error, ValueError, KeyError, TypeError, ArithmeticError, OSError) as exc:
        return dict(available=False, error=str(exc).replace(str(market), "market database"))
