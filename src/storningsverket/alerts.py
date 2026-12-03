"""Alert building shared by the API, notifications and reports."""

from __future__ import annotations

import sqlite3
from typing import Any

from storningsverket.config import Settings
from storningsverket.geo import bearing_deg, haversine_m, h3_boundary_lonlat, to_mgrs
from storningsverket.spoof.detect import SPOOF_LABELS, SPOOF_PRIORITY


def recent_spoof_events(conn: sqlite3.Connection, settings: Settings, *, minutes: float | None = None, at_ts: str | None = None) -> list[dict[str, Any]]:
    """Spoofing events in the window ending at ``at_ts`` (default: newest observation)."""
    from storningsverket.db import latest_observation_ts, spoof_events_since
    from storningsverket.spoof.run import iso_minus

    end = at_ts or latest_observation_ts(conn)
    if not end:
        return []
    window = float(minutes if minutes is not None else settings.spoofing.window_minutes)
    return spoof_events_since(conn, iso_minus(end, window), until=end)


def build_alerts(
    hexes: list[dict[str, Any]],
    aircraft: list[dict[str, Any]],
    settings: Settings,
    spoof: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Jamming alerts (H3 hex P1/P2, degraded aircraft P3) and spoofing alerts.

    Each alert carries ``alert_class``: ``"störning"`` (jamming, NIC/NACp) or
    ``"spoofing"`` (falsk position). They are separate classes on purpose.
    """
    alerts: list[dict[str, Any]] = []
    home = settings.home
    xsrc_by_cell: dict[str, tuple[int, int]] = {}
    for ac in aircraft:
        if ac.get("degraded") and ac.get("xsrc") is not None and ac.get("h3_cell"):
            n, ok = xsrc_by_cell.get(ac["h3_cell"], (0, 0))
            xsrc_by_cell[ac["h3_cell"]] = (n + 1, ok + (1 if int(ac["xsrc"]) == 1 else 0))
    for hx in hexes:
        if hx["band"] == "red":
            priority = "P1"
        elif hx["band"] == "yellow":
            priority = "P2"
        else:
            continue
        # Cross-source validation: if most checked degraded aircraft in this
        # cell are disputed by the second source, step the alert down one level.
        xs = xsrc_by_cell.get(hx["h3_cell"], (0, 0))
        xsrc_note = None
        if xs[0]:
            xsrc_note = f"Korsvalidering: {xs[1]} av {xs[0]} degraderade bekräftade av andra källan."
            if xs[1] * 2 < xs[0]:
                priority = "P2" if priority == "P1" else "P3"
        boundary = h3_boundary_lonlat(hx["h3_cell"])
        if not boundary:
            continue
        # approximate cell centre
        lat = sum(p[1] for p in boundary[:-1]) / max(1, len(boundary) - 1)
        lon = sum(p[0] for p in boundary[:-1]) / max(1, len(boundary) - 1)
        alerts.append(
            {
                "id": f"hex-{hx['h3_cell']}-{hx['bucket_start']}",
                "priority": priority,
                "kind": "hex",
                "alert_class": "störning",
                "title": f"GNSS-degradering {hx['band'].upper()} i H3 {hx['h3_cell'][:8]}…",
                "detail": (
                    f"{hx['n_bad']} av {hx['n_good'] + hx['n_bad']} luftfartyg med låg integritet "
                    f"({hx['pct_bad']:.1f} % efter GPSJAM-formel)."
                ),
                "lat": lat,
                "lon": lon,
                "h3_cell": hx["h3_cell"],
                "pct_bad": hx["pct_bad"],
                "band": hx["band"],
                "xsrc_note": xsrc_note,
                "range_km": round(haversine_m(home.lat, home.lon, lat, lon) / 1000.0, 1),
                "bearing": round(bearing_deg(home.lat, home.lon, lat, lon), 1),
                "mgrs": to_mgrs(lat, lon, 4),
            }
        )
    # Individual degraded aircraft as P3 unless already inside a P1/P2 hex we list
    for ac in aircraft:
        if not ac.get("degraded") or ac.get("lat") is None:
            continue
        if ac.get("xsrc") is not None and int(ac["xsrc"]) == 0:
            # The other free source disagrees: most likely a feed artefact. Suppress.
            continue
        alerts.append(
            {
                "id": f"ac-{ac['icao']}-{ac['ts']}",
                "priority": "P3",
                "kind": "aircraft",
                "alert_class": "störning",
                "title": f"{(ac.get('flight') or ac['icao']).strip()} NIC={ac.get('nic')} NACp={ac.get('nac_p')}",
                "detail": "Rapporterar låg navigationsintegritet/noggrannhet.",
                "lat": ac["lat"],
                "lon": ac["lon"],
                "icao": ac["icao"],
                "flight": ac.get("flight"),
                "nic": ac.get("nic"),
                "nac_p": ac.get("nac_p"),
                "range_km": round(haversine_m(home.lat, home.lon, ac["lat"], ac["lon"]) / 1000.0, 1),
                "bearing": round(bearing_deg(home.lat, home.lon, ac["lat"], ac["lon"]), 1),
                "mgrs": to_mgrs(ac["lat"], ac["lon"], 4),
            }
        )
    # Spoofing: newest event per (aircraft, kind)
    seen: set[tuple[str, str]] = set()
    for ev in spoof or []:
        key = (ev["icao"], ev["kind"])
        if key in seen or ev.get("lat") is None:
            continue
        seen.add(key)
        vessel = ev.get("target_kind") == "vessel" or ev.get("mmsi")
        if vessel:
            from storningsverket.spoof.vessels import VESSEL_SPOOF_LABELS, VESSEL_SPOOF_PRIORITY
            name = (ev.get("flight") or ev.get("mmsi") or ev["icao"]).strip()
            label = VESSEL_SPOOF_LABELS.get(ev["kind"], ev["kind"])
            prio = ev.get("priority") or VESSEL_SPOOF_PRIORITY.get(ev["kind"], "P3")
            title = f"AIS-SPOOFING {label} · {name}"
        else:
            name = (ev.get("flight") or ev["icao"]).strip()
            label = SPOOF_LABELS.get(ev["kind"], ev["kind"])
            prio = ev.get("priority") or SPOOF_PRIORITY.get(ev["kind"], "P3")
            title = f"SPOOFING {label} · {name}"
        alerts.append(
            {
                "id": f"spoof-{ev['icao']}-{ev['kind']}-{ev['ts']}",
                "priority": prio,
                "kind": "spoof",
                "alert_class": "spoofing",
                "spoof_kind": ev["kind"],
                "target_kind": ev.get("target_kind") or ("vessel" if vessel else "aircraft"),
                "title": title,
                "detail": ev.get("detail") or "",
                "ts": ev["ts"],
                "lat": ev["lat"],
                "lon": ev["lon"],
                "icao": ev["icao"],
                "mmsi": ev.get("mmsi"),
                "flight": ev.get("flight"),
                "nic": ev.get("nic"),
                "range_km": round(haversine_m(home.lat, home.lon, ev["lat"], ev["lon"]) / 1000.0, 1),
                "bearing": round(bearing_deg(home.lat, home.lon, ev["lat"], ev["lon"]), 1),
                "mgrs": to_mgrs(ev["lat"], ev["lon"], 4),
            }
        )
    order = {"P1": 0, "P2": 1, "P3": 2}
    alerts.sort(key=lambda a: (order.get(a["priority"], 9), a.get("range_km") or 0))
    cov = getattr(settings, "coverage", None)
    if cov is not None:
        # Whole-region feed: single-aircraft P3 only near home; cap the list length.
        if cov.p3_radius_km and cov.p3_radius_km > 0:
            alerts = [a for a in alerts if not (a["kind"] == "aircraft" and (a.get("range_km") or 0) > cov.p3_radius_km)]
        if cov.max_alerts and cov.max_alerts > 0:
            alerts = alerts[: int(cov.max_alerts)]
    return alerts
