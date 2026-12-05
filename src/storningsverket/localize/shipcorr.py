"""v0.5.0 (c): AIS candidates for a moving jammer estimate.

For an estimate marked moving (likely ship-borne), list vessels whose recent AIS position lies in the
estimate's 90 % area (at least 40 km) and whose speed and course fit the estimate's motion. These are
CANDIDATES only: AIS can be off or false, and a jammer can sit on a ship without AIS.
"""

from __future__ import annotations

import math
from typing import Any

KM_LAT = 110.574


def _km(la1: float, lo1: float, la2: float, lo2: float) -> float:
    kx = 111.32 * math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((la2 - la1) * KM_LAT, (lo2 - lo1) * kx)


def _angdiff(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def candidates(est: dict[str, Any], vessels: list[dict[str, Any]], *, limit: int = 5) -> list[dict[str, Any]]:
    if not est.get("moving"):
        return []
    r = max(40.0, math.sqrt(max(est.get("area_90_km2") or 0, 1) / math.pi))
    spd, crs = est.get("speed_kn"), est.get("course_deg")
    out = []
    for v in vessels:
        if v.get("lat") is None or v.get("lon") is None:
            continue
        d = _km(est["lat"], est["lon"], float(v["lat"]), float(v["lon"]))
        if d > r:
            continue
        sog = v.get("sog")
        cog = v.get("cog")
        score = 1.0 - d / r  # closer is better
        why = [f"{d:.0f} km från uppskattningen"]
        if sog is not None and spd is not None:
            ds = abs(float(sog) - float(spd))
            if ds > 8:
                continue
            score += 1.0 - ds / 8
            why.append(f"fart {float(sog):.0f} kn (källan ≈ {float(spd):.0f})")
        if cog is not None and crs is not None and float(sog or 0) >= 2:
            da = _angdiff(float(cog), float(crs))
            if da > 60:
                continue
            score += 1.0 - da / 60
            why.append(f"kurs {float(cog):.0f}° (källan ≈ {float(crs):.0f}°)")
        out.append({"mmsi": str(v.get("mmsi")), "name": v.get("name") or "", "vclass": v.get("vclass") or "",
                    "ship_type_label": v.get("ship_type_label") or "", "lat": float(v["lat"]), "lon": float(v["lon"]),
                    "dist_km": round(d, 1), "score": round(score, 2), "why": ", ".join(why)})
    out.sort(key=lambda c: -c["score"])
    return out[:limit]
