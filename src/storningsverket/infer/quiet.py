"""Quiet-period detection: no red/yellow H3 buckets for 24 or 48 hours."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def quiet_status(hex_history: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    last = None
    for row in hex_history:
        if row.get("band") in {"red", "yellow"}:
            t = _parse(row.get("bucket_start"))
            if t and (last is None or t > last):
                last = t
    if last is None:
        return {
            "quiet_24h": True,
            "quiet_48h": True,
            "last_alert_bucket": None,
            "hours_since_alert": None,
            "note": "Ingen röd eller gul hex i underlaget.",
        }
    hours = (now - last).total_seconds() / 3600.0
    return {
        "quiet_24h": hours >= 24,
        "quiet_48h": hours >= 48,
        "last_alert_bucket": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hours_since_alert": round(hours, 2),
        "note": "Tyst period räknas från senaste röda/gula H3-bucka (minst 24 resp. 48 timmar).",
    }


def load_hex_history(conn, hours: float = 168.0) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        """
        SELECT h3_cell, bucket_start, band, pct_bad, n_good, n_bad
        FROM hex_stats
        WHERE bucket_start >= ?
        ORDER BY bucket_start
        """,
        (cutoff,),
    ).fetchall()
    return [dict(r) for r in rows]
