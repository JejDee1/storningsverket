"""Detect GNSS spoofing patterns in ADS-B tracks.

Jamming makes receivers *lose* the fix (NIC drops). Spoofing feeds them a false
but plausible fix, so NIC often stays high. We therefore look at the track
itself, not at NIC:

- ``jump``      positionshopp: a large jump between two consecutive reports
- ``speed``     omöjlig hastighet: implied (or reported) ground speed above a
                physical limit for civil traffic
- ``nic_ok_inconsistent``  NIC OK men inkonsekvent position: the implied speed
                disagrees with the aircraft's own reported ground speed while
                NIC says the position is fine
- ``loop``      cirkelmönster: the track turns two full laps or more inside a
                small radius (can also be a normal holding — low priority)
- ``cluster``   gemensam falsk position: several airborne aircraft at very
                different altitudes report almost the same position at once

All thresholds are in :class:`storningsverket.config.SpoofConfig`. Pure
functions, no I/O; tested in tests/test_spoof.py.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import datetime
from typing import Any, Iterable

from storningsverket.config import SpoofConfig
from storningsverket.geo import bearing_deg, haversine_m

KM_PER_S_TO_KT = 1943.844

SPOOF_LABELS = {
    "jump": "Positionshopp",
    "speed": "Omöjlig hastighet",
    "nic_ok_inconsistent": "NIC OK men inkonsekvent position",
    "loop": "Cirkelmönster",
    "cluster": "Gemensam falsk position",
}

SPOOF_PRIORITY = {
    "cluster": "P1",
    "jump": "P2",
    "speed": "P2",
    "nic_ok_inconsistent": "P2",
    "loop": "P3",
}


def _epoch(ts: str) -> float:
    return float(calendar.timegm(datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").timetuple()))


def _event(kind: str, cur: dict[str, Any], *, prev: dict[str, Any] | None = None, value: float | None = None, detail: str) -> dict[str, Any]:
    return {
        "ts": cur["ts"],
        "icao": cur["icao"],
        "flight": (cur.get("flight") or None),
        "kind": kind,
        "priority": SPOOF_PRIORITY[kind],
        "label": SPOOF_LABELS[kind],
        "lat": cur.get("lat"),
        "lon": cur.get("lon"),
        "prev_lat": prev.get("lat") if prev else None,
        "prev_lon": prev.get("lon") if prev else None,
        "nic": cur.get("nic"),
        "value": round(float(value), 1) if value is not None else None,
        "detail": detail,
    }


def _nic_ok(row: dict[str, Any], nic_threshold: int) -> bool:
    nic = row.get("nic")
    return nic is not None and int(nic) >= nic_threshold


def check_pair(prev: dict[str, Any], cur: dict[str, Any], cfg: SpoofConfig, *, nic_threshold: int = 7) -> dict[str, Any] | None:
    """Compare two consecutive reports of one aircraft. Returns at most one event."""
    dt = _epoch(cur["ts"]) - _epoch(prev["ts"])
    if dt <= 0:
        return None
    d_km = haversine_m(prev["lat"], prev["lon"], cur["lat"], cur["lon"]) / 1000.0
    implied_kt = (d_km / dt) * KM_PER_S_TO_KT
    nic_note = " NIC OK — typiskt för spoofing." if _nic_ok(cur, nic_threshold) else ""
    if d_km >= cfg.jump_km and dt <= cfg.jump_max_dt_s and implied_kt > cfg.max_speed_kt:
        return _event(
            "jump", cur, prev=prev, value=d_km,
            detail=f"Hopp {d_km:.1f} km på {dt:.0f} s (≈{implied_kt:.0f} kt).{nic_note}",
        )
    if dt >= cfg.min_dt_s and d_km >= 2.0 and implied_kt > cfg.max_speed_kt:
        return _event(
            "speed", cur, prev=prev, value=implied_kt,
            detail=f"Beräknad fart {implied_kt:.0f} kt över {d_km:.1f} km / {dt:.0f} s.{nic_note}",
        )
    gs = cur.get("gs")
    if gs is not None and float(gs) > cfg.max_speed_kt:
        return _event("speed", cur, prev=prev, value=float(gs), detail=f"Rapporterad markfart {float(gs):.0f} kt.{nic_note}")
    gs_prev = prev.get("gs")
    if (
        gs is not None
        and gs_prev is not None
        and dt >= 30
        and d_km >= 1.0
        and _nic_ok(cur, nic_threshold)
    ):
        reported = 0.5 * (float(gs) + float(gs_prev))
        if abs(implied_kt - reported) > cfg.gs_mismatch_kt:
            return _event(
                "nic_ok_inconsistent", cur, prev=prev, value=implied_kt - reported,
                detail=(
                    f"Positionerna ger {implied_kt:.0f} kt men flygplanet rapporterar {reported:.0f} kt, "
                    f"trots NIC {cur.get('nic')}."
                ),
            )
    return None


def detect_loop(track: list[dict[str, Any]], cfg: SpoofConfig) -> dict[str, Any] | None:
    """Accumulated signed turn ≥ loop_turn_deg inside loop_radius_km."""
    pts = [p for p in track if p.get("lat") is not None]
    if len(pts) < cfg.loop_min_points:
        return None
    clat = sum(p["lat"] for p in pts) / len(pts)
    clon = sum(p["lon"] for p in pts) / len(pts)
    r_max = max(haversine_m(clat, clon, p["lat"], p["lon"]) for p in pts) / 1000.0
    if r_max > cfg.loop_radius_km:
        return None
    bearings: list[float] = []
    for a, b in zip(pts, pts[1:]):
        if haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]) < 300.0:
            continue
        bearings.append(bearing_deg(a["lat"], a["lon"], b["lat"], b["lon"]))
    if len(bearings) < cfg.loop_min_points - 1:
        return None
    total = 0.0
    for b0, b1 in zip(bearings, bearings[1:]):
        total += (b1 - b0 + 540.0) % 360.0 - 180.0
    if abs(total) < cfg.loop_turn_deg:
        return None
    cur = pts[-1]
    ev = _event(
        "loop", cur, value=abs(total),
        detail=(
            f"Spåret har vridit {abs(total):.0f}° inom {r_max:.1f} km. "
            "Kan vara spoofat cirkelmönster — eller ett vanligt väntemönster."
        ),
    )
    ev["lat"], ev["lon"] = clat, clon
    return ev


def detect_clusters(snapshot: list[dict[str, Any]], cfg: SpoofConfig) -> list[dict[str, Any]]:
    """Several airborne aircraft at very different altitudes on (almost) the same spot."""
    air = [
        r for r in snapshot
        if r.get("lat") is not None and r.get("alt_baro") is not None and float(r["alt_baro"]) >= cfg.cluster_min_alt_ft
    ]
    used: set[str] = set()
    events: list[dict[str, Any]] = []
    for seed in air:
        if seed["icao"] in used:
            continue
        group = [
            r for r in air
            if r["icao"] not in used
            and haversine_m(seed["lat"], seed["lon"], r["lat"], r["lon"]) <= cfg.cluster_km * 1000.0
        ]
        if len(group) < cfg.cluster_min:
            continue
        alts = [float(r["alt_baro"]) for r in group]
        spread = max(alts) - min(alts)
        if spread < cfg.cluster_alt_spread_ft:
            continue
        icaos = sorted(r["icao"] for r in group)
        for r in group:
            used.add(r["icao"])
            events.append(
                _event(
                    "cluster", r, value=float(len(group)),
                    detail=(
                        f"{len(group)} luftfartyg på olika höjd ({min(alts):.0f}–{max(alts):.0f} ft) "
                        f"rapporterar samma position inom {cfg.cluster_km:.1f} km: {', '.join(icaos[:6])}"
                        + ("…" if len(icaos) > 6 else "")
                    ),
                )
            )
    return events


def _group_tracks(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    tracks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r.get("lat") is None or r.get("lon") is None or not r.get("icao") or r.get("excluded_reason"):
            continue
        tracks[r["icao"]].append(r)
    for t in tracks.values():
        t.sort(key=lambda r: r["ts"])
    return tracks


def detect_spoofing(rows: Iterable[dict[str, Any]], cfg: SpoofConfig, *, nic_threshold: int = 7) -> list[dict[str, Any]]:
    """Run all checks on observation rows (any order, several snapshots).

    Pair checks run on every consecutive pair; loops on each track; clusters on
    the newest snapshot only. Duplicate (icao, kind, ts) events are dropped.
    """
    if not cfg.enabled:
        return []
    rows = list(rows)
    tracks = _group_tracks(rows)
    events: list[dict[str, Any]] = []
    for track in tracks.values():
        # collapse identical timestamps (same snapshot seen twice)
        dedup: list[dict[str, Any]] = []
        for r in track:
            if dedup and dedup[-1]["ts"] == r["ts"]:
                dedup[-1] = r
            else:
                dedup.append(r)
        for prev, cur in zip(dedup, dedup[1:]):
            ev = check_pair(prev, cur, cfg, nic_threshold=nic_threshold)
            if ev:
                events.append(ev)
        loop = detect_loop(dedup, cfg)
        if loop:
            events.append(loop)
    if rows:
        newest = max(r["ts"] for r in rows if r.get("ts"))
        events.extend(detect_clusters([r for r in rows if r.get("ts") == newest and not r.get("excluded_reason")], cfg))
    seen: set[tuple[str, str, str]] = set()
    out = []
    for ev in events:
        key = (ev["icao"], ev["kind"], ev["ts"])
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out


def summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    by_kind: dict[str, int] = defaultdict(int)
    for e in events:
        by_kind[e["kind"]] += 1
    return {
        "n_events": len(events),
        "n_aircraft": len({e["icao"] for e in events}),
        "by_kind": dict(by_kind),
        "labels": SPOOF_LABELS,
    }


