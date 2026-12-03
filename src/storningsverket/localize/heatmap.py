"""Probability heatmap for the jammer position instead of a single point.

The point estimates (radio horizon fit and Liu-inspired NLS) each minimise a
cost over a grid. Here we keep the whole cost surface and turn it into a
relative likelihood per grid cell:

    log L_m(cell) = -0.5 * n_eff * (cost_m(cell) - cost_m,min) / sigma_m^2

with ``sigma_m^2 = max(cost_m,min, floor_m)`` (the best fit's own mean squared
residual, so a poor fit gives a wide, honest map), ``n_eff = min(n, 30)`` (we
temper the evidence; the samples are not independent), floor 4 dB² for NLS
and (10 km)² for the horizon fit. Both methods are combined by adding log
likelihoods. The horizon surface is left out when its best fit is worse than
``horizon_max_rms_km`` (30 km RMS) and NLS is available: then the jammer is
most likely weak and inside the radio horizon, where that model is biased. Cells are normalised to probability mass that sums to 1.

This is a *relative likelihood under our simplified models* (free-space path
loss, 4/3-Earth horizon, planar grid), not a calibrated probability. The
50 % and 90 % regions are reported as areas in km² so the size of the
uncertainty is visible. See docs/papers.md and docs/confidence.md.
"""

from __future__ import annotations

import math
from typing import Any

from storningsverket.localize.geometry import (
    L1_WAVELENGTH_M,
    LIU_JAM_THRESH_DBW,
    radio_horizon_m,
)

KM_PER_DEG_LAT = 110.574
FSPL_CONST = 20.0 * math.log10(4.0 * math.pi / L1_WAVELENGTH_M)
P_TX_CANDIDATES = (-10.0, 0.0, 10.0, 20.0, 30.0, 40.0)


def _km_per_deg_lon(lat: float) -> float:
    return 111.320 * max(0.2, math.cos(math.radians(lat)))


def _usable(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        o for o in observations
        if o.get("lat") is not None and o.get("lon") is not None and o.get("nic") is not None and not o.get("excluded_reason")
    ]


