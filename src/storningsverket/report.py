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
from storningsverket.regions import region_of
from storningsverket.geo import bearing_deg, h3_boundary_lonlat, haversine_m

BLUESKY_LIMIT = 300
REPO_URL = "https://github.com/JejDee1/storningsverket"
COMPASS = ["N", "NO", "O", "SO", "S", "SV", "V", "NV"]


# Daily report closes at 21:00 UTC and covers the 24 hours ending then.
REPORT_HOUR_UTC = 21


def _day_bounds(day: str) -> tuple[str, str]:
    """Window for report date D: 21:00 UTC on D-1 until 21:00 UTC on D."""
    d = date.fromisoformat(day)
    end = datetime(d.year, d.month, d.day, REPORT_HOUR_UTC, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(hours=24)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ")


def yesterday_utc(now: datetime | None = None) -> str:
    """Latest report date that has already closed (21:00 UTC)."""
    return latest_closed_day(now)


def latest_closed_day(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if now.hour >= REPORT_HOUR_UTC:
        return now.date().isoformat()
    return (now.date() - timedelta(days=1)).isoformat()


def _centroid(cell: str) -> tuple[float, float] | None:
    ring = h3_boundary_lonlat(cell)
    if not ring:
        return None
    pts = ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def _compass(brg: float) -> str:
    return COMPASS[int(((brg % 360) + 22.5) // 45) % 8]


def collect_day(conn: sqlite3.Connection, settings: Settings, day: str, *, extra: bool = True) -> dict[str, Any]:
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
        c["region"] = region_of(cen[0], cen[1])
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
    rep = {
        "day": day,
        "home": {"name": home.name, "lat": home.lat, "lon": home.lon},
        "n_snapshots": obs["snaps"] or 0,
        "n_aircraft": obs["n_ac"] or 0,
        "n_degraded_aircraft": obs["n_deg"] or 0,
        "n_vessels": vessels or 0,
        "hexes": hexes,
        "regions": _by_region(hexes),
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
    if extra:
        from storningsverket.report_extra import enrich
        enrich(conn, settings, day, rep)
        from storningsverket.report_share import attach_share_baseline
        attach_share_baseline(conn, rep, start, end)
    return rep


def to_geojson(rep: dict[str, Any]) -> dict[str, Any]:
    feats = []
    for h in rep["hexes"]:
        feats.append({
            "type": "Feature",
            "properties": {"typ": "störning", **{k: h[k] for k in ("h3_cell", "level", "first", "last", "max_pct_bad", "n_red", "n_yellow", "max_n_bad", "range_km", "bearing")}, "region": h.get("region") or ""},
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


def _by_region(hexes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Red/yellow cells per sea/land region over the whole area (not only near the pejlplats)."""
    acc: dict[str, dict[str, Any]] = {}
    for h in hexes:
        g = acc.setdefault(h.get("region") or "övrigt", {"region": h.get("region") or "övrigt", "n_red": 0, "n_yellow": 0, "max_pct_bad": 0.0})
        g["n_red" if h["n_red"] else "n_yellow"] += 1
        g["max_pct_bad"] = max(g["max_pct_bad"], float(h["max_pct_bad"]))
    return sorted(acc.values(), key=lambda g: (-g["n_red"], -g["n_yellow"], g["region"]))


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
    if rep.get("correction"):
        prev = rep.get("corrects_generated") or "tidigare körning"
        lines.append(f"KORREKTION av tidigare rapport (genererad {prev}). Siffror i denna fil ersätter den äldre.")
        lines.append("")
    share = rep.get("share") or {}
    if share.get("warning"):
        lines.append(share["warning"])
        lines.append("")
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
        regs = rep.get("regions") or []
        if regs:
            lines.append("Per område: " + "; ".join(
                f"{g['region']} {g['n_red']} röda/{g['n_yellow']} gula (max {g['max_pct_bad']:.0f} %)" for g in regs[:8]) + ".")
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
    win = rep.get("window") or {}
    if win.get("start"):
        lines.append(f"Fönster: {win['start'][11:16]}–{win['end'][11:16]} UTC (stänger 21:00).")
    jams = rep.get("jammers") or []
    if jams:
        lines.append("")
        lines.append("Troliga störsändarlägen:")
        for j in jams[:8]:
            coord = f"{j['lat']:.4f} N {j['lon']:.4f} E, {j.get('mgrs') or '—'}"
            extra = f", {j['place']}" if j.get("place") else ""
            unc = ""
            if j.get("area_90_km2"):
                unc = f", 90 % inom {j['area_90_km2']:.0f} km²"
            elif j.get("rms_km"):
                unc = f", osäkerhet ca {float(j['rms_km']):.0f} km"
            lines.append(f"- {j.get('ts','')[11:16]} UTC: {coord}{extra}{unc} ({j.get('method') or j.get('source')}).")
    tr = rep.get("traffic") or {}
    if tr:
        lines.append("")
        lines.append(f"Militära luftfartyg i luften: {tr.get('n_military', 0)} unika (av {tr.get('n_aircraft', 0)} totalt).")
        for label, items in sorted((tr.get("specific") or {}).items()):
            first = min(x["first"] for x in items)
            last = max(x["last"] for x in items)
            lines.append(f"- {label}: {len(items)} st, först {first[11:16]} sist {last[11:16]} UTC.")
        if tr.get("n_authority_ac") or tr.get("n_authority_vessels"):
            kinds = {}
            for a in tr.get("authority_ac") or []:
                kinds[a.get("gov_kind") or "Myndighet"] = kinds.get(a.get("gov_kind") or "Myndighet", 0) + 1
            for k, vs in (tr.get("authority_vessels") or {}).items():
                kinds[k] = kinds.get(k, 0) + len(vs)
            parts = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items()))
            lines.append(f"Myndigheter / räddning: {parts or '–'}.")
        avg = rep.get("week_avg") or {}
        if avg.get("days"):
            def _d(key, now):
                a = avg.get(key)
                if a is None:
                    return ""
                if now > a + 0.5:
                    return f" (över 7-dygnssnitt {a:.1f})"
                if now < a - 0.5:
                    return f" (under 7-dygnssnitt {a:.1f})"
                return f" (nära 7-dygnssnitt {a:.1f})"
            lines.append(
                "Jämfört med sju föregående dygn:"
                + _d("n_military", tr.get("n_military") or 0)
                + " militära,"
                + _d("n_red_cells", rep.get("n_red_cells") or 0)
                + " röda celler."
            )
    if "loiter" in rep:
        from storningsverket.report_loiter import summary_lines

        lines += summary_lines(rep.get("loiter") or [])
    hours = rep.get("hourly") or []
    if hours:
        top = max(hours, key=lambda h: h.get("n_red", 0) * 10 + h.get("n_yellow", 0) * 3 + h.get("n_degraded", 0))
        lines.append(f"Mest påverkat klockslag: {top['hour'][11:16]} UTC ({top.get('n_red',0)} röda, {top.get('n_yellow',0)} gula, {top.get('n_degraded',0)} låg NIC).")
    lines += ["", "Öppen data (adsb.fi, airplanes.live, Digitraffic, Kystverket, ev. aisstream.io / AISHub). Indikationer, inte bevis.", REPO_URL]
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
        rep = collect_day(conn, settings, day, extra=True)
    finally:
        if own:
            conn.close()
    from storningsverket.report_pdf import write_pdf

    out_dir = report_dir(settings) / day
    out_dir.mkdir(parents=True, exist_ok=True)
    rep["window"] = {"start": _day_bounds(day)[0], "end": _day_bounds(day)[1], "close": "21:00 UTC"}
    rep["alarm_level"] = alarm_level(rep)
    json_path = out_dir / f"rapport-{day}.json"
    if json_path.is_file():
        try:
            previous = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = None
        keys = ("n_degraded_aircraft", "n_red_cells", "n_yellow_cells", "n_spoof_events", "n_aircraft", "alarm_level")
        if previous and any(previous.get(k) != rep.get(k) for k in keys):
            rep["correction"] = True
            rep["corrects_generated"] = previous.get("generated")
            rep["previous"] = {k: previous.get(k) for k in keys}
    summary = summary_text(rep)
    post = bluesky_text(rep)
    files = {
        "geojson": out_dir / f"stv-{day}.geojson",
        "csv": out_dir / f"stv-{day}.csv",
        "summary": out_dir / f"sammanfattning-{day}.txt",
        "txt": out_dir / f"rapport-{day}.txt",
        "pdf": out_dir / f"rapport-{day}.pdf",
        "bluesky": out_dir / f"bluesky-{day}.txt",
        "json": out_dir / f"rapport-{day}.json",
    }
    files["geojson"].write_text(json.dumps(to_geojson(rep), ensure_ascii=False, indent=1), encoding="utf-8")
    files["csv"].write_text(to_csv(rep), encoding="utf-8")
    files["summary"].write_text(summary, encoding="utf-8")
    files["txt"].write_text(summary, encoding="utf-8")
    files["bluesky"].write_text(post, encoding="utf-8")
    try:
        write_pdf(rep, files["pdf"])
    except Exception as exc:  # noqa: BLE001 — a PDF failure must not drop the text report
        files.pop("pdf", None)
        rep["pdf_error"] = type(exc).__name__
    meta = {k: v for k, v in rep.items() if k not in ("hexes", "spoof")}
    meta.update({"summary": summary, "bluesky": post, "bluesky_chars": len(post),
                 "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "files": {k: v.name for k, v in files.items()}})
    files["json"].write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta | {"dir": str(out_dir)}


def report_dir(settings: Settings) -> Path:
    return settings.resolved_data_dir / "reports"


def alarm_level(rep: dict[str, Any]) -> str:
    """Same scale as LARM on the C2 map: P1 (röd cell eller P1-spoof), P2, P3, ok."""
    spoof = rep.get("spoof") or []
    if int(rep.get("n_red_cells") or 0) or any(str(s.get("priority") or "") == "P1" for s in spoof):
        return "P1"
    if int(rep.get("n_yellow_cells") or 0) or spoof or int(rep.get("n_spoof_events") or 0):
        return "P2"
    if int(rep.get("n_degraded_aircraft") or 0):
        return "P3"
    return "ok"


LEVEL_LABELS_SV = {"P1": "P1 – allvarlig störning", "P2": "P2 – tydlig störning", "P3": "P3 – enstaka låg integritet", "ok": "Ingen störning"}
# Same colours as the C2 LARM list (style.css --p1/--p2/--p3 / cyan).
LEVEL_COLORS = {"P1": "#ff8a3d", "P2": "#f5a623", "P3": "#7a8f70", "ok": "#3dffc8"}


def list_reports(settings: Settings) -> list[dict[str, Any]]:
    """Archive entries, newest first, with LARM colour level."""
    root = report_dir(settings)
    if not root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in root.iterdir():
        try:
            date.fromisoformat(p.name)
        except ValueError:
            continue
        path = p / f"rapport-{p.name}.json"
        if not path.is_file():
            continue
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {"day": p.name}
        level = meta.get("alarm_level") or alarm_level(meta)
        out.append({
            "day": p.name,
            "level": level,
            "level_label": LEVEL_LABELS_SV.get(level, level),
            "color": LEVEL_COLORS.get(level, LEVEL_COLORS["ok"]),
            "n_red_cells": int(meta.get("n_red_cells") or 0),
            "n_yellow_cells": int(meta.get("n_yellow_cells") or 0),
            "n_spoof_events": int(meta.get("n_spoof_events") or 0),
            "n_degraded_aircraft": int(meta.get("n_degraded_aircraft") or 0),
            "n_disturbances": int(meta.get("n_red_cells") or 0) + int(meta.get("n_yellow_cells") or 0) + int(meta.get("n_spoof_events") or 0),
            "correction": bool(meta.get("correction")),
            "corrects_generated": meta.get("corrects_generated"),
        })
    return sorted(out, key=lambda x: x["day"], reverse=True)


def pending_days(settings: Settings, now: datetime | None = None, *, lookback: int = 7) -> list[str]:
    """Closed report dates in the last ``lookback`` days that have no file yet."""
    now = now or datetime.now(timezone.utc)
    last = date.fromisoformat(latest_closed_day(now))
    missing = []
    existing = {x["day"] if isinstance(x, dict) else x for x in list_reports(settings)}
    for i in range(lookback):
        d = (last - timedelta(days=i)).isoformat()
        if d not in existing:
            missing.append(d)
    return missing


def ensure_yesterday(settings: Settings, now: datetime | None = None) -> dict[str, Any] | None:
    """Back-compat name: write the latest closed (21:00 UTC) report if missing."""
    return ensure_due_reports(settings, now=now)


def ensure_due_reports(settings: Settings, now: datetime | None = None) -> dict[str, Any] | None:
    """Write every missing closed report in the last week; return the newest one written (or existing due)."""
    now = now or datetime.now(timezone.utc)
    written = None
    for day in reversed(pending_days(settings, now)):
        try:
            written = write_daily_report(settings, day)
        except Exception:
            raise
    return written
