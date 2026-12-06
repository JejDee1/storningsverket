"""Extra daily-report sections: jammer positions, military / authority traffic, hourly timeline."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from storningsverket.config import Settings
from storningsverket.geo import bearing_deg, haversine_m, to_mgrs
from storningsverket.places import compass, place_phrase
from storningsverket.roles import aircraft_role, vessel_role


def _bounds(day: str) -> tuple[str, str]:
    from storningsverket.report import _day_bounds
    return _day_bounds(day)


def jammer_positions(conn: sqlite3.Connection, settings: Settings, start: str, end: str) -> list[dict[str, Any]]:
    home = settings.home
    out: list[dict[str, Any]] = []
    rows = list(conn.execute(
        """SELECT ts, method, lat, lon, rms_km, n_samples, detail
             FROM localizations WHERE ts >= ? AND ts < ? AND lat IS NOT NULL AND lon IS NOT NULL
             ORDER BY ts""",
        (start, end),
    ))
    for r in rows:
        lat, lon = float(r["lat"]), float(r["lon"])
        item = {
            "ts": r["ts"],
            "method": r["method"],
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "mgrs": to_mgrs(lat, lon),
            "rms_km": r["rms_km"],
            "n_aircraft": r["n_samples"],
            "place": place_phrase(lat, lon),
            "range_km": round(haversine_m(home.lat, home.lon, lat, lon) / 1000.0, 1),
            "bearing": round(bearing_deg(home.lat, home.lon, lat, lon), 0),
            "source": "lokaliseringsfit",
        }
        out.append(item)
    for r in conn.execute(
        """SELECT ts, method, area_50_km2, area_90_km2, peak_lat, peak_lon
             FROM heatmaps WHERE ts >= ? AND ts < ? AND peak_lat IS NOT NULL
             ORDER BY ts""",
        (start, end),
    ):
        lat, lon = float(r["peak_lat"]), float(r["peak_lon"])
        out.append({
            "ts": r["ts"],
            "method": r["method"],
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "mgrs": to_mgrs(lat, lon),
            "area_50_km2": r["area_50_km2"],
            "area_90_km2": r["area_90_km2"],
            "place": place_phrase(lat, lon),
            "range_km": round(haversine_m(home.lat, home.lon, lat, lon) / 1000.0, 1),
            "bearing": round(bearing_deg(home.lat, home.lon, lat, lon), 0),
            "source": "sannolikhetskarta",
        })
    return out


def _ac_unique(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT icao,
               MAX(flight) AS flight, MAX(operator) AS operator, MAX(ac_type) AS ac_type,
               MAX(ac_desc) AS ac_desc, MAX(db_flags) AS db_flags,
               MIN(ts) AS first_ts, MAX(ts) AS last_ts, COUNT(*) AS n,
               AVG(lat) AS lat, AVG(lon) AS lon
          FROM observations
         WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL AND lat IS NOT NULL
         GROUP BY icao
        """,
        (start, end),
    )
    return [dict(r) for r in rows]


def traffic_stats(conn: sqlite3.Connection, start: str, end: str) -> dict[str, Any]:
    acs = _ac_unique(conn, start, end)
    mil: list[dict[str, Any]] = []
    gov: list[dict[str, Any]] = []
    specific: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in acs:
        role = aircraft_role(a)
        rec = {
            "icao": a["icao"], "flight": a.get("flight"), "type": a.get("ac_type"),
            "first": a["first_ts"], "last": a["last_ts"], "n": a["n"],
            "lat": a.get("lat"), "lon": a.get("lon"),
            "specific": role["specific"], "gov_kind": role["gov_kind"],
        }
        if role["is_mil"]:
            mil.append(rec)
        if role["is_authority"]:
            gov.append(rec)
        if role["specific"]:
            specific[role["specific"]].append(rec)

    vessels = [dict(r) for r in conn.execute(
        """
        SELECT mmsi, MAX(name) AS name, MAX(callsign) AS callsign, MAX(ship_type) AS ship_type,
               MIN(ts) AS first_ts, MAX(ts) AS last_ts, COUNT(*) AS n
          FROM ais_observations WHERE ts >= ? AND ts < ?
         GROUP BY mmsi
        """,
        (start, end),
    )]
    auth_vs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in vessels:
        role = vessel_role(v)
        if role["is_authority"]:
            auth_vs[role["authority_kind"]].append({
                "mmsi": v["mmsi"], "name": v.get("name"), "first": v["first_ts"], "last": v["last_ts"], "n": v["n"],
            })
    return {
        "n_aircraft": len(acs),
        "n_military": len(mil),
        "military": mil,
        "specific": {k: v for k, v in specific.items()},
        "n_authority_ac": len(gov),
        "authority_ac": gov,
        "n_vessels": len(vessels),
        "authority_vessels": {k: v for k, v in auth_vs.items()},
        "n_authority_vessels": sum(len(v) for v in auth_vs.values()),
    }


