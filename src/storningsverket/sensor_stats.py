"""Per-sensor statistics approved for v0.4.0: S1 coverage, S2 vs network, S4 range-drop alarm."""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from storningsverket.config import Settings
from storningsverket.geo import bearing_deg, haversine_m

BINS = 36  # 10°
RANGE_DROP_THRESHOLD = 0.40  # current max range below 60 % of baseline
RANGE_DROP_MIN_SAMPLES = 8
BASELINE_HOURS = 6.0
CURRENT_MINUTES = 15.0


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _sensor_pos(settings: Settings, sensor: Any) -> tuple[float, float]:
    if getattr(sensor, "position", "hem") == "egen" and sensor.lat is not None and sensor.lon is not None:
        return float(sensor.lat), float(sensor.lon)
    return float(settings.home.lat), float(settings.home.lon)


def _source_match_sql() -> str:
    # stored as "egen:beast@id", "egen:beast@id+adsb.fi", or "adsb.fi+egen:beast@id"
    return "(source = ? OR source LIKE ? OR source LIKE ? OR source LIKE ?)"


def _source_params(tag: str) -> tuple[str, ...]:
    return (tag, tag + "+%", "%+" + tag, "%+" + tag + "+%")


def source_tag_for(sensor: Any) -> str:
    kind = getattr(sensor, "kind", "") or ""
    sid = getattr(sensor, "id", "") or ""
    typ = {"tcp": "nmea-tcp", "udp": "nmea-udp"}.get(kind, kind)
    return f"egen:{typ}@{sid}" if sid else f"egen:{typ}"


def _hits(
    conn: sqlite3.Connection,
    tag: str,
    start: str,
    end: str,
    slat: float,
    slon: float,
    *,
    family: str = "adsb",
) -> list[dict[str, Any]]:
    if family == "ais":
        rows = conn.execute(
            f"""SELECT ts, mmsi AS ident, lat, lon, source FROM ais_observations
                 WHERE ts >= ? AND ts < ? AND lat IS NOT NULL AND lon IS NOT NULL
                   AND {_source_match_sql()}""",
            (start, end, *_source_params(tag)),
        )
    else:
        rows = conn.execute(
            f"""SELECT ts, icao AS ident, lat, lon, source, nic, degraded
                  FROM observations
                 WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL
                   AND lat IS NOT NULL AND lon IS NOT NULL
                   AND {_source_match_sql()}""",
            (start, end, *_source_params(tag)),
        )
    out = []
    for r in rows:
        lat, lon = float(r["lat"]), float(r["lon"])
        out.append({
            "ts": r["ts"], "ident": r["ident"], "lat": lat, "lon": lon,
            "source": r["source"],
            "nic": r["nic"] if "nic" in r.keys() else None,
            "degraded": r["degraded"] if "degraded" in r.keys() else 0,
            "range_km": haversine_m(slat, slon, lat, lon) / 1000.0,
            "bearing": bearing_deg(slat, slon, lat, lon),
        })
    return out


def polar_envelope(hits: list[dict[str, Any]], slat: float, slon: float, *, bins: int = BINS) -> dict[str, Any]:
    """Max range per bearing bin and a closed polygon (S1)."""
    maxima = [0.0] * bins
    counts = [0] * bins
    for h in hits:
        i = int(h["bearing"] // (360.0 / bins)) % bins
        maxima[i] = max(maxima[i], h["range_km"])
        counts[i] += 1
    # interpolate empty bins from neighbours so the outline is a ring, not spikes to zero
    filled = list(maxima)
    known = [i for i, v in enumerate(maxima) if v > 0]
    if known:
        for i in range(bins):
            if filled[i] > 0:
                continue
            # nearest known on each side
            lo = max((k for k in known if k < i), default=None)
            hi = min((k for k in known if k > i), default=None)
            if lo is None:
                lo = known[-1] - bins
            if hi is None:
                hi = known[0] + bins
            span = hi - lo
            if span:
                filled[i] = maxima[lo % bins] + (maxima[hi % bins] - maxima[lo % bins]) * ((i - lo) / span)
    ring = []
    for i, rkm in enumerate(filled):
        if rkm <= 0:
            continue
        brg = (i + 0.5) * (360.0 / bins)
        # dest from slat/slon
        lat1 = math.radians(slat)
        d = rkm / 6371.0
        br = math.radians(brg)
        lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(br))
        lon2 = math.radians(slon) + math.atan2(math.sin(br) * math.sin(d) * math.cos(lat1), math.cos(d) - math.sin(lat1) * math.sin(lat2))
        ring.append([math.degrees(lon2), math.degrees(lat2)])
    if ring:
        ring.append(ring[0])
    max_range = max(maxima) if maxima else 0.0
    return {
        "bins": bins,
        "max_range_km": round(max_range, 1),
        "max_per_bin_km": [round(x, 1) for x in maxima],
        "counts": counts,
        "polygon": [ring] if len(ring) >= 4 else [],
    }


