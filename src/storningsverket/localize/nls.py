"""Liu-inspired nonlinear least squares on jammer lat/lon/power.

This is not a line-by-line reproduction of Liu, Lo, Blanch, Chen & Walter
(2025, NAVIGATION 72(3), https://doi.org/10.33012/navi.716, CC BY 4.0).
What we take from the paper, and where we simplify, is documented in
docs/papers.md.

Cost (our implementation):
- predicted received power via Friis free-space path loss on GPS L1
- NIC >= 7 (14 CFR 91.227 / Liu): penalty if Pr exceeds the paper's
  -115 dBW threshold (aircraft should still track)
- NIC == 0: penalty if Pr is *below* -115 dBW (Liu: NIC=0 means the
  receiver has exceeded its tolerance)
- NIC 1–6: the paper discusses why a unique power is hard to invert; we
  only apply a weak pull toward the threshold rather than inventing a
  NIC-to-power table the paper does not publish as a simple lookup.
"""

from __future__ import annotations

import math
from typing import Any

from storningsverket.geo import haversine_m
from storningsverket.localize.geometry import LIU_JAM_THRESH_DBW, received_power_dbw


def nls_cost(
    lat: float,
    lon: float,
    p_tx_dbw: float,
    observations: list[dict[str, Any]],
    *,
    thresh_dbw: float = LIU_JAM_THRESH_DBW,
) -> float:
    acc = 0.0
    n = 0
    for obs in observations:
        if obs.get("lat") is None or obs.get("lon") is None or obs.get("nic") is None:
            continue
        if obs.get("excluded_reason"):
            continue
        d = haversine_m(lat, lon, float(obs["lat"]), float(obs["lon"]))
        # crude slant range using baro altitude when present
        alt_m = float(obs["alt_baro"] or 0.0) * 0.3048
        slant = math.hypot(d, max(0.0, alt_m))
        pr = received_power_dbw(p_tx_dbw, slant)
        nic = int(obs["nic"])
        if nic >= 7:
            # should be below threshold; hinge loss
            acc += max(0.0, pr - thresh_dbw) ** 2
        elif nic == 0:
            acc += max(0.0, thresh_dbw - pr) ** 2
        else:
            # weak, honest: transitional band, do not pretend to invert NIC
            acc += 0.15 * (pr - thresh_dbw) ** 2
        n += 1
    return acc / max(1, n)


def localize_nls(
    observations: list[dict[str, Any]],
    *,
    center_lat: float,
    center_lon: float,
    half_span_km: float = 250.0,
    coarse_step_km: float = 25.0,
    fine_step_km: float = 5.0,
    p_tx_candidates_dbw: tuple[float, ...] = (-10.0, 0.0, 10.0, 20.0, 30.0, 40.0),
) -> dict[str, Any] | None:
    usable = [
        o
        for o in observations
        if o.get("lat") is not None and o.get("lon") is not None and o.get("nic") is not None and not o.get("excluded_reason")
    ]
    if len(usable) < 5:
        return None
    best: tuple[float, float, float, float] | None = None  # cost, lat, lon, p

    def search(clat: float, clon: float, span_km: float, step_km: float, powers: tuple[float, ...]) -> None:
        nonlocal best
        n = max(3, int(2 * span_km / step_km))
        clat_r = math.radians(clat)
        for i in range(n + 1):
            for j in range(n + 1):
                dlat = (i / n - 0.5) * 2 * (span_km / 111.32)
                dlon = (j / n - 0.5) * 2 * (span_km / (111.32 * max(0.2, abs(math.cos(clat_r)))))
                lat, lon = clat + dlat, clon + dlon
                for p in powers:
                    cost = nls_cost(lat, lon, p, usable)
                    if best is None or cost < best[0]:
                        best = (cost, lat, lon, p)

    search(center_lat, center_lon, half_span_km, coarse_step_km, p_tx_candidates_dbw)
    assert best is not None
    search(best[1], best[2], coarse_step_km * 2, fine_step_km, p_tx_candidates_dbw)
    assert best is not None
    return {
        "method": "nls_liu_inspired",
        "lat": best[1],
        "lon": best[2],
        "p_tx_dbw": best[3],
        "cost": best[0],
        "n_samples": len(usable),
        "thresh_dbw": LIU_JAM_THRESH_DBW,
        "note": "Signalstyrkemetod: söker den sändarplats och effekt som bäst förklarar vilka luftfartyg som var störda (NIC 0) och vilka som inte var det (NIC 7 eller mer), med enkel utbredning i fri rymd. Förenklad modell — ger en ungefärlig plats.",
    }
