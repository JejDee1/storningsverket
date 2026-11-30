"""Geodesy helpers: distance, bearing, H3, compact MGRS (display-grade)."""

from __future__ import annotations

import math
from typing import Iterable

import h3

EARTH_RADIUS_M = 6371000.0
_MGRS_COL = "ABCDEFGHJKLMNPQRSTUVWXYZ"
_MGRS_ROW = "ABCDEFGHJKLMNPQRSTUV"
_UTM_BANDS = "CDEFGHJKLMNPQRSTUVWX"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    dlat = rlat2 - rlat1
    dlon = rlon2 - rlon1
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(rlat2)
    y = math.cos(rlat1) * math.sin(rlat2) - math.sin(rlat1) * math.cos(rlat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def destination_point(lat: float, lon: float, bearing_d: float, distance_m: float) -> tuple[float, float]:
    ang = distance_m / EARTH_RADIUS_M
    br = math.radians(bearing_d)
    rlat1 = math.radians(lat)
    rlon1 = math.radians(lon)
    rlat2 = math.asin(math.sin(rlat1) * math.cos(ang) + math.cos(rlat1) * math.sin(ang) * math.cos(br))
    rlon2 = rlon1 + math.atan2(
        math.sin(br) * math.sin(ang) * math.cos(rlat1),
        math.cos(ang) - math.sin(rlat1) * math.sin(rlat2),
    )
    return math.degrees(rlat2), ((math.degrees(rlon2) + 540) % 360) - 180


def ring_polygon(lat: float, lon: float, radius_m: float, steps: int = 64) -> list[list[float]]:
    coords = []
    for i in range(steps + 1):
        plat, plon = destination_point(lat, lon, (360.0 * i) / steps, radius_m)
        coords.append([plon, plat])
    return coords


def cell_to_h3(lat: float, lon: float, resolution: int) -> str:
    return h3.latlng_to_cell(lat, lon, resolution)


def h3_boundary_lonlat(cell: str) -> list[list[float]]:
    boundary = h3.cell_to_boundary(cell)
    ring = [[lng, lat] for lat, lng in boundary]
    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def _utm_zone(lon: float) -> int:
    return int((lon + 180) // 6) + 1


def _latlon_to_utm(lat: float, lon: float) -> tuple[int, str, float, float]:
    zone = _utm_zone(lon)
    band_idx = int(math.floor((lat + 80) / 8))
    band_idx = max(0, min(len(_UTM_BANDS) - 1, band_idx))
    band = _UTM_BANDS[band_idx]
    # WGS84 UTM (Krüger series, standard USGS formulas)
    a = 6378137.0
    f = 1 / 298.257223563
    k0 = 0.9996
    e = math.sqrt(f * (2 - f))
    e2 = e * e
    ep2 = e2 / (1 - e2)
    lat_r = math.radians(lat)
    lon_r = math.radians(lon)
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    n = a / math.sqrt(1 - e2 * math.sin(lat_r) ** 2)
    t = math.tan(lat_r)
    c = ep2 * math.cos(lat_r) ** 2
    a_val = math.cos(lat_r) * (lon_r - lon0)
    m = a * (
        (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * lat_r
        - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * lat_r)
        + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * lat_r)
        - (35 * e2**3 / 3072) * math.sin(6 * lat_r)
    )
    easting = (
        k0
        * n
        * (
            a_val
            + (1 - t**2 + c) * a_val**3 / 6
            + (5 - 18 * t**2 + t**4 + 72 * c - 58 * ep2) * a_val**5 / 120
        )
        + 500000.0
    )
    northing = k0 * (
        m
        + n
        * t
        * (
            a_val**2 / 2
            + (5 - t**2 + 9 * c + 4 * c**2) * a_val**4 / 24
            + (61 - 58 * t**2 + t**4 + 600 * c - 330 * ep2) * a_val**6 / 720
        )
    )
    if lat < 0:
        northing += 10000000.0
    return zone, band, easting, northing


def to_mgrs(lat: float, lon: float, precision: int = 5) -> str:
    """Encode WGS84 to MGRS. Precision 5 is 1 m; 4 is 10 m (typical display)."""
    if not math.isfinite(lat) or not math.isfinite(lon):
        return ""
    if abs(lat) > 84 or abs(lon) > 180:
        return ""
    zone, band, easting, northing = _latlon_to_utm(lat, lon)
    col_set = (zone - 1) % 3
    col_idx = int(easting // 100000) - 1
    col_letters = _MGRS_COL[col_set * 8 : col_set * 8 + 8]
    col = col_letters[max(0, min(len(col_letters) - 1, col_idx))]
    row_offset = 0 if zone % 2 else 5
    row_idx = (int(northing // 100000) + row_offset) % 20
    row = _MGRS_ROW[row_idx]
    e_m = int(easting) % 100000
    n_m = int(northing) % 100000
    precision = max(1, min(5, precision))
    width = precision
    div = 10 ** (5 - precision)
    return f"{zone}{band}{col}{row}{e_m // div:0{width}d}{n_m // div:0{width}d}"


def cells_from_points(points: Iterable[tuple[float, float]], resolution: int) -> list[str]:
    return [cell_to_h3(lat, lon, resolution) for lat, lon in points]
