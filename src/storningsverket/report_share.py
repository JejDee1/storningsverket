"""X10: affected-share normalised against a time-of-day baseline, with a low-traffic warning."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

LOW_TRAFFIC = 8  # aircraft samples in a 15-min-ish bucket
LOOKBACK_DAYS = 14


def _hour(ts: str) -> int:
    try:
        return int(ts[11:13])
    except (TypeError, ValueError, IndexError):
        return 0


def attach_share_baseline(
    conn: sqlite3.Connection,
    rep: dict[str, Any],
    start: str,
    end: str,
    *,
    lookback_days: int = LOOKBACK_DAYS,
    min_traffic: int = LOW_TRAFFIC,
) -> dict[str, Any]:
    """Add ``share`` (hourly affected share vs baseline) to the daily report dict."""
    # Baseline window immediately preceding `start`.
    try:
        t0 = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        t0 = datetime.now(timezone.utc)
    base_start = (t0 - timedelta(days=lookback_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    base_rows = conn.execute(
        """SELECT bucket_start, SUM(n_good) AS g, SUM(n_bad) AS b
             FROM hex_stats
            WHERE bucket_start >= ? AND bucket_start < ?
            GROUP BY bucket_start""",
        (base_start, start),
    ).fetchall()
    hour_sum: dict[int, list[float]] = defaultdict(list)
    for r in base_rows:
        g, b = int(r["g"] or 0), int(r["b"] or 0)
        n = g + b
        if n < min_traffic:
            continue
        hour_sum[_hour(r["bucket_start"])].append(100.0 * b / n)
    baseline = {h: (sum(vs) / len(vs) if vs else None) for h, vs in hour_sum.items()}

    day_rows = conn.execute(
        """SELECT bucket_start, SUM(n_good) AS g, SUM(n_bad) AS b
             FROM hex_stats
            WHERE bucket_start >= ? AND bucket_start < ?
            GROUP BY bucket_start
            ORDER BY bucket_start""",
        (start, end),
    ).fetchall()
    series = []
    low = []
    for r in day_rows:
        g, b = int(r["g"] or 0), int(r["b"] or 0)
        n = g + b
        share = (100.0 * b / n) if n else None
        h = _hour(r["bucket_start"])
        base = baseline.get(h)
        low_traffic = n < min_traffic
        if low_traffic:
            low.append(r["bucket_start"])
        series.append({
            "ts": r["bucket_start"],
            "hour_utc": h,
            "n": n,
            "share": round(share, 2) if share is not None else None,
            "baseline": round(base, 2) if base is not None else None,
            "delta": round(share - base, 2) if share is not None and base is not None else None,
            "ratio": round(share / base, 2) if share is not None and base not in (None, 0) else None,
            "low_traffic": low_traffic,
        })
    peak = None
    comparable = [s for s in series if s.get("delta") is not None]
    if comparable:
        peak = max(comparable, key=lambda s: s["delta"])
    warning = None
    if low:
        warning = (
            f"Låg trafik i {len(low)} tidsintervall (färre än {min_traffic} luftfartyg i rutan) "
            "— andelen störda är osäker och ska inte jämföras rakt av."
        )
    rep["share"] = {
        "lookback_days": lookback_days,
        "min_traffic": min_traffic,
        "series": series,
        "peak_delta": peak,
        "n_low_traffic": len(low),
        "warning": warning,
        "note": (
            "Andel luftfartyg med låg integritet, normaliserad mot samma klocktimme de senaste "
            f"{lookback_days} dygnen. En positiv avvikelse betyder mer påverkan än vanligt vid den tiden."
        ),
    }
    return rep["share"]
