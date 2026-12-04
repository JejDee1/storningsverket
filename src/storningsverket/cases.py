"""F4 event archive: each disturbance is a 'case' (start, end, affected targets, export)."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import h3

from storningsverket.geo import haversine_m, to_mgrs
from storningsverket.places import place_phrase
from storningsverket.report import alarm_level

GAP = timedelta(minutes=45)
NEAR_KM = 150.0
HEX_KM2 = float(h3.average_hexagon_area(5, unit="km^2"))

SCHEMA_CASES = """
CREATE TABLE IF NOT EXISTS event_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    start_ts TEXT NOT NULL,
    end_ts TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    level TEXT,
    lat REAL,
    lon REAL,
    radius_km REAL,
    n_hexes INTEGER NOT NULL DEFAULT 0,
    area_km2 REAL,
    n_aircraft INTEGER NOT NULL DEFAULT 0,
    n_vessels INTEGER NOT NULL DEFAULT 0,
    icaos TEXT,
    mmsis TEXT,
    summary TEXT,
    extra TEXT,
    UNIQUE(start_ts, lat, lon)
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_CASES)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def _cell_ll(cell: str) -> tuple[float, float] | None:
    try:
        lat, lon = h3.cell_to_latlng(cell)
        return float(lat), float(lon)
    except Exception:
        return None


def rebuild_cases(conn: sqlite3.Connection, *, hours: float = 168.0, now: datetime | None = None) -> list[dict[str, Any]]:
    """Cluster red/yellow hexes in time and space into cases and upsert them."""
    ensure_schema(conn)
    now = now or datetime.now(timezone.utc)
    start = _iso(now - timedelta(hours=hours))
    rows = list(
        conn.execute(
            """SELECT h3_cell, bucket_start, band, n_bad, n_good, pct_bad, resolution, bucket_seconds
                 FROM hex_stats
                WHERE bucket_start >= ? AND band IN ('red', 'yellow')
                ORDER BY bucket_start""",
            (start,),
        )
    )
    clusters: list[dict[str, Any]] = []
    for r in rows:
        ll = _cell_ll(r["h3_cell"])
        if not ll:
            continue
        ts = r["bucket_start"]
        placed = False
        for c in clusters:
            gap = _parse(ts) - _parse(c["end_ts"])
            if gap < timedelta(0) or gap <= GAP:
                if haversine_m(c["lat"], c["lon"], ll[0], ll[1]) / 1000.0 <= NEAR_KM:
                    # running centroid
                    n = c["n_hexes"] + 1
                    c["lat"] = (c["lat"] * c["n_hexes"] + ll[0]) / n
                    c["lon"] = (c["lon"] * c["n_hexes"] + ll[1]) / n
                    c["end_ts"] = max(c["end_ts"], ts)
                    c["n_hexes"] = n
                    c["bands"].append(r["band"])
                    c["cells"].add(r["h3_cell"])
                    c["pct"].append(float(r["pct_bad"] or 0))
                    placed = True
                    break
        if not placed:
            clusters.append({
                "start_ts": ts,
                "end_ts": ts,
                "lat": ll[0],
                "lon": ll[1],
                "n_hexes": 1,
                "bands": [r["band"]],
                "cells": {r["h3_cell"]},
                "pct": [float(r["pct_bad"] or 0)],
                "bucket_s": int(r["bucket_seconds"] or 900),
            })

    cases: list[dict[str, Any]] = []
    for c in clusters:
        # close if last hex is older than GAP
        stale = now - _parse(c["end_ts"]) > GAP
        status = "closed" if stale else "open"
        # hex rows carry the bucket START; the case covers start .. last bucket start + bucket length.
        # (before: observations were only joined at the exact bucket-start second -> "0 luftfartyg,
        # 0 fartyg" and identical start/end times for one-bucket cases)
        win_end = _iso(_parse(c["end_ts"]) + timedelta(seconds=c.get("bucket_s", 900)))
        c["end_ts"] = win_end
        icaos = [
            r["icao"]
            for r in conn.execute(
                """SELECT DISTINCT icao FROM observations
                    WHERE ts >= ? AND ts <= ? AND excluded_reason IS NULL
                      AND degraded = 1 AND lat IS NOT NULL""",
                (c["start_ts"], win_end),
            ).fetchall()
        ]
        # filter by distance to case centre
        near_ac = []
        for icao in icaos:
            row = conn.execute(
                """SELECT lat, lon, flight FROM observations
                    WHERE icao = ? AND ts >= ? AND ts <= ? AND lat IS NOT NULL
                    ORDER BY ts DESC LIMIT 1""",
                (icao, c["start_ts"], win_end),
            ).fetchone()
            if row and haversine_m(c["lat"], c["lon"], row["lat"], row["lon"]) / 1000.0 <= NEAR_KM:
                near_ac.append({"icao": icao, "flight": row["flight"]})
        near_vs = []
        try:
            for row in conn.execute(
                """SELECT DISTINCT mmsi, name, lat, lon FROM ais_observations
                    WHERE ts >= ? AND ts <= ? AND lat IS NOT NULL""",
                (c["start_ts"], win_end),
            ).fetchall():
                if haversine_m(c["lat"], c["lon"], row["lat"], row["lon"]) / 1000.0 <= NEAR_KM:
                    near_vs.append({"mmsi": row["mmsi"], "name": row["name"]})
        except sqlite3.Error:
            pass
        # unique mmsi
        seen_m: set[str] = set()
        uniq_vs = []
        for v in near_vs:
            if v["mmsi"] in seen_m:
                continue
            seen_m.add(v["mmsi"])
            uniq_vs.append(v)
        level = "P1" if "red" in c["bands"] else "P2"
        radius = 0.0
        for cell in c["cells"]:
            ll = _cell_ll(cell)
            if ll:
                radius = max(radius, haversine_m(c["lat"], c["lon"], ll[0], ll[1]) / 1000.0)
        place = ""
        try:
            place = place_phrase(c["lat"], c["lon"]) or ""
        except Exception:
            place = ""
        mgrs = to_mgrs(c["lat"], c["lon"], 4)
        area = round(len(c["cells"]) * HEX_KM2, 1)
        summary = (
            f"Störningsfall {c['start_ts'][:16].replace('T', ' ')}–{c['end_ts'][11:16]} UTC"
            f"{', ' + place if place else ''}. "
            f"Nivå {level}, {len(c['cells'])} hex (~{area:.0f} km²), "
            f"{len(near_ac)} luftfartyg, {len(uniq_vs)} fartyg. MGRS {mgrs}."
        )
        rec = {
            "start_ts": c["start_ts"],
            "end_ts": c["end_ts"],
            "status": status,
            "level": level,
            "lat": round(c["lat"], 5),
            "lon": round(c["lon"], 5),
            "radius_km": round(radius, 1),
            "n_hexes": len(c["cells"]),
            "area_km2": area,
            "n_aircraft": len(near_ac),
            "n_vessels": len(uniq_vs),
            "icaos": json.dumps([a["icao"] for a in near_ac], ensure_ascii=False),
            "mmsis": json.dumps([v["mmsi"] for v in uniq_vs], ensure_ascii=False),
            "summary": summary,
            "extra": json.dumps({
                "place": place,
                "mgrs": mgrs,
                "aircraft": near_ac[:80],
                "vessels": uniq_vs[:80],
                "mean_pct_bad": round(sum(c["pct"]) / max(1, len(c["pct"])), 1),
            }, ensure_ascii=False),
        }
        conn.execute(
            """INSERT INTO event_cases (
                    start_ts, end_ts, status, level, lat, lon, radius_km,
                    n_hexes, area_km2, n_aircraft, n_vessels, icaos, mmsis, summary, extra
               ) VALUES (
                    :start_ts, :end_ts, :status, :level, :lat, :lon, :radius_km,
                    :n_hexes, :area_km2, :n_aircraft, :n_vessels, :icaos, :mmsis, :summary, :extra
               )
               ON CONFLICT(start_ts, lat, lon) DO UPDATE SET
                    end_ts=excluded.end_ts, status=excluded.status, level=excluded.level,
                    radius_km=excluded.radius_km, n_hexes=excluded.n_hexes, area_km2=excluded.area_km2,
                    n_aircraft=excluded.n_aircraft, n_vessels=excluded.n_vessels,
                    icaos=excluded.icaos, mmsis=excluded.mmsis, summary=excluded.summary, extra=excluded.extra
            """,
            rec,
        )
        cases.append(rec)
    conn.commit()
    return list_cases(conn, hours=hours)


