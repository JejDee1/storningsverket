"""Glue: run spoofing detection on recent SQLite history and store events."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from storningsverket.config import Settings
from storningsverket.db import insert_spoof_events, recent_ais_track_rows, recent_track_rows
from storningsverket.spoof.detect import detect_spoofing
from storningsverket.geo import haversine_m
from storningsverket.spoof.vessels import detect_vessel_spoofing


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


def run_vessel_spoof_detection(
    conn: sqlite3.Connection,
    settings: Settings,
    *,
    snapshot_ts: str,
    mmsis: list[str] | None = None,
) -> dict[str, Any]:
    """F1: AIS jump / on-land / loop / cluster, stored alongside aircraft spoof events."""
    cfg = settings.vessel_spoofing
    if not cfg.enabled:
        return {"n_new": 0, "n_events": 0}
    since = iso_minus(snapshot_ts, cfg.window_minutes)
    rows = recent_ais_track_rows(conn, since=since, mmsis=mmsis)
    events = detect_vessel_spoofing(rows, cfg)
    ongoing = {
        (r["icao"], r["kind"])
        for r in conn.execute(
            "SELECT DISTINCT icao, kind FROM spoof_events WHERE ts >= ? AND ts < ? AND kind IN ('loop', 'cluster', 'land', 'speed', 'jump')",
            (since, snapshot_ts),
        ).fetchall()
    }
    events = [e for e in events if not (e["kind"] in ("loop", "cluster", "land", "speed", "jump") and (e["icao"], e["kind"]) in ongoing)]
    # One alarm per cluster event: a cluster that drifts a few km is still the same event.
    recent_clusters = [
        (float(r["lat"]), float(r["lon"]))
        for r in conn.execute(
            "SELECT lat, lon FROM spoof_events WHERE kind = 'cluster' AND ts >= ? AND lat IS NOT NULL",
            (since,),
        ).fetchall()
    ]
    kept: list[dict[str, Any]] = []
    for e in events:
        if e["kind"] == "cluster" and e.get("lat") is not None:
            if any(haversine_m(e["lat"], e["lon"], la, lo) <= 5000.0 for la, lo in recent_clusters):
                continue
            recent_clusters.append((float(e["lat"]), float(e["lon"])))
        kept.append(e)
    events = kept
    n_new = insert_spoof_events(conn, events)
    return {"n_new": n_new, "n_events": len(events)}