def coverage_geojson(sensor: Any, envelope: dict[str, Any], hits: list[dict[str, Any]], slat: float, slon: float) -> dict[str, Any]:
    feats = []
    if envelope["polygon"]:
        feats.append({
            "type": "Feature",
            "properties": {"kind": "envelope", "sensor_id": sensor.id, "name": sensor.name, "max_range_km": envelope["max_range_km"]},
            "geometry": {"type": "Polygon", "coordinates": envelope["polygon"]},
        })
    # recent unique target positions (downsample to 400)
    step = max(1, len(hits) // 400)
    for h in hits[::step]:
        feats.append({
            "type": "Feature",
            "properties": {"kind": "hit", "sensor_id": sensor.id, "ident": h["ident"], "range_km": round(h["range_km"], 1)},
            "geometry": {"type": "Point", "coordinates": [h["lon"], h["lat"]]},
        })
    feats.append({
        "type": "Feature",
        "properties": {"kind": "site", "sensor_id": sensor.id, "name": sensor.name},
        "geometry": {"type": "Point", "coordinates": [slon, slat]},
    })
    return {"type": "FeatureCollection", "features": feats}


def _p90(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(math.ceil(0.9 * len(s)) - 1))]


def range_drop(
    current: list[dict[str, Any]],
    baseline: list[dict[str, Any]],
    *,
    threshold: float = RANGE_DROP_THRESHOLD,
    min_samples: int = RANGE_DROP_MIN_SAMPLES,
) -> dict[str, Any]:
    """S4: current p90 range vs 6 h baseline. Alarm when it drops by ``threshold`` or more."""
    cur_r = [h["range_km"] for h in current]
    base_r = [h["range_km"] for h in baseline]
    cur = _p90(cur_r)
    base = _p90(base_r)
    ratio = (cur / base) if base > 1.0 else None
    alarm = (
        ratio is not None
        and len(cur_r) >= min_samples
        and len(base_r) >= min_samples
        and ratio <= (1.0 - threshold)
    )
    return {
        "current_p90_km": round(cur, 1),
        "baseline_p90_km": round(base, 1),
        "ratio": None if ratio is None else round(ratio, 3),
        "threshold": threshold,
        "n_current": len(cur_r),
        "n_baseline": len(base_r),
        "alarm": alarm,
    }


def compare_network(conn: sqlite3.Connection, tag: str, start: str, end: str) -> dict[str, Any]:
    """S2: first-seen by this sensor vs adsb.fi / network, and targets only this sensor sees."""
    rows = list(conn.execute(
        """SELECT icao, ts, source FROM observations
            WHERE ts >= ? AND ts < ? AND excluded_reason IS NULL AND icao IS NOT NULL
            ORDER BY ts""",
        (start, end),
    ))
    first: dict[str, tuple[str, str]] = {}  # icao -> (ts, source)
    seen_sensor: set[str] = set()
    seen_net: set[str] = set()
    for r in rows:
        icao, src = r["icao"], str(r["source"] or "")
        mine = tag in src
        net = ("adsb.fi" in src) or ("airplanes.live" in src) or ("adsb.lol" in src) or (
            src and "egen:" not in src
        )
        # a merged "egen@id+adsb.fi" counts as both
        if mine:
            seen_sensor.add(icao)
        if net or (adsb_in := "adsb.fi" in src):
            seen_net.add(icao)
        if icao not in first:
            first[icao] = (r["ts"], "sensor" if mine and not (net or "adsb.fi" in src) else "network" if (net or "adsb.fi" in src) and not mine else ("sensor" if mine else "network"))
        # if both in the first snapshot, prefer whoever is listed first? treat as tie -> network unless only sensor
    first_sensor = {i for i, (_, who) in first.items() if who == "sensor" and i in seen_sensor}
    only_sensor = seen_sensor - seen_net
    only_net = seen_net - seen_sensor
    both = seen_sensor & seen_net
    return {
        "n_sensor": len(seen_sensor),
        "n_network": len(seen_net),
        "n_both": len(both),
        "n_only_sensor": len(only_sensor),
        "n_only_network": len(only_net),
        "n_first_sensor": len(first_sensor),
        "only_sensor": sorted(only_sensor)[:80],
        "first_sensor": sorted(first_sensor)[:80],
        "share_only_sensor": round(len(only_sensor) / len(seen_sensor), 3) if seen_sensor else 0.0,
    }


