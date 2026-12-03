"""Vessel spoofing detection (F1): implausible AIS jumps, on-land positions,
circle/loop tracks and same-spot clusters.

Thresholds are ship-scale (not aircraft). Events are tips that something in
the AIS track is physically implausible — not proof of a spoofed transponder.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from storningsverket.config import VesselSpoofConfig
from storningsverket.geo import bearing_deg, haversine_m
from storningsverket.spoof.detect import KM_PER_S_TO_KT, _epoch
from storningsverket.spoof.landmask import in_water, on_land
from storningsverket.spoof.ports import STATIONARY_NAV_STAT, is_ship_mmsi, port_at

VESSEL_SPOOF_LABELS = {
    "jump": "Positionshopp (AIS)",
    "speed": "Omöjlig fart (AIS)",
    "land": "Position på land (AIS)",
    "loop": "Cirkelmönster (AIS)",
    "cluster": "Gemensam falsk position (AIS)",
}

VESSEL_SPOOF_PRIORITY = {
    "cluster": "P2",
    "land": "P2",
    "jump": "P2",
    "speed": "P2",
    "loop": "P3",
}


def _event(kind: str, cur: dict[str, Any], *, prev: dict[str, Any] | None = None, value: float | None = None, detail: str) -> dict[str, Any]:
    mmsi = str(cur.get("mmsi") or cur.get("icao") or "")
    return {
        "ts": cur["ts"],
        "icao": mmsi,  # spoof_events unique key; MMSI does not collide with ICAO hex
        "mmsi": mmsi,
        "flight": (cur.get("name") or cur.get("flight") or None),
        "kind": kind,
        "priority": VESSEL_SPOOF_PRIORITY[kind],
        "label": VESSEL_SPOOF_LABELS[kind],
        "lat": cur.get("lat"),
        "lon": cur.get("lon"),
        "prev_lat": prev.get("lat") if prev else None,
        "prev_lon": prev.get("lon") if prev else None,
        "nic": None,
        "value": round(float(value), 1) if value is not None else None,
        "detail": detail,
        "target_kind": "vessel",
        "alert_class": "spoofing",
    }


def check_land(cur: dict[str, Any], cfg: VesselSpoofConfig) -> dict[str, Any] | None:
    lat, lon = cur.get("lat"), cur.get("lon")
    if lat is None or lon is None:
        return None
    if not on_land(float(lat), float(lon), fringe_km=cfg.land_fringe_km):
        return None
    name = (cur.get("name") or cur.get("mmsi") or "").strip()
    return _event(
        "land", cur,
        detail=f"{name or 'Fartyg'} rapporterar position på land ({float(lat):.3f}°, {float(lon):.3f}°). Typiskt för spoofad AIS.",
    )


def _pos_t(r: dict[str, Any]) -> float:
    return _epoch(r.get("pos_ts") or r["ts"])


def check_pair(prev: dict[str, Any], cur: dict[str, Any], cfg: VesselSpoofConfig) -> dict[str, Any] | None:
    dt = _pos_t(cur) - _pos_t(prev)
    if dt <= 0:
        return None
    d_km = haversine_m(prev["lat"], prev["lon"], cur["lat"], cur["lon"]) / 1000.0
    implied_kt = (d_km / dt) * KM_PER_S_TO_KT
    if d_km >= cfg.jump_km and dt <= cfg.jump_max_dt_s and implied_kt > cfg.max_speed_kt:
        return _event(
            "jump", cur, prev=prev, value=d_km,
            detail=f"Hopp {d_km:.1f} km på {dt:.0f} s (≈{implied_kt:.0f} kt) — orimligt för ett fartyg.",
        )
    if dt >= max(cfg.min_dt_s, 30.0) and d_km >= 3.0 and implied_kt > cfg.max_speed_kt:
        return _event(
            "speed", cur, prev=prev, value=implied_kt,
            detail=f"Beräknad fart {implied_kt:.0f} kt över {d_km:.1f} km / {dt:.0f} s.",
        )
    sog = cur.get("sog")
    if sog is None:
        sog = cur.get("gs")
    psog = prev.get("sog") if prev.get("sog") is not None else prev.get("gs")
    # 102.3 kt = "not available"; a single odd SOG is a common transponder glitch, so
    # only flag when two consecutive reports agree on an impossible speed.
    if (
        sog is not None and psog is not None
        and cfg.max_speed_kt < float(sog) < 102.2 and cfg.max_speed_kt < float(psog) < 102.2
    ):
        return _event("speed", cur, prev=prev, value=float(sog), detail=f"Rapporterad SOG {float(sog):.0f} kt i två rapporter i rad.")
    return None


def detect_loop(track: list[dict[str, Any]], cfg: VesselSpoofConfig) -> dict[str, Any] | None:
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
        if haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]) < 80.0:
            continue
        bearings.append(bearing_deg(a["lat"], a["lon"], b["lat"], b["lon"]))
    if len(bearings) < cfg.loop_min_points - 1:
        return None
    total = 0.0
    for b0, b1 in zip(bearings, bearings[1:]):
        total += (b1 - b0 + 540.0) % 360.0 - 180.0
    if abs(total) < cfg.loop_turn_deg:
        return None
    ev = _event(
        "loop", pts[-1], value=abs(total),
        detail=(
            f"Spåret har vridit {abs(total):.0f}° inom {r_max:.1f} km. "
            "Kan vara spoofat cirkelmönster — eller en normal sväng vid kaj/ankare."
        ),
    )
    ev["lat"], ev["lon"] = clat, clon
    return ev


def _stationary(r: dict[str, Any]) -> bool:
    try:
        return r.get("nav_stat") is not None and int(r["nav_stat"]) in STATIONARY_NAV_STAT
    except (TypeError, ValueError):
        return False


def _is_moving(r: dict[str, Any], cfg: VesselSpoofConfig) -> bool:
    sog = r.get("sog")
    if sog is None:
        return False
    try:
        if float(sog) < cfg.cluster_min_sog_kt or float(sog) >= 102.2:  # 102.3 = not available
            return False
    except (TypeError, ValueError):
        return False
    try:
        if r.get("nav_stat") is not None and int(r["nav_stat"]) in STATIONARY_NAV_STAT:
            return False
    except (TypeError, ValueError):
        pass
    return True


def detect_clusters(snapshot: list[dict[str, Any]], cfg: VesselSpoofConfig) -> list[dict[str, Any]]:
    """Several *different* ships under way reporting the same open-water spot.

    Only ordinary ship MMSIs, moving (SOG ≥ cluster_min_sog_kt, not moored/at
    anchor), outside ports/anchorages and on water count. All members must lie
    within ``cluster_km`` of the cluster centre. One event per cluster, keyed on
    a ~1 km grid so repeated runs do not re-alarm.
    """
    latest: dict[str, dict[str, Any]] = {}
    for r in snapshot:
        mid = str(r.get("mmsi") or r.get("icao") or "")
        if r.get("lat") is None or r.get("lon") is None or not is_ship_mmsi(mid):
            continue
        if mid not in latest or r["ts"] > latest[mid]["ts"]:
            latest[mid] = r
    cand = []
    for mid, r in latest.items():
        if not _is_moving(r, cfg):
            continue
        lat, lon = float(r["lat"]), float(r["lon"])
        if cfg.ignore_ports and port_at(lat, lon, margin_km=1.0):
            continue
        cand.append((mid, r))
    used: set[str] = set()
    events: list[dict[str, Any]] = []
    radius_m = cfg.cluster_km * 1000.0
    for mid, seed in cand:
        if mid in used:
            continue
        group = [(m, r) for m, r in cand if m not in used and haversine_m(seed["lat"], seed["lon"], r["lat"], r["lon"]) <= radius_m]
        ids = {m for m, _ in group}
        if len(ids) < cfg.cluster_min:
            continue
        clat = sum(r["lat"] for _, r in group) / len(group)
        clon = sum(r["lon"] for _, r in group) / len(group)
        if any(haversine_m(clat, clon, r["lat"], r["lon"]) > radius_m for _, r in group):
            continue
        names = {(r.get("name") or "").strip().upper() for _, r in group if (r.get("name") or "").strip()}
        if len(names) == 1 and len(group) > 1:
            # Same name on several MMSIs is a duplicate transponder, not a shared fake spot.
            continue
        used.update(ids)
        newest = max((r for _, r in group), key=lambda r: r["ts"])
        key = f"KLUSTER-{round(clat, 2):.2f}-{round(clon, 2):.2f}"
        id_list = sorted(ids)
        ev = _event(
            "cluster", newest, value=float(len(ids)),
            detail=(
                f"{len(ids)} olika fartyg under gång rapporterar samma position inom {radius_m:.0f} m "
                f"utanför hamn ({clat:.4f}°, {clon:.4f}°): "
                + ", ".join(id_list[:6]) + ("…" if len(id_list) > 6 else "")
                + ". Tips, inte bekräftat."
            ),
        )
        ev["icao"] = key
        ev["mmsi"] = ",".join(id_list)
        ev["flight"] = f"{len(ids)} fartyg"
        ev["lat"], ev["lon"] = clat, clon
        ev["priority"] = cfg.cluster_priority or "P2"
        events.append(ev)
    return events


def _group_tracks(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    tracks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r.get("lat") is None or r.get("lon") is None:
            continue
        mid = str(r.get("mmsi") or r.get("icao") or "")
        if not mid:
            continue
        tracks[mid].append(r)
    for t in tracks.values():
        t.sort(key=lambda r: r["ts"])
    return tracks


def _water_by_traffic(rows: list[dict[str, Any]], cfg: VesselSpoofConfig) -> dict[tuple[int, int], set[str]]:
    """Grid (~1.5 km) of distinct moving ships seen per cell: real traffic marks navigable water.

    The coastline model is coarse in archipelagos, fjords, rivers and lakes; when two or
    more different ships move through the same spot it is water, whatever the mask says.
    """
    cells: dict[tuple[int, int], set[str]] = defaultdict(set)
    for r in rows:
        if r.get("lat") is None or r.get("lon") is None or not _is_moving(r, cfg):
            continue
        cells[(int(float(r["lat"]) / 0.0135), int(float(r["lon"]) / 0.027))].add(str(r.get("mmsi") or r.get("icao")))
    return cells


def _traffic_water(cells: dict[tuple[int, int], set[str]], r: dict[str, Any], me: str) -> bool:
    ci, cj = int(float(r["lat"]) / 0.0135), int(float(r["lon"]) / 0.027)
    others: set[str] = set()
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            others |= cells.get((ci + di, cj + dj), set())
    others.discard(me)
    return len(others) >= 1


def detect_vessel_spoofing(rows: Iterable[dict[str, Any]], cfg: VesselSpoofConfig | None = None) -> list[dict[str, Any]]:
    """Run land / jump / speed / loop / cluster checks on AIS observation rows."""
    cfg = cfg or VesselSpoofConfig()
    if not cfg.enabled:
        return []
    rows = [r for r in rows if is_ship_mmsi(r.get("mmsi") or r.get("icao"))]
    tracks = _group_tracks(rows)
    water_cells = _water_by_traffic(rows, cfg)
    events: list[dict[str, Any]] = []
    for track in tracks.values():
        dedup: list[dict[str, Any]] = []
        for r in track:
            if dedup and dedup[-1]["ts"] == r["ts"]:
                dedup[-1] = r
            elif dedup and (dedup[-1]["lat"], dedup[-1]["lon"]) == (r["lat"], r["lon"]):
                continue  # same (stale) position re-sent: keep the first time it was seen
            elif dedup and r.get("pos_ts") and dedup[-1].get("pos_ts") and r["pos_ts"] <= dedup[-1]["pos_ts"]:
                continue  # older report arriving late from another feed
            else:
                dedup.append(r)
        # land: flag the newest inland report (don't spam every point)
        land_hits = [
            check_land(r, cfg) for r in dedup
            if not (cfg.ignore_ports and port_at(float(r["lat"]), float(r["lon"]), margin_km=1.0))
            and not _stationary(r)
        ]
        land_hits = [e for e in land_hits if e]
        me = str(dedup[0].get("mmsi") or dedup[0].get("icao")) if dedup else ""
        # Ships that pass where other ships also move are in water (coarse coastline).
        land_hits = [e for e in land_hits if not _traffic_water(water_cells, e, me)]
        # A ship whose whole track lies "inland" sails a lake/river/archipelago the coarse
        # model lacks; spoofing shows as a sea track that moves onto land.
        pair_events = [ev for ev in (check_pair(p, c, cfg) for p, c in zip(dedup, dedup[1:])) if ev]
        jumped = any(ev["kind"] == "jump" for ev in pair_events)
        if land_hits and not jumped and not any(in_water(float(r["lat"]), float(r["lon"]), fringe_km=0.0) for r in dedup):
            land_hits = []
        # Persistence: at least two inland reports, or one right after a jump from sea
        # (a single glitch near the coast is not spoofing).
        if land_hits and (len(land_hits) >= cfg.land_min_reports or jumped):
            events.append(land_hits[-1])
        if jumped:  # one alarm per ship: the jump explains the impossible speed
            pair_events = [ev for ev in pair_events if ev["kind"] != "speed"][-1:]
        else:
            pair_events = pair_events[-1:]
        events.extend(pair_events)
        loop = detect_loop(dedup, cfg)
        if loop and cfg.ignore_ports and port_at(float(loop["lat"]), float(loop["lon"]), margin_km=1.0):
            loop = None
        if loop:
            events.append(loop)
    if rows:
        newest = max(r["ts"] for r in rows if r.get("ts"))
        cutoff = _epoch(newest) - cfg.cluster_window_s
        events.extend(detect_clusters([r for r in rows if r.get("ts") and _epoch(r["ts"]) >= cutoff], cfg))
    seen: set[tuple[str, str, str]] = set()
    out = []
    for ev in events:
        key = (ev["icao"], ev["kind"], ev["ts"])
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out
