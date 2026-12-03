"""X3: moving / ship-borne jammer — time-windowed localisation tracks.

A peak is estimated in each time window. The track can be compared with own
AIS gaps (vessels that go dark). Optional links to free Sentinel-1/2 browsers
are attached for the same place and day — just links, nothing is downloaded.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from storningsverket.geo import haversine_m
from storningsverket.localize.horizon import first_unique_nic16, localize_horizon, schaefer_crossings
from storningsverket.localize.pairwise import pairwise_intersections
from storningsverket.localize.quality import geometry_quality

WINDOW_MIN = 20.0
STEP_MIN = 10.0


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sentinel_links(lat: float, lon: float, day: str) -> list[dict[str, str]]:
    """Optional free Copernicus / EO Browser links for the cell and day."""
    return [
        {
            "label": "Sentinel-1 (Copernicus Browser)",
            "url": (
                "https://browser.dataspace.copernicus.eu/"
                f"?zoom=9&lat={lat:.3f}&lng={lon:.3f}"
                f"&fromTime={day}T00:00:00.000Z&toTime={day}T23:59:59.999Z"
                "&datasetId=S1_SAR_IW_GRDH"
            ),
        },
        {
            "label": "Sentinel-2 (EO Browser)",
            "url": (
                "https://apps.sentinel-hub.com/eo-browser/"
                f"?zoom=10&lat={lat:.4f}&lng={lon:.4f}&fromTime={day}&toTime={day}"
            ),
        },
    ]


def windowed_track(
    observations: list[dict[str, Any]],
    *,
    center_lat: float,
    center_lon: float,
    h_tx_m: float = 10.0,
    window_min: float = WINDOW_MIN,
    step_min: float = STEP_MIN,
) -> dict[str, Any]:
    """Run horizon + pairwise in sliding windows and return a track of peaks."""
    rows = [r for r in observations if r.get("ts") and r.get("lat") is not None]
    if not rows:
        return {"track": [], "windows": 0, "note": "Inga observationer."}
    rows = sorted(rows, key=lambda r: r["ts"])
    t0, t1 = _parse(rows[0]["ts"]), _parse(rows[-1]["ts"])
    track: list[dict[str, Any]] = []
    t = t0
    win = timedelta(minutes=window_min)
    step = timedelta(minutes=step_min)
    n_win = 0
    while t <= t1:
        t_end = t + win
        chunk = [r for r in rows if t <= _parse(r["ts"]) < t_end]
        n_win += 1
        if len(chunk) >= 3:
            crossings = schaefer_crossings(chunk) or first_unique_nic16(chunk)
            q = geometry_quality(chunk, crossings=crossings, now=t)
            horizon = localize_horizon(crossings, center_lat=center_lat, center_lon=center_lon, h_tx_m=h_tx_m) if len(crossings) >= 3 else None
            pair = pairwise_intersections(crossings, h_tx_m=h_tx_m, origin_lat=center_lat, origin_lon=center_lon)
            peak = None
            method = None
            if pair.get("peak"):
                peak = pair["peak"]
                method = "pairwise_horizon"
            elif horizon:
                peak = {"lat": horizon["lat"], "lon": horizon["lon"], "rms_km": horizon.get("rms_km")}
                method = "radio_horizon"
            if peak:
                day = _iso(t)[:10]
                track.append({
                    "ts": _iso(t),
                    "ts_end": _iso(t_end),
                    "lat": peak["lat"],
                    "lon": peak["lon"],
                    "method": method,
                    "quality": q["level"],
                    "n_aircraft": q["n_aircraft"],
                    "sentinel": sentinel_links(peak["lat"], peak["lon"], day),
                })
        t += step
    moving = False
    if len(track) >= 2:
        span = haversine_m(track[0]["lat"], track[0]["lon"], track[-1]["lat"], track[-1]["lon"]) / 1000.0
        moving = span >= 15.0
    return {
        "track": track,
        "windows": n_win,
        "moving": moving,
        "note": (
            "Tidsluckade lägen för en möjlig rörlig / fartygsburen störsändare. "
            "Sentinel-länkar är frivilliga, inget bildmaterial hämtas."
        ) if track else "Inget spår i luckorna.",
    }


def ais_gaps(
    rows: list[dict[str, Any]],
    *,
    gap_min: float = 15.0,
    near_lat: float | None = None,
    near_lon: float | None = None,
    near_km: float = 80.0,
) -> list[dict[str, Any]]:
    """Vessels that had a regular AIS track and then went dark (no fix ≥ gap_min)."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("mmsi") is None or r.get("lat") is None or r.get("ts") is None:
            continue
        by.setdefault(str(r["mmsi"]), []).append(r)
    out: list[dict[str, Any]] = []
    gap = timedelta(minutes=gap_min)
    for mmsi, track in by.items():
        track = sorted(track, key=lambda r: r["ts"])
        for a, b in zip(track, track[1:]):
            dt = _parse(b["ts"]) - _parse(a["ts"])
            if dt < gap:
                continue
            if near_lat is not None and near_lon is not None:
                d0 = haversine_m(near_lat, near_lon, a["lat"], a["lon"]) / 1000.0
                if d0 > near_km:
                    continue
            out.append({
                "mmsi": mmsi,
                "name": a.get("name"),
                "last_ts": a["ts"],
                "next_ts": b["ts"],
                "gap_minutes": round(dt.total_seconds() / 60.0, 1),
                "lat": a["lat"],
                "lon": a["lon"],
                "note": "AIS-lucka — fartyget tystnade tillfälligt. Tips, inte faktum.",
            })
        # trailing gap is not known without a 'now'; skip
    out.sort(key=lambda g: -g["gap_minutes"])
    return out


def correlate_track_with_gaps(track: list[dict[str, Any]], gaps: list[dict[str, Any]], *, km: float = 80.0) -> list[dict[str, Any]]:
    """Attach nearby AIS gaps to track points (time + area)."""
    out = []
    for pt in track:
        t0, t1 = _parse(pt["ts"]), _parse(pt.get("ts_end") or pt["ts"])
        related = []
        for g in gaps:
            try:
                gt = _parse(g["last_ts"])
            except (KeyError, ValueError):
                continue
            if gt < t0 - timedelta(hours=1) or gt > t1 + timedelta(hours=1):
                continue
            if haversine_m(pt["lat"], pt["lon"], g["lat"], g["lon"]) / 1000.0 > km:
                continue
            related.append(g)
        item = dict(pt)
        item["ais_gaps"] = related
        out.append(item)
    return out
