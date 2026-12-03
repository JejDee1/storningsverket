"""F3: uncertainty ellipse from a probability grid (50 % and 90 %).

Weighted mean and covariance of the cell masses in a local east/north km
frame; principal axes give an oriented ellipse. For a 2-D Gaussian the
P-content ellipse has semi-axes sqrt(-2 ln(1-P) * λ), i.e. k50 = 1.386 and
k90 = 4.605. The grid is not Gaussian in general, so this is a summary of
spread and direction — the cells remain the honest picture.
"""

from __future__ import annotations

import math
from typing import Any

K = {50: -2.0 * math.log(1 - 0.5), 90: -2.0 * math.log(1 - 0.9)}
KM_PER_DEG_LAT = 110.574


def ellipse_from_cells(cells: list[dict[str, Any]]) -> dict[str, Any] | None:
    pts = [(float(c["lat"]), float(c["lon"]), float(c.get("p") or 0.0)) for c in cells if c.get("lat") is not None]
    tot = sum(p for _, _, p in pts)
    if len(pts) < 3 or tot <= 0:
        return None
    lat0 = sum(la * p for la, _, p in pts) / tot
    lon0 = sum(lo * p for _, lo, p in pts) / tot
    kx = 111.320 * max(0.2, math.cos(math.radians(lat0)))
    sxx = syy = sxy = 0.0
    for la, lo, p in pts:
        x = (lo - lon0) * kx
        y = (la - lat0) * KM_PER_DEG_LAT
        sxx += p * x * x
        syy += p * y * y
        sxy += p * x * y
    sxx, syy, sxy = sxx / tot, syy / tot, sxy / tot
    tr, det = sxx + syy, sxx * syy - sxy * sxy
    disc = math.sqrt(max(0.0, tr * tr / 4 - det))
    l1, l2 = tr / 2 + disc, max(0.0, tr / 2 - disc)
    # major axis direction in x/y, converted to a compass bearing (0 = north, clockwise)
    if abs(sxy) > 1e-12:
        vx, vy = l1 - syy, sxy
    else:
        vx, vy = (1.0, 0.0) if sxx >= syy else (0.0, 1.0)
    bearing = (math.degrees(math.atan2(vx, vy)) + 360.0) % 180.0
    out: dict[str, Any] = {"lat": round(lat0, 5), "lon": round(lon0, 5), "bearing_deg": round(bearing, 1)}
    for lvl, k in K.items():
        out[f"a{lvl}_km"] = round(math.sqrt(k * l1), 2)
        out[f"b{lvl}_km"] = round(math.sqrt(k * l2), 2)
    out["note"] = "Osäkerhetsellips (50 % och 90 %) från sannolikhetsrutnätet; riktning = storaxelns bäring."
    return out


def ellipse_ring(lat: float, lon: float, a_km: float, b_km: float, bearing_deg: float, n: int = 72) -> list[list[float]]:
    kx = 111.320 * max(0.2, math.cos(math.radians(lat)))
    th = math.radians(bearing_deg)
    ring = []
    for i in range(n + 1):
        t = 2 * math.pi * i / n
        u, v = a_km * math.cos(t), b_km * math.sin(t)  # u along major axis
        east = u * math.sin(th) + v * math.cos(th)
        north = u * math.cos(th) - v * math.sin(th)
        ring.append([round(lon + east / kx, 5), round(lat + north / KM_PER_DEG_LAT, 5)])
    return ring