def _subsample(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if len(rows) <= limit:
        return rows
    # keep every degraded sample, thin the healthy ones evenly
    bad = [r for r in rows if int(r["nic"]) < 7]
    good = [r for r in rows if int(r["nic"]) >= 7]
    room = max(0, limit - len(bad))
    if room <= 0:
        step = len(bad) / limit
        return [bad[int(i * step)] for i in range(limit)]
    step = max(1.0, len(good) / room)
    return bad + [good[int(i * step)] for i in range(min(room, len(good)))]


def _nls_surface(obs: list[dict[str, Any]], xs: list[float], ys: list[float], to_xy) -> list[float]:
    pts = []
    for o in obs:
        x, y = to_xy(float(o["lat"]), float(o["lon"]))
        h_km = max(0.0, float(o.get("alt_baro") or 0.0) * 0.3048 / 1000.0)
        pts.append((x, y, h_km, int(o["nic"])))
    out: list[float] = []
    for y in ys:
        for x in xs:
            pr0 = []
            for (ox, oy, h, nic) in pts:
                d_m = max(1.0, math.sqrt((ox - x) ** 2 + (oy - y) ** 2 + h * h) * 1000.0)
                pr0.append((-(20.0 * math.log10(d_m) + FSPL_CONST), nic))
            best = math.inf
            for p in P_TX_CANDIDATES:
                acc = 0.0
                for base, nic in pr0:
                    pr = p + base
                    if nic >= 7:
                        e = pr - LIU_JAM_THRESH_DBW
                        if e > 0:
                            acc += e * e
                    elif nic == 0:
                        e = LIU_JAM_THRESH_DBW - pr
                        if e > 0:
                            acc += e * e
                    else:
                        e = pr - LIU_JAM_THRESH_DBW
                        acc += 0.15 * e * e
                c = acc / len(pr0)
                if c < best:
                    best = c
            out.append(best)
    return out


def _horizon_surface(samples: list[dict[str, Any]], xs: list[float], ys: list[float], to_xy, h_tx_m: float) -> list[float]:
    pts = []
    for s in samples:
        x, y = to_xy(float(s["lat"]), float(s["lon"]))
        alt_ft = s.get("alt_baro")
        alt_ft = 35000.0 if alt_ft is None else float(alt_ft)
        pts.append((x, y, radio_horizon_m(h_tx_m, max(0.0, alt_ft * 0.3048)) / 1000.0))
    out: list[float] = []
    for y in ys:
        for x in xs:
            acc = 0.0
            for (sx, sy, pred) in pts:
                r = math.hypot(sx - x, sy - y) - pred
                acc += r * r
            out.append(acc / len(pts) * 1e6)  # km² -> m², same unit as horizon_cost
    return out


def _loglik(costs: list[float], n: int, floor: float) -> list[float]:
    cmin = min(costs)
    sigma2 = max(cmin, floor)
    n_eff = min(max(1, n), 30)
    return [-0.5 * n_eff * (c - cmin) / sigma2 for c in costs]


def compute_heatmap(
    observations: list[dict[str, Any]],
    *,
    center_lat: float,
    center_lon: float,
    horizon_samples: list[dict[str, Any]] | None = None,
    half_span_km: float = 250.0,
    step_km: float = 10.0,
    max_obs: int = 200,
    h_tx_m: float = 10.0,
    horizon_max_rms_km: float = 30.0,
) -> dict[str, Any] | None:
    usable = _subsample(_usable(observations), max_obs)
    horizon_samples = horizon_samples or []
    use_nls = len(usable) >= 5 and any(int(o["nic"]) < 7 for o in usable)
    use_hor = len(horizon_samples) >= 3
    if not use_nls and not use_hor:
        return None
    kx = _km_per_deg_lon(center_lat)

    def to_xy(lat: float, lon: float) -> tuple[float, float]:
        return (lon - center_lon) * kx, (lat - center_lat) * KM_PER_DEG_LAT

    n = int(round(2 * half_span_km / step_km))
    xs = [-half_span_km + step_km * (i + 0.5) for i in range(n)]
    ys = list(xs)
    total = [0.0] * (n * n)
    methods = []
    if use_nls:
        ll = _loglik(_nls_surface(usable, xs, ys, to_xy), len(usable), 4.0)
        total = [a + b for a, b in zip(total, ll)]
        methods.append("nls_liu_inspired")
    horizon_note = None
    if use_hor:
        surf = _horizon_surface(horizon_samples, xs, ys, to_xy, h_tx_m)
        rms_km = math.sqrt(min(surf)) / 1000.0
        if rms_km > horizon_max_rms_km and use_nls:
            # The horizon model does not fit (typical for a weak jammer well inside
            # the radio horizon, see papers.md). Do not let it distort the map.
            horizon_note = f"Horisontmodellen utesluten: bästa passning {rms_km:.0f} km RMS > {horizon_max_rms_km:.0f} km."
        else:
            ll = _loglik(surf, len(horizon_samples), 1.0e8)
            total = [a + b for a, b in zip(total, ll)]
            methods.append("radio_horizon")
    top = max(total)
    w = [math.exp(v - top) for v in total]
    s = sum(w)
    mass = [v / s for v in w]
    order = sorted(range(len(mass)), key=lambda i: -mass[i])
    cell_area = step_km * step_km
    level: dict[int, int] = {}
    acc = 0.0
    area50 = area90 = None
    for i in order:
        if acc < 0.5:
            level[i] = 50
        elif acc < 0.9:
            level[i] = 90
        elif acc < 0.99:
            level[i] = 99
        else:
            break
        acc += mass[i]
        if area50 is None and acc >= 0.5:
            area50 = sum(1 for v in level.values() if v == 50) * cell_area
        if area90 is None and acc >= 0.9:
            area90 = sum(1 for v in level.values() if v in (50, 90)) * cell_area
    pmax = mass[order[0]]
    half_lat = step_km / 2 / KM_PER_DEG_LAT
    half_lon = step_km / 2 / kx
    cells = []
    for i, lvl in level.items():
        row, col = divmod(i, n)
        lat = center_lat + ys[row] / KM_PER_DEG_LAT
        lon = center_lon + xs[col] / kx
        cells.append(
            {
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "p": round(mass[i], 6),
                "rel": round(mass[i] / pmax, 4),
                "hpd": lvl,
                "bbox": [round(lon - half_lon, 5), round(lat - half_lat, 5), round(lon + half_lon, 5), round(lat + half_lat, 5)],
            }
        )
    best = order[0]
    brow, bcol = divmod(best, n)
    return {
        "method": "+".join(methods),
        "center": {"lat": center_lat, "lon": center_lon},
        "half_span_km": half_span_km,
        "step_km": step_km,
        "n_cells": len(cells),
        "n_samples_nls": len(usable) if use_nls else 0,
        "n_samples_horizon": len(horizon_samples) if use_hor else 0,
        "peak": {"lat": round(center_lat + ys[brow] / KM_PER_DEG_LAT, 5), "lon": round(center_lon + xs[bcol] / kx, 5), "p": round(pmax, 6)},
        "area_50_km2": area50,
        "area_90_km2": area90,
        "cells": cells,
        "horizon_note": horizon_note,
        "note": "Relativ sannolikhet under förenklade modeller (fri rymd, 4/3-jordhorisont). Inte en kalibrerad sannolikhet.",
    }


def heatmap_geojson(hm: dict[str, Any] | None) -> dict[str, Any]:
    if not hm:
        return {"type": "FeatureCollection", "features": [], "meta": None}
    feats = []
    for c in hm["cells"]:
        w, s, e, n = c["bbox"]
        feats.append(
            {
                "type": "Feature",
                "properties": {"p": c["p"], "rel": c["rel"], "hpd": c["hpd"]},
                "geometry": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]},
            }
        )
    meta = {k: v for k, v in hm.items() if k != "cells"}
    try:
        from storningsverket.localize.ellipse import ellipse_from_cells

        meta["ellipse"] = ellipse_from_cells(hm["cells"])
        pk = meta.get("peak") or {}
        if pk.get("lat") is not None:
            from storningsverket.geo import to_mgrs

            meta["peak_mgrs"] = to_mgrs(float(pk["lat"]), float(pk["lon"]), 4)
    except Exception:  # noqa: BLE001 - the cells are still shown
        meta["ellipse"] = None
    return {"type": "FeatureCollection", "features": feats, "meta": meta}
