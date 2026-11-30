"""Glue: run spoofing detection on recent SQLite history and store events."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from storningsverket.config import Settings
from storningsverket.db import insert_spoof_events, recent_track_rows
from storningsverket.spoof.detect import detect_spoofing


def iso_minus(ts: str, minutes: float) -> str:
    base = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (base - timedelta(minutes=float(minutes))).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_spoof_detection(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    snapshot_ts: str,
    icaos: list[str] | None = None,
) -> dict[str, Any]:
    cfg = settings.spoofing
    if not cfg.enabled:
        return {"n_new": 0, "n_events": 0}
    since = iso_minus(snapshot_ts, cfg.window_minutes)
    rows = recent_track_rows(conn, since=since, icaos=icaos)
    events = detect_spoofing(rows, cfg, nic_threshold=settings.flagging.nic_threshold)
    # Loops and clusters are states, not instants: store them once per window
    # per aircraft, not again on every snapshot while they last.
    ongoing = {
        (r["icao"], r["kind"])
        for r in conn.execute(
            "SELECT DISTINCT icao, kind FROM spoof_events WHERE ts >= ? AND ts < ? AND kind IN ('loop', 'cluster')",
            (since, snapshot_ts),
        ).fetchall()
    }
    events = [e for e in events if not (e["kind"] in ("loop", "cluster") and (e["icao"], e["kind"]) in ongoing)]
    n_new = insert_spoof_events(conn, events)
    return {"n_new": n_new, "n_events": len(events)}
