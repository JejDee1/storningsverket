"""X1: third localization method — pairwise radio-horizon circle intersections.

Each horizon-crossing sample is a circle of radius equal to the 4/3-Earth radio
horizon at that aircraft's altitude. Intersections of a pair are counted in
10 km grid cells, but only when the crossing angle at the intersection is
between 25° and 165° (grazing/nearly concentric pairs are discarded). The
layer shows raw counts and the difference versus the grid mean. This is a
count surface, not a probability.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

from storningsverket.geo import bearing_deg, haversine_m
from storningsverket.localize.geometry import dest, radio_horizon_m

MIN_ANGLE = 25.0
MAX_ANGLE = 165.0
CELL_KM = 10.0
DEFAULT_H_TX_M = 10.0
DEFAULT_ALT_FT = 35000.0


def _radius_m(sample: dict[str, Any], h_tx_m: float) -> float:
    alt_ft = sample.get("alt_baro")
    if alt_ft is None:
        alt_ft = sample.get("alt_m") / 0.3048 if sample.get("alt_m") is not None else DEFAULT_ALT_FT
    h_rx = max(0.0, float(alt_ft) * 0.3048) if sample.get("alt_m") is None or "alt_baro" in sample else float(sample["alt_m"])
    if sample.get("alt_m") is not None and sample.get("alt_baro") is None:
        h_rx = max(0.0, float(sample["alt_m"]))
    else:
        alt_ft = sample.get("alt_baro")
        h_rx = max(0.0, float(alt_ft if alt_ft is not None else DEFAULT_ALT_FT) * 0.3048)
    if sample.get("radius_m") is not None:
        return float(sample["radius_m"])
    return radio_horizon_m(h_tx_m, h_rx)


def crossing_angle_deg(r1_m: float, r2_m: float, d_m: float) -> float | None:
    """Angle at an intersection point between the two radii (degrees)."""
    if r1_m <= 0 or r2_m <= 0 or d_m <= 0:
        return None
    if d_m > r1_m + r2_m or d_m < abs(r1_m - r2_m):
        return None
    cos_t = (r1_m * r1_m + r2_m * r2_m - d_m * d_m) / (2.0 * r1_m * r2_m)
    cos_t = max(-1.0, min(1.0, cos_t))
    return math.degrees(math.acos(cos_t))


def circle_intersections(
    lat1: float, lon1: float, r1_m: float,
    lat2: float, lon2: float, r2_m: float,
) -> list[tuple[float, float, float]]:
    """Return (lat, lon, crossing_angle_deg) for each intersection (0–2)."""
    d = haversine_m(lat1, lon1, lat2, lon2)
    ang = crossing_angle_deg(r1_m, r2_m, d)
    if ang is None:
        return []
    # Distance from centre 1 to the chord (line of intersections).
    a = (r1_m * r1_m - r2_m * r2_m + d * d) / (2.0 * d)
    h2 = r1_m * r1_m - a * a
    if h2 < 0 and h2 > -1.0:  # numeric slop on near-tangents
        h2 = 0.0
    if h2 < 0:
        return []
    h = math.sqrt(h2)
    br = bearing_deg(lat1, lon1, lat2, lon2)
    mid_lat, mid_lon = dest(lat1, lon1, br, a)
    if h < 1.0:  # metres: treat as a single tangent point
        return [(mid_lat, mid_lon, ang)]
    p1 = dest(mid_lat, mid_lon, br + 90.0, h)
    p2 = dest(mid_lat, mid_lon, br - 90.0, h)
    return [(p1[0], p1[1], ang), (p2[0], p2[1], ang)]


def _cell_index(lat: float, lon: float, origin_lat: float, origin_lon: float, cell_km: float) -> tuple[int, int]:
    north = haversine_m(origin_lat, origin_lon, lat, origin_lon) / 1000.0
    if lat < origin_lat:
        north = -north
    east = haversine_m(origin_lat, origin_lon, origin_lat, lon) / 1000.0
    if lon < origin_lon:
        east = -east
    return math.floor(east / cell_km), math.floor(north / cell_km)


def _cell_centre(ix: int, iy: int, origin_lat: float, origin_lon: float, cell_km: float) -> tuple[float, float]:
    east_m = (ix + 0.5) * cell_km * 1000.0
    north_m = (iy + 0.5) * cell_km * 1000.0
    lat, lon = dest(origin_lat, origin_lon, 0.0, north_m)
    return dest(lat, lon, 90.0, east_m)


def pairwise_intersections(
    samples: list[dict[str, Any]],
    *,
    h_tx_m: float = DEFAULT_H_TX_M,
    cell_km: float = CELL_KM,
    origin_lat: float | None = None,
    origin_lon: float | None = None,
    min_angle: float = MIN_ANGLE,
    max_angle: float = MAX_ANGLE,
) -> dict[str, Any]:
    """Count accepted pairwise intersections in ``cell_km`` grid cells."""
    usable = [
        s for s in samples
        if s.get("lat") is not None and s.get("lon") is not None
    ]
    if origin_lat is None and usable:
        origin_lat = sum(s["lat"] for s in usable) / len(usable)
        origin_lon = sum(s["lon"] for s in usable) / len(usable)
    origin_lat = float(origin_lat or 0.0)
    origin_lon = float(origin_lon or 0.0)
    radii = [_radius_m(s, h_tx_m) for s in usable]
    hits: list[tuple[float, float, float]] = []
    n_pairs = 0
    n_rejected_angle = 0
    for i in range(len(usable)):
        for j in range(i + 1, len(usable)):
            n_pairs += 1
            pts = circle_intersections(
                float(usable[i]["lat"]), float(usable[i]["lon"]), radii[i],
                float(usable[j]["lat"]), float(usable[j]["lon"]), radii[j],
            )
            for lat, lon, ang in pts:
                if ang < min_angle or ang > max_angle:
                    n_rejected_angle += 1
                    continue
                hits.append((lat, lon, ang))
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for lat, lon, _ang in hits:
        counts[_cell_index(lat, lon, origin_lat, origin_lon, cell_km)] += 1
    # Grid mean over the bounding box of hit cells (empty cells included).
    grid_mean = 0.0
    grid_std = 0.0
    cells_out: list[dict[str, Any]] = []
    if counts:
        ixs = [i for i, _ in counts]
        iys = [j for _, j in counts]
        n_grid = (max(ixs) - min(ixs) + 1) * (max(iys) - min(iys) + 1)
        grid_mean = (sum(counts.values()) / n_grid) if n_grid else 0.0
        var = 0.0
        if n_grid > 1:
            # empty cells contribute 0
            acc = sum((c - grid_mean) ** 2 for c in counts.values()) + (n_grid - len(counts)) * (grid_mean ** 2)
            var = acc / n_grid
        grid_std = math.sqrt(var)
        for (ix, iy), n in sorted(counts.items(), key=lambda kv: -kv[1]):
            lat, lon = _cell_centre(ix, iy, origin_lat, origin_lon, cell_km)
            vs = n - grid_mean
            z = (vs / grid_std) if grid_std > 1e-9 else 0.0
            cells_out.append({
                "ix": ix, "iy": iy,
                "lat": round(lat, 5), "lon": round(lon, 5),
                "count": n,
                "vs_mean": round(vs, 2),
                "z": round(z, 2),
            })
    peak = cells_out[0] if cells_out else None
    return {
        "method": "pairwise_horizon",
        "label": "Parvisa horisontskärningar",
        "cell_km": cell_km,
        "n_samples": len(usable),
        "n_pairs": n_pairs,
        "n_intersections": len(hits),
        "n_rejected_angle": n_rejected_angle,
        "angle_range": [min_angle, max_angle],
        "grid_mean": round(grid_mean, 3),
        "grid_std": round(grid_std, 3),
        "cells": cells_out,
        "peak": {"lat": peak["lat"], "lon": peak["lon"], "count": peak["count"], "vs_mean": peak["vs_mean"]} if peak else None,
        "note": (
            "Räknar skärningar mellan radiohorisontcirklar i rutor om "
            f"{cell_km:.0f} km. Endast skärningsvinklar {min_angle:.0f}–{max_angle:.0f}°. "
            "Visas som rå räkning och avvikelse från rutnätets medelvärde."
        ),
    }
