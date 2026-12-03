"""LÄGESSTATISTIK series (v0.4.0): G1 NIC share per region, G2 disturbance areas,
G3 military categories, G5 same time last week (omitted gracefully if no history)."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import h3

from storningsverket.regions import REGIONS, region_of
from storningsverket.roles import MIL_CATEGORY_LABELS, military_category

BUCKET_MINUTES = 15
HEX_KM2 = float(h3.average_hexagon_area(5, unit="km^2"))


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _floor_bucket(ts: str, minutes: int = BUCKET_MINUTES) -> str:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    m = (dt.minute // minutes) * minutes
    return dt.replace(minute=m, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _buckets(hours: float, now: datetime) -> list[str]:
    start = now - timedelta(hours=hours)
    # align
    start = start.replace(second=0, microsecond=0, minute=(start.minute // BUCKET_MINUTES) * BUCKET_MINUTES)
    out = []
    t = start
    while t <= now:
        out.append(_iso(t))
        t += timedelta(minutes=BUCKET_MINUTES)
    return out


def _nic_share_by_region(conn: sqlite3.Connection, start: str, end: str) -> dict[str, dict[str, dict[str, float]]]:
    """bucket -> region -> {n, n_low, share}."""
    rows = conn.execute(
        """SELECT ts, lat, lon, nic, low_nic, degraded
             FROM observations
            WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL AND lat IS NOT NULL""",
        (start, end),
    )
    acc: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in rows:
        b = _floor_bucket(r["ts"])
        reg = region_of(r["lat"], r["lon"])
        nic = r["nic"]
        low = False
        if nic is not None:
            low = int(nic) < 7
        elif r["low_nic"] or r["degraded"]:
            low = True
        else:
            continue  # no integrity info
        acc[b][reg][0] += 1
        if low:
            acc[b][reg][1] += 1
    out: dict[str, dict[str, dict[str, float]]] = {}
    for b, regs in acc.items():
        out[b] = {}
        for reg, (n, nlow) in regs.items():
            out[b][reg] = {"n": n, "n_low": nlow, "share": (nlow / n) if n else 0.0}
    return out


def _disturbance_areas(conn: sqlite3.Connection, start: str, end: str) -> dict[str, dict[str, float]]:
    """bucket_start -> {n_areas, area_km2} for red+yellow cells."""
    rows = conn.execute(
        """SELECT bucket_start, resolution, COUNT(*) AS n,
                  SUM(CASE WHEN band IN ('red','yellow') THEN 1 ELSE 0 END) AS n_bad
             FROM hex_stats
            WHERE bucket_start >= ? AND bucket_start < ? AND band IN ('red','yellow')
            GROUP BY bucket_start, resolution""",
        (start, end),
    )
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        res = int(r["resolution"] or 5)
        try:
            km2 = float(h3.average_hexagon_area(res, unit="km^2"))
        except Exception:
            km2 = HEX_KM2
        b = r["bucket_start"]
        n = int(r["n_bad"] or r["n"] or 0)
        cur = out.setdefault(b, {"n_areas": 0, "area_km2": 0.0})
        cur["n_areas"] += n
        cur["area_km2"] += n * km2
    for b in out:
        out[b]["area_km2"] = round(out[b]["area_km2"], 1)
    return out


def _military_series(conn: sqlite3.Connection, start: str, end: str) -> dict[str, dict[str, int]]:
    """bucket -> category -> unique icao count."""
    rows = conn.execute(
        """SELECT ts, icao, flight, operator, ac_type, ac_desc, db_flags
             FROM observations
            WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL AND icao IS NOT NULL""",
        (start, end),
    )
    seen: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in rows:
        cat = military_category(dict(r))
        if not cat:
            continue
        b = _floor_bucket(r["ts"])
        seen[b][cat].add(r["icao"])
    return {b: {c: len(s) for c, s in cats.items()} for b, cats in seen.items()}


def build_series(
    conn: sqlite3.Connection,
    *,
    hours: float = 24.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    start = _iso(now - timedelta(hours=float(hours)))
    end = _iso(now)
    week_start = _iso(now - timedelta(hours=float(hours), days=7))
    week_end = _iso(now - timedelta(days=7))

    buckets = _buckets(hours, now)
    nic = _nic_share_by_region(conn, start, end)
    areas = _disturbance_areas(conn, start, end)
    mil = _military_series(conn, start, end)
    nic_w = _nic_share_by_region(conn, week_start, week_end)
    areas_w = _disturbance_areas(conn, week_start, week_end)
    mil_w = _military_series(conn, week_start, week_end)
    has_week = bool(nic_w or areas_w or mil_w)

    def week_bucket(b: str) -> str:
        dt = datetime.fromisoformat(b.replace("Z", "+00:00")) - timedelta(days=7)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    g1 = []
    g2 = []
    g3 = []
    cats = list(MIL_CATEGORY_LABELS)
    for b in buckets:
        rec = {"ts": b, "regions": {}}
        for reg in REGIONS:
            cur = (nic.get(b) or {}).get(reg) or {"n": 0, "n_low": 0, "share": None}
            rec["regions"][reg] = cur
        if has_week:
            wb = week_bucket(b)
            rec["week_ago"] = {reg: ((nic_w.get(wb) or {}).get(reg) or {}).get("share") for reg in REGIONS}
        g1.append(rec)
        a = areas.get(b) or {"n_areas": 0, "area_km2": 0.0}
        item = {"ts": b, **a}
        if has_week:
            wa = areas_w.get(week_bucket(b)) or {}
            item["week_ago_n_areas"] = wa.get("n_areas")
            item["week_ago_area_km2"] = wa.get("area_km2")
        g2.append(item)
        counts = {c: (mil.get(b) or {}).get(c, 0) for c in cats}
        mitem = {"ts": b, "categories": counts, "total": sum(counts.values())}
        if has_week:
            wc = mil_w.get(week_bucket(b)) or {}
            mitem["week_ago"] = {c: wc.get(c, 0) for c in cats}
        g3.append(mitem)

    return {
        "hours": hours,
        "bucket_minutes": BUCKET_MINUTES,
        "has_week_ago": has_week,
        "week_note": None if has_week else "För lite historik för jämförelse med samma tid förra veckan (behöver 7 dygn).",
        "regions": list(REGIONS),
        "military_labels": dict(MIL_CATEGORY_LABELS),
        "g1_nic_share": g1,
        "g2_disturbance_areas": g2,
        "g3_military": g3,
        "series": [
            {"id": "g1", "label": "Andel NIC < 7 per område", "approved": True},
            {"id": "g2", "label": "Aktiva störningsområden och yta (km²)", "approved": True},
            {"id": "g3", "label": "Militära flyg per kategori (transport, tanker, ISR/EW, jakt)", "approved": True},
            {"id": "g5", "label": "Jämförelse med samma tid förra veckan", "approved": True, "overlay": True},
        ],
    }
