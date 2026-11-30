"""Open daily report: GeoJSON + CSV + a short Swedish summary + a Bluesky-ready text.

Written to ``<data_dir>/reports/<YYYY-MM-DD>/`` for one UTC day:

* ``stv-<dag>.geojson``  red/yellow H3 cells (strongest bucket of the day),
  spoofing events and the day's jammer-heatmap peak
* ``stv-<dag>.csv``      the same events as rows (UTF-8, comma separated)
* ``sammanfattning-<dag>.txt``  short Swedish summary
* ``bluesky-<dag>.txt``  post text, max 300 characters (Bluesky's limit)
* ``rapport-<dag>.json`` machine-readable summary

Nothing is posted anywhere. Posting is a separate, manual decision (see
docs/x-bot.md and docs/daily-report.md).
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from storningsverket.config import Settings
from storningsverket.geo import bearing_deg, h3_boundary_lonlat, haversine_m

BLUESKY_LIMIT = 300
REPO_URL = "https://github.com/JejDee1/storningsverket"
COMPASS = ["N", "NO", "O", "SO", "S", "SV", "V", "NV"]


def _day_bounds(day: str) -> tuple[str, str]:
    d = date.fromisoformat(day)
    nxt = d + timedelta(days=1)
    return f"{d.isoformat()}T00:00:00Z", f"{nxt.isoformat()}T00:00:00Z"


def yesterday_utc(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return (now.date() - timedelta(days=1)).isoformat()


def _centroid(cell: str) -> tuple[float, float] | None:
    ring = h3_boundary_lonlat(cell)
    if not ring:
        return None
    pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def _compass(brg: float) -> str:
    return COMPASS[int(((brg % 360) + 22.5) // 45) % 8]


def collect_day(conn: sqlite3.Connection, settings: Settings, day: str) -> dict[str, Any]:
    start, end = _day_bounds(day)
    home = settings.home
    obs = conn.execute(
        """
        SELECT COUNT(DISTINCT ts) AS snaps,
               COUNT(DISTINCT icao) AS n_ac,
               COUNT(DISTINCT CASE WHEN degraded = 1 THEN icao END) AS n_deg
        FROM observations WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL
        """,
        (start, end),
    ).fetchone()
    cells: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        "SELECT * FROM hex_stats WHERE bucket_start >= ? AND bucket_start < ? AND band IN ('red', 'yellow') ORDER BY bucket_start",
        (start, end),
    ).fetchall():
        c = cells.setdefault(
            r["h3_cell"],
            {"h3_cell": r["h3_cell"], "first": r["bucket_start"], "last": r["bucket_start"], "max_pct_bad": 0.0,
             "n_red": 0, "n_yellow": 0, "max_n_bad": 0},
        )
        c["last"] = r["bucket_start"]
        c["max_pct_bad"] = max(c["max_pct_bad"], float(r["pct_bad"]))
        c["max_n_bad"] = max(c["max_n_bad"], int(r["n_bad"]))
        c["n_red" if r["band"] == "red" else "n_yellow"] += 1
    hexes = []
    for c in cells.values():
        cen = _centroid(c["h3_cell"])
        if not cen:
            continue
        c["level"] = "röd" if c["n_red"] else "gul"
        c["lat"], c["lon"] = cen
        c["range_km"] = round(haversine_m(home.lat, home.lon, cen[0], cen[1]) / 1000.0, 1)
        c["bearing"] = round(bearing_deg(home.lat, home.lon, cen[0], cen[1]), 0)
        hexes.append(c)
    hexes.sort(key=lambda c: (-c["n_red"], -c["max_pct_bad"]))
    spoof = [dict(r) for r in conn.execute(
        "SELECT * FROM spoof_events WHERE ts >= ? AND ts < ? ORDER BY ts", (start, end)
    ).fetchall()]
    hm_row = conn.execute(
        "SELECT ts, method, area_50_km2, area_90_km2, peak_lat, peak_lon FROM heatmaps WHERE ts >= ? AND ts < ? ORDER BY ts DESC LIMIT 1",
        (start, end),
    ).fetchone()
    xs = conn.execute(
        "SELECT SUM(n_common) AS c, SUM(n_agree) AS a, COUNT(*) AS runs FROM crosscheck_runs WHERE ts >= ? AND ts < ? AND error IS NULL",
        (start, end),
    ).fetchone()
    vessels = conn.execute(
        "SELECT COUNT(DISTINCT mmsi) FROM ais_observations WHERE ts >= ? AND ts < ?", (start, end)
    ).fetchone()[0]
    return {
        "day": day,
        "home": {"name": home.name, "lat": home.lat, "lon": home.lon},
        "n_snapshots": obs["snaps"] or 0,
        "n_aircraft": obs["n_ac"] or 0,
        "n_degraded_aircraft": obs["n_deg"] or 0,
        "n_vessels": vessels or 0,
        "hexes": hexes,
        "n_red_cells": sum(1 for h in hexes if h["n_red"]),
        "n_yellow_cells": sum(1 for h in hexes if not h["n_red"]),
        "spoof": spoof,
        "n_spoof_events": len(spoof),
        "n_spoof_aircraft": len({s["icao"] for s in spoof}),
        "heatmap": dict(hm_row) if hm_row else None,
        "crosscheck": {
            "runs": xs["runs"] or 0,
            "agreement": round(xs["a"] / xs["c"], 3) if xs and xs["c"] else None,
        },
    }


def to_geojson(rep: dict[str, Any]) -> dict[str, Any]:
    feats = []
    for h in rep["hexes"]:
        feats.append({
            "type": "Feature",
            "properties": {"typ": "störning", **{k: h[k] for k in ("h3_cell", "level", "first", "last", "max_pct_bad", "n_red", "n_yellow", "max_n_bad", "range_km", "bearing")}},
            "geometry": {"type": "Polygon", "coordinates": [h3_boundary_lonlat(h["h3_cell"])]},
        })
    for s in rep["spoof"]:
        if s.get("lat") is None:
            continue
        feats.append({
            "type": "Feature",
            "properties": {"typ": "spoofing", **{k: s.get(k) for k in ("ts", "icao", "flight", "kind", "priority", "nic", "value", "detail")}},
            "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]},
        })
    hm = rep.get("heatmap")
    if hm and hm.get("peak_lat") is not None:
        feats.append({
            "type": "Feature",
            "properties": {"typ": "störkälla_trolig", "ts": hm["ts"], "metod": hm["method"],
                           "yta_50_km2": hm["area_50_km2"], "yta_90_km2": hm["area_90_km2"]},
            "geometry": {"type": "Point", "coordinates": [hm["peak_lon"], hm["peak_lat"]]},
        })
    return {
        "type": "FeatureCollection",
        "name": f"storningsverket-{rep['day']}",
        "properties": {k: rep[k] for k in ("day", "n_snapshots", "n_aircraft", "n_degraded_aircraft", "n_vessels",
                                            "n_red_cells", "n_yellow_cells", "n_spoof_events", "n_spoof_aircraft")}
        | {"källa": "Störningsverket – Pejl m/26, öppen ADS-B/AIS-data", "licens_kod": "MIT", "repo": REPO_URL},
        "features": feats,
    }


CSV_COLUMNS = ["typ", "tid_forsta_utc", "tid_senaste_utc", "lat", "lon", "h3_cell", "niva", "max_pct_bad",
               "antal", "icao", "anrop", "prioritet", "avstand_km", "bring_grader", "detalj"]


def to_csv(rep: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for h in rep["hexes"]:
        w.writerow(["störning", h["first"], h["last"], round(h["lat"], 5), round(h["lon"], 5), h["h3_cell"], h["level"],
                    round(h["max_pct_bad"], 1), h["n_red"] + h["n_yellow"], "", "", "P1" if h["n_red"] else "P2",
                    h["range_km"], int(h["bearing"]), f"max {h['max_n_bad']} degraderade luftfartyg i en bucket"])
    home = rep["home"]
    for s in rep["spoof"]:
        rng = brg = ""
        if s.get("lat") is not None:
            rng = round(haversine_m(home["lat"], home["lon"], s["lat"], s["lon"]) / 1000.0, 1)
            brg = int(round(bearing_deg(home["lat"], home["lon"], s["lat"], s["lon"])))
        w.writerow(["spoofing", s["ts"], s["ts"], s.get("lat"), s.get("lon"), "", s["kind"], "", 1, s["icao"],
                    (s.get("flight") or "").strip(), s["priority"], rng, brg, s.get("detail") or ""])
    return buf.getvalue()


def _spoof_kinds_sv(rep: dict[str, Any]) -> str:
    from storningsverket.spoof.detect import SPOOF_LABELS

    counts: dict[str, int] = {}
    for s in rep["spoof"]:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    return ", ".join(f"{SPOOF_LABELS.get(k, k).lower()} {n}" for k, n in sorted(counts.items(), key=lambda x: -x[1]))


def summary_text(rep: dict[str, Any]) -> str:
    day = rep["day"]
    name = rep["home"]["name"]
    lines = [f"Störningsverket – Pejl m/26 · dagsrapport {day} (UTC)", ""]
    if not rep["n_snapshots"]:
        lines.append("Ingen ADS-B-data lagrades under dygnet. STV var troligen avstängt.")
        return "\n".join(lines) + "\n"
    lines.append(
        f"Underlag: {rep['n_snapshots']} hämtningar, {rep['n_aircraft']} unika luftfartyg, "
        f"{rep['n_vessels']} unika fartyg (AIS)."
    )
    if rep["n_red_cells"] or rep["n_yellow_cells"]:
        lines.append(
            f"GNSS-störning: {rep['n_red_cells']} röda och {rep['n_yellow_cells']} gula H3-celler; "
            f"{rep['n_degraded_aircraft']} luftfartyg rapporterade låg integritet någon gång."
        )
        top = rep["hexes"][0]
        lines.append(
            f"Starkast: cell {top['h3_cell']} ca {top['range_km']:.0f} km {_compass(top['bearing'])} om {name}, "
            f"upp till {top['max_pct_bad']:.0f} % ({top['first'][11:16]}–{top['last'][11:16]} UTC)."
        )
    else:
        lines.append(f"Ingen röd eller gul H3-cell under dygnet. {rep['n_degraded_aircraft']} luftfartyg hade enstaka låg NIC.")
    if rep["n_spoof_events"]:
        lines.append(
            f"Spoofing-indikationer: {rep['n_spoof_events']} händelser hos {rep['n_spoof_aircraft']} luftfartyg "
            f"({_spoof_kinds_sv(rep)})."
        )
    else:
        lines.append("Inga spoofing-indikationer.")
    hm = rep.get("heatmap")
    if hm and hm.get("area_90_km2"):
        d = haversine_m(rep["home"]["lat"], rep["home"]["lon"], hm["peak_lat"], hm["peak_lon"]) / 1000.0
        b = bearing_deg(rep["home"]["lat"], rep["home"]["lon"], hm["peak_lat"], hm["peak_lon"])
        lines.append(
            f"Trolig störkälla (sannolikhetskarta {hm['ts'][11:16]} UTC): tätast ca {d:.0f} km {_compass(b)} om {name}; "
            f"90 % av sannolikheten inom {hm['area_90_km2']:.0f} km²."
        )
    xs = rep["crosscheck"]
    if xs["runs"] and xs["agreement"] is not None:
        lines.append(f"Korsvalidering adsb.fi/adsb.lol: {xs['runs']} jämförelser, {xs['agreement'] * 100:.0f} % överens.")
    lines += ["", "Öppen data (adsb.fi, adsb.lol, Digitraffic, aisstream.io). Indikationer, inte bevis.", REPO_URL]
    return "\n".join(lines) + "\n"


def bluesky_text(rep: dict[str, Any], *, limit: int = BLUESKY_LIMIT) -> str:
    """Short post. Bluesky counts graphemes; we count code points, which is never fewer."""
    day = rep["day"]
    name = rep["home"]["name"].replace("Fotskal", "Fotskäl")
    if not rep["n_snapshots"]:
        parts = [f"STV {day}: ingen data lagrad."]
    else:
        parts = [f"GNSS-läget {day} (UTC), väst-Sverige:"]
        if rep["n_red_cells"] or rep["n_yellow_cells"]:
            parts.append(f"{rep['n_red_cells']} röda/{rep['n_yellow_cells']} gula celler, {rep['n_degraded_aircraft']} flygplan med låg NIC.")
            top = rep["hexes"][0]
            parts.append(f"Starkast ~{top['range_km']:.0f} km {_compass(top['bearing'])} om {name}, {top['max_pct_bad']:.0f} %.")
        else:
            parts.append("Ingen tydlig störning.")
        if rep["n_spoof_events"]:
            parts.append(f"Spoofing-indikationer: {rep['n_spoof_aircraft']} flygplan.")
    tail = f"Öppen data, indikationer. {REPO_URL} #GNSS #GPSJAM"
    text = " ".join(parts) + "\n" + tail
    if len(text) > limit:
        text = " ".join(parts)
        if len(text) > limit:
            text = text[: limit - 1].rstrip() + "…"
    return text


def write_daily_report(settings: Settings, day: str | None = None, *, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    from storningsverket.db import connect

    day = day or yesterday_utc()
    date.fromisoformat(day)  # validate
    own = conn is None
    conn = conn or connect(settings.db_path)
    try:
        rep = collect_day(conn, settings, day)
    finally:
        if own:
            conn.close()
    out_dir = report_dir(settings) / day
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "geojson": out_dir / f"stv-{day}.geojson",
        "csv": out_dir / f"stv-{day}.csv",
        "summary": out_dir / f"sammanfattning-{day}.txt",
        "bluesky": out_dir / f"bluesky-{day}.txt",
        "json": out_dir / f"rapport-{day}.json",
    }
    summary = summary_text(rep)
    post = bluesky_text(rep)
    files["geojson"].write_text(json.dumps(to_geojson(rep), ensure_ascii=False, indent=1), encoding="utf-8")
    files["csv"].write_text(to_csv(rep), encoding="utf-8")
    files["summary"].write_text(summary, encoding="utf-8")
    files["bluesky"].write_text(post, encoding="utf-8")
    meta = {k: v for k, v in rep.items() if k not in ("hexes", "spoof")}
    meta.update({"summary": summary, "bluesky": post, "bluesky_chars": len(post),
                 "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "files": {k: v.name for k, v in files.items()}})
    files["json"].write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta | {"dir": str(out_dir)}


def report_dir(settings: Settings) -> Path:
    return settings.resolved_data_dir / "reports"


def list_reports(settings: Settings) -> list[str]:
    root = report_dir(settings)
    if not root.is_dir():
        return []
    days = []
    for p in root.iterdir():
        try:
            date.fromisoformat(p.name)
        except ValueError:
            continue
        if (p / f"rapport-{p.name}.json").is_file():
            days.append(p.name)
    return sorted(days, reverse=True)


def ensure_yesterday(settings: Settings, now: datetime | None = None) -> dict[str, Any] | None:
    """Write yesterday's report once, if it does not exist yet (called from serve)."""
    day = yesterday_utc(now)
    if (report_dir(settings) / day / f"rapport-{day}.json").is_file():
        return None
    return write_daily_report(settings, day)
