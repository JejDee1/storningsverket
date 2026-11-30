"""API for the alternate rutnät view: time-windowed rectangular GNSS cells."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import FastAPI, Query

from storningsverket.config import Settings
from storningsverket.db import connect
from storningsverket.gnss.cells import aggregate


def _since_iso(window_min: float) -> str:
    t = datetime.now(timezone.utc) - timedelta(minutes=window_min)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def observations_in_window(conn, since_iso: str) -> list[tuple]:
    rows = conn.execute(
        """
        SELECT ts, icao, lat, lon, nic, nac_p, degraded, flight, excluded_reason
        FROM observations
        WHERE ts >= ? AND lat IS NOT NULL AND lon IS NOT NULL
        """,
        (since_iso,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if d.get("excluded_reason"):
            continue
        out.append(
            (
                d["ts"],
                d["icao"],
                d["lat"],
                d["lon"],
                d.get("nic"),
                d.get("nac_p"),
                bool(d.get("degraded")),
                d.get("flight"),
            )
        )
    return out


def register_gnss_routes(app: FastAPI, settings: Settings) -> None:
    @app.get("/api/gnss/cells")
    def api_gnss_cells(
        window_min: float = Query(60, gt=0, le=24 * 60),
        cell_deg: float = Query(0.5, gt=0.05, le=5),
        min_aircraft: int = Query(1, ge=1),
    ) -> dict[str, Any]:
        since = _since_iso(window_min)
        conn = connect(settings.db_path)
        try:
            history = observations_in_window(conn, since)
        finally:
            conn.close()
        cells = aggregate(history, cell_deg, min_aircraft)
        return {
            "window_min": window_min,
            "cell_deg": cell_deg,
            "positions": len(history),
            "positions_flagged": sum(1 for h in history if h[6]),
            "cells": cells,
        }