def _live_rates(settings: Settings, sensor: Any) -> dict[str, Any]:
    try:
        from storningsverket.receivers.manager import get_manager
        mgr = get_manager()
        if mgr is None:
            return {}
        for inp in getattr(mgr, "inputs", lambda: [])() if callable(getattr(mgr, "inputs", None)) else getattr(mgr, "receivers", []):
            pass
        # Receivers.status list
        st = mgr.status() if hasattr(mgr, "status") else {}
        items = st.get("sensors", st) if isinstance(st, dict) else st
        if isinstance(items, list):
            for s in items:
                if str(s.get("id") or "") == str(sensor.id):
                    msgs = s.get("messages") or 0
                    age = s.get("last_msg_age_s")
                    up = None
                    return {
                        "msgs": msgs,
                        "msgs_per_s": s.get("msgs_per_s"),
                        "targets_now": s.get("targets"),
                        "last_msg_age_s": age,
                        "uptime_s": s.get("uptime_s"),
                        "connected": s.get("connected"),
                        "receiving": s.get("receiving"),
                        "error": s.get("error"),
                    }
    except Exception:
        pass
    return {}


def stats_for_sensor(
    conn: sqlite3.Connection,
    settings: Settings,
    sensor: Any,
    *,
    now: datetime | None = None,
    hours: float = 1.0,
    hours24: float = 24.0,
) -> dict[str, Any]:
    now = now or _now()
    slat, slon = _sensor_pos(settings, sensor)
    tag = source_tag_for(sensor)
    start_h = _iso(now - timedelta(hours=hours))
    start_d = _iso(now - timedelta(hours=hours24))
    end = _iso(now)
    family = getattr(sensor, "family", "") or "adsb"
    hits_h = _hits(conn, tag, start_h, end, slat, slon, family=family)
    hits_d = _hits(conn, tag, start_d, end, slat, slon, family=family)
    env = polar_envelope(hits_h, slat, slon)
    unique_h = {h["ident"] for h in hits_h}
    unique_d = {h["ident"] for h in hits_d}
    low_nic = sum(1 for h in hits_h if (h.get("nic") is not None and int(h["nic"]) < 7) or h.get("degraded"))
    cmp = compare_network(conn, tag, start_h, end) if family != "ais" else {
        "n_sensor": len(unique_h), "n_only_sensor": None, "n_first_sensor": None,
    }
    current = [h for h in hits_h if h["ts"] >= _iso(now - timedelta(minutes=CURRENT_MINUTES))]
    baseline = [h for h in hits_d if h["ts"] < _iso(now - timedelta(minutes=CURRENT_MINUTES)) and h["ts"] >= _iso(now - timedelta(hours=BASELINE_HOURS))]
    drop = range_drop(current, baseline)
    last = max((h["ts"] for h in hits_h), default=None)
    live = _live_rates(settings, sensor)
    return {
        "id": sensor.id,
        "name": sensor.name or sensor.id,
        "kind": sensor.kind,
        "family": family,
        "source_tag": tag,
        "position": {"lat": slat, "lon": slon, "follows_home": getattr(sensor, "position", "hem") != "egen"},
        "n_targets_hour": len(unique_h),
        "n_targets_24h": len(unique_d),
        "n_only_this_sensor": cmp.get("n_only_sensor"),
        "share_only_this_sensor": cmp.get("share_only_sensor"),
        "n_first_sensor": cmp.get("n_first_sensor"),
        "n_low_nic": low_nic,
        "max_range_km": env["max_range_km"],
        "last_message": last,
        "live": live,
        "polar": env,
        "compare": cmp,
        "range_drop": drop,
        "coverage": coverage_geojson(sensor, env, hits_h, slat, slon),
    }


