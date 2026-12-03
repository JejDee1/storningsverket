"""Nearest named place for a lat/lon (bundled Scandinavian gazetteer, no network)."""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Any

from storningsverket.geo import bearing_deg, haversine_m

_DATA = Path(__file__).resolve().parent / "data" / "places.csv"
_COMPASS = ["N", "NO", "O", "SO", "S", "SV", "V", "NV"]


def compass(brg: float) -> str:
    return _COMPASS[int(((brg % 360) + 22.5) // 45) % 8]


@lru_cache(maxsize=1)
def _places() -> list[tuple[str, float, float, str]]:
    out: list[tuple[str, float, float, str]] = []
    seen: set[tuple[str, str]] = set()
    with _DATA.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["name"], row["country"])
            if key in seen:
                continue
            seen.add(key)
            out.append((row["name"], float(row["lat"]), float(row["lon"]), row["country"]))
    return out


def nearest_place(lat: float, lon: float, *, max_km: float = 80.0) -> dict[str, Any] | None:
    """Return the closest place within ``max_km``, or None."""
    best = None
    best_m = max_km * 1000.0
    for name, plat, plon, cc in _places():
        d = haversine_m(lat, lon, plat, plon)
        if d < best_m:
            best_m = d
            best = {"name": name, "country": cc, "lat": plat, "lon": plon, "km": round(d / 1000.0, 1)}
    return best


def place_phrase(lat: float, lon: float, *, max_km: float = 80.0) -> str:
    """Swedish phrase, e.g. '3,2 km NV om Varberg' or 'utan känd ort inom 80 km'."""
    p = nearest_place(lat, lon, max_km=max_km)
    if not p:
        return f"utan känd ort inom {max_km:.0f} km"
    brg = bearing_deg(p["lat"], p["lon"], lat, lon)
    if p["km"] < 1.0:
        return f"vid {p['name']}"
    return f"{str(p['km']).replace('.', ',')} km {compass(brg)} om {p['name']}"