def hourly_timeline(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    hours: dict[str, dict[str, int]] = {}
    for r in conn.execute(
        """
        SELECT substr(ts, 1, 13) AS hr,
               COUNT(DISTINCT icao) AS n_ac,
               COUNT(DISTINCT CASE WHEN degraded = 1 THEN icao END) AS n_deg
          FROM observations
         WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL
         GROUP BY hr
        """,
        (start, end),
    ):
        hours[r["hr"]] = {"hour": r["hr"] + ":00Z", "n_aircraft": r["n_ac"] or 0, "n_degraded": r["n_deg"] or 0,
                          "n_red": 0, "n_yellow": 0, "n_spoof": 0}
    for r in conn.execute(
        """
        SELECT substr(bucket_start, 1, 13) AS hr,
               SUM(CASE WHEN band = 'red' THEN 1 ELSE 0 END) AS n_red,
               SUM(CASE WHEN band = 'yellow' THEN 1 ELSE 0 END) AS n_yellow
          FROM hex_stats WHERE bucket_start >= ? AND bucket_start < ?
         GROUP BY hr
        """,
        (start, end),
    ):
        hours.setdefault(r["hr"], {"hour": r["hr"] + ":00Z", "n_aircraft": 0, "n_degraded": 0, "n_red": 0, "n_yellow": 0, "n_spoof": 0})
        hours[r["hr"]]["n_red"] = r["n_red"] or 0
        hours[r["hr"]]["n_yellow"] = r["n_yellow"] or 0
    for r in conn.execute(
        "SELECT substr(ts, 1, 13) AS hr, COUNT(*) AS n FROM spoof_events WHERE ts >= ? AND ts < ? GROUP BY hr",
        (start, end),
    ):
        hours.setdefault(r["hr"], {"hour": r["hr"] + ":00Z", "n_aircraft": 0, "n_degraded": 0, "n_red": 0, "n_yellow": 0, "n_spoof": 0})
        hours[r["hr"]]["n_spoof"] = r["n"] or 0
    return [hours[k] for k in sorted(hours)]


def compare_week(conn: sqlite3.Connection, settings: Settings, day: str) -> dict[str, Any]:
    """Average military / authority / disturbance counts over the previous 7 closed days (not including ``day``)."""
    d0 = date.fromisoformat(day)
    keys = ("n_military", "n_authority_ac", "n_authority_vessels", "n_red_cells", "n_yellow_cells", "n_spoof_events", "n_degraded_aircraft")
    acc = {k: 0.0 for k in keys}
    n = 0
    from storningsverket.report import collect_day
    for i in range(1, 8):
        d = (d0 - timedelta(days=i)).isoformat()
        try:
            rep = collect_day(conn, settings, d, extra=False)
        except Exception:
            continue
        tr = traffic_stats(conn, *_bounds(d))
        acc["n_military"] += tr["n_military"]
        acc["n_authority_ac"] += tr["n_authority_ac"]
        acc["n_authority_vessels"] += tr["n_authority_vessels"]
        acc["n_red_cells"] += rep.get("n_red_cells") or 0
        acc["n_yellow_cells"] += rep.get("n_yellow_cells") or 0
        acc["n_spoof_events"] += rep.get("n_spoof_events") or 0
        acc["n_degraded_aircraft"] += rep.get("n_degraded_aircraft") or 0
        n += 1
    avg = {k: (round(acc[k] / n, 2) if n else None) for k in keys}
    avg["days"] = n
    return avg


def enrich(conn: sqlite3.Connection, settings: Settings, day: str, rep: dict[str, Any]) -> dict[str, Any]:
    start, end = _bounds(day)
    tr = traffic_stats(conn, start, end)
    rep["traffic"] = tr
    rep["jammers"] = jammer_positions(conn, settings, start, end)
    rep["hourly"] = hourly_timeline(conn, start, end)
    try:  # v0.6.0: military loiter > 30 min (tanker / SIGINT / MPA / ISR), always marked as an assessment
        from storningsverket.report_loiter import loitering

        rep["loiter"] = loitering(conn, start, end)
    except Exception as exc:  # noqa: BLE001 — never lose the rest of the report
        rep["loiter"] = []
        rep["loiter_error"] = type(exc).__name__
    rep["week_avg"] = compare_week(conn, settings, day)
    return rep