def all_sensor_stats(conn: sqlite3.Connection, settings: Settings, **kw: Any) -> list[dict[str, Any]]:
    return [stats_for_sensor(conn, settings, s, **kw) for s in (settings.sensors or []) if getattr(s, "kind", "av") != "av"]


def range_drop_alerts(conn: sqlite3.Connection, settings: Settings, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """S4 alerts, same shape as other LARM entries."""
    alerts = []
    now = now or _now()
    for s in (settings.sensors or []):
        if getattr(s, "kind", "av") == "av":
            continue
        st = stats_for_sensor(conn, settings, s, now=now)
        drop = st["range_drop"]
        if not drop["alarm"]:
            continue
        slat, slon = st["position"]["lat"], st["position"]["lon"]
        alerts.append({
            "id": f"sensor-range-{s.id}-{now.strftime('%Y%m%d%H')}",
            "priority": "P2",
            "kind": "sensor_range",
            "alert_class": "störning",
            "title": f"Räckvidd sjönk plötsligt: {st['name']}",
            "detail": (
                f"Sensorns räckvidd (90-percentil) är {drop['current_p90_km']:.0f} km mot baslinjen "
                f"{drop['baseline_p90_km']:.0f} km ({drop['ratio']*100:.0f} % av normalt). "
                f"Kan vara lokal störning mot antennen. Tröskel {drop['threshold']*100:.0f} % fall, "
                f"{drop['n_current']} mätningar nu / {drop['n_baseline']} i baslinjen."
            ),
            "lat": slat,
            "lon": slon,
            "sensor_id": s.id,
            "range_km": 0.0,
            "bearing": None,
            "mgrs": None,
        })
    return alerts


def gnss_alerts(conn: Any, settings: Any, *, minutes: float = 30.0) -> list[dict[str, Any]]:
    """F6: own GNSS sensor events (fix loss, jamming indicator, C/N0 drop) as LARM entries."""
    from datetime import datetime, timedelta, timezone

    from storningsverket.db import gnss_events_since

    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        events = gnss_events_since(conn, since)
    except Exception:  # noqa: BLE001
        return []
    names = {s.id: (s.name or s.id) for s in getattr(settings, "sensors", [])}
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    ended: dict[tuple[str, str], str] = {}
    for ev in events:  # newest first
        sid = ev.get("sensor_id") or "gnss"
        k = ev["kind"]
        if k in ("fix_back", "jamming_end"):
            base = "fix_loss" if k == "fix_back" else "jamming"
            if (sid, base) not in latest:
                ended.setdefault((sid, base), ev["ts"])
            continue
        latest.setdefault((sid, k), ev)
    title = {"fix_loss": "Egen GNSS: fix förlorad", "jamming": "Egen GNSS: störindikator", "cno_drop": "Egen GNSS: C/N0 föll"}
    prio = {"fix_loss": "P1", "jamming": "P1", "cno_drop": "P2"}
    out = []
    for (sid, k), ev in latest.items():
        if k not in title:
            continue
        over = ended.get((sid, k))
        out.append({
            "id": f"gnss-{sid}-{k}-{ev['ts']}",
            "priority": "P2" if over and prio[k] == "P1" else prio[k],
            "kind": "gnss_sensor",
            "alert_class": "störning",
            "title": f"{title[k]} ({names.get(sid, sid)})" + (" – över" if over else ""),
            "detail": (ev.get("detail") or "") + (f" C/N0 {ev['mean_cno']} dB-Hz." if ev.get("mean_cno") is not None else "")
            + (f" jamInd {ev['jam_ind']}." if ev.get("jam_ind") is not None else "")
            + (f" Normalt igen {over[11:16]} UTC." if over else "")
            + " Sensorn står still på känd plats — används som horisontvillkor i lokaliseringen.",
            "lat": ev.get("lat"), "lon": ev.get("lon"),
            "sensor_id": sid, "range_km": 0.0, "bearing": None, "mgrs": None, "ts": ev["ts"],
            "sources": [f"egen:gnss@{sid}"],
        })
    return out
