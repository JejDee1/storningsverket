"""v0.5.0 target freshness for the map: stale targets fade and disappear, and targets from
paused sources are hidden.

Aircraft: fade from 60 s without a new position, gone at 120 s (ADS-B is polled every 60 s).
Ships (AIS, by the source's own position time): underway fade from 5 min, gone at 10 min;
anchored/moored (nav status 1/5) and other slow statuses fade from 10 min, gone at 20 min.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

AC_FADE_S, AC_GONE_S = 60.0, 120.0
SHIP_GONE_S = {"underway": 600.0, "still": 1200.0}
STILL_NAV = {1, 5, 6}  # at anchor, moored, aground

AIS_FEEDS = ("digitraffic", "kystverket", "aisstream", "aishub", "barentswatch")


def _epoch(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _parts(source: Any) -> list[str]:
    return [p.strip() for p in str(source or "").replace(",", "+").split("+") if p.strip()]


def _feed_of(part: str) -> str:
    p = part.lower()
    if p.startswith("egen") or p.startswith("own") or p.startswith("local"):
        return "egna"
    for f in AIS_FEEDS:
        if p.startswith(f):
            return f
    return "adsb"


def source_visible(source: Any, feeds: dict[str, bool], *, ais: bool = False) -> bool:
    parts = _parts(source)
    if not parts:
        return True
    for part in parts:
        f = _feed_of(part)
        if ais and f == "adsb":
            f = "digitraffic"  # unknown AIS tag: treat as the default network feed
        if feeds.get(f, True):
            return True
    return False


def aircraft_fresh(rows: list[dict[str, Any]], feeds: dict[str, bool], now: float | None = None) -> list[dict[str, Any]]:
    now = now or time.time()
    out = []
    for r in rows:
        t = _epoch(r.get("ts"))
        age = (now - t) if t else 0.0
        if age > AC_GONE_S or not source_visible(r.get("source"), feeds):
            continue
        r["age_s"] = round(max(0.0, age))
        r["stale"] = round(min(1.0, max(0.0, (age - AC_FADE_S) / (AC_GONE_S - AC_FADE_S))), 2)
        out.append(r)
    return out


def vessels_fresh(rows: list[dict[str, Any]], feeds: dict[str, bool], now: float | None = None) -> list[dict[str, Any]]:
    now = now or time.time()
    out = []
    for r in rows:
        t = _epoch(r.get("pos_ts")) or _epoch(r.get("ts"))
        age = (now - t) if t else 0.0
        try:
            nav = int(r.get("nav_stat")) if r.get("nav_stat") is not None else None
        except (TypeError, ValueError):
            nav = None
        gone = SHIP_GONE_S["still"] if nav in STILL_NAV else SHIP_GONE_S["underway"]
        if age > gone or not source_visible(r.get("source"), feeds, ais=True):
            continue
        r["age_s"] = round(max(0.0, age))
        r["stale"] = round(min(1.0, max(0.0, (age - gone / 2) / (gone / 2))), 2)
        out.append(r)
    return out