def list_cases(conn: sqlite3.Connection, *, hours: float = 168.0) -> list[dict[str, Any]]:
    ensure_schema(conn)
    start = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        "SELECT * FROM event_cases WHERE start_ts >= ? ORDER BY start_ts DESC",
        (start,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["aircraft"] = json.loads(d.get("icaos") or "[]")
        except json.JSONDecodeError:
            d["aircraft"] = []
        try:
            d["vessels"] = json.loads(d.get("mmsis") or "[]")
        except json.JSONDecodeError:
            d["vessels"] = []
        try:
            d["extra"] = json.loads(d.get("extra") or "{}")
        except json.JSONDecodeError:
            d["extra"] = {}
        out.append(d)
    return out


def get_case(conn: sqlite3.Connection, case_id: int) -> dict[str, Any] | None:
    ensure_schema(conn)
    row = conn.execute("SELECT * FROM event_cases WHERE id = ?", (case_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    for k in ("icaos", "mmsis", "extra"):
        try:
            d[k] = json.loads(d.get(k) or ("{}" if k == "extra" else "[]"))
        except json.JSONDecodeError:
            pass
    return d


def export_case_text(case: dict[str, Any]) -> str:
    extra = case.get("extra") if isinstance(case.get("extra"), dict) else {}
    if isinstance(case.get("extra"), str):
        try:
            extra = json.loads(case["extra"])
        except json.JSONDecodeError:
            extra = {}
    ac = extra.get("aircraft") or []
    vs = extra.get("vessels") or []
    lines = [
        "PEJL m/26 — störningsfall",
        case.get("summary") or "",
        f"Start: {case.get('start_ts')}   Slut: {case.get('end_ts')}   Status: {case.get('status')}",
        f"Läge: {case.get('lat')}, {case.get('lon')}   MGRS: {extra.get('mgrs') or '–'}",
        f"Nivå: {case.get('level')}   Hex: {case.get('n_hexes')}   Yta: {case.get('area_km2')} km²",
        f"Luftfartyg ({case.get('n_aircraft') or len(ac)}):",
    ]
    for a in ac:
        if isinstance(a, dict):
            lines.append(f"  {a.get('flight') or ''}  {a.get('icao')}")
        else:
            lines.append(f"  {a}")
    lines.append(f"Fartyg ({case.get('n_vessels') or len(vs)}):")
    for v in vs:
        if isinstance(v, dict):
            lines.append(f"  {v.get('name') or ''}  {v.get('mmsi')}")
        else:
            lines.append(f"  {v}")
    lines.append("")
    lines.append("Detta är en sammanställning av observationer, inte ett faktum om en enskild störsändare.")
    return "\n".join(lines) + "\n"
