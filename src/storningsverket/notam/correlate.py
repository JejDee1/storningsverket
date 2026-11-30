"""Correlate GNSS-related NOTAMs with degraded H3 cells by time and distance."""

from __future__ import annotations

from typing import Any

from storningsverket.geo import haversine_m, h3_boundary_lonlat


def _cell_centre(h3_cell: str) -> tuple[float, float] | None:
    boundary = h3_boundary_lonlat(h3_cell)
    if not boundary:
        return None
    pts = boundary[:-1] if len(boundary) > 1 else boundary
    lat = sum(p[1] for p in pts) / len(pts)
    lon = sum(p[0] for p in pts) / len(pts)
    return lat, lon


def _overlap(start: str | None, end: str | None, bucket: str) -> bool:
    if not start and not end:
        return True
    if start and bucket < start:
        return False
    if end and bucket > end:
        return False
    return True


def correlate(notams: list[dict[str, Any]], hexes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return hex/NOTAM pairs that share a time window and, if both have positions, range."""
    hits: list[dict[str, Any]] = []
    relevant = [n for n in notams if n.get("gnss_related")]
    for hx in hexes:
        if hx.get("band") not in {"red", "yellow"}:
            continue
        centre = _cell_centre(hx["h3_cell"]) if hx.get("h3_cell") else None
        for n in relevant:
            if not _overlap(n.get("start"), n.get("end"), hx.get("bucket_start") or ""):
                continue
            dist_km = None
            if centre and n.get("lat") is not None and n.get("lon") is not None:
                dist_km = haversine_m(centre[0], centre[1], float(n["lat"]), float(n["lon"])) / 1000.0
                radius_km = float(n["radius_nm"] or 50) * 1.852
                if dist_km > radius_km + 30:  # 30 km slack for cell size
                    continue
            hits.append(
                {
                    "notam_id": n["notam_id"],
                    "h3_cell": hx["h3_cell"],
                    "band": hx["band"],
                    "bucket_start": hx.get("bucket_start"),
                    "distance_km": None if dist_km is None else round(dist_km, 1),
                    "location": n.get("location"),
                }
            )
    return hits
