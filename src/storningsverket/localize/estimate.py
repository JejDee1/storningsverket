"""Run both localization methods on a set of ADS-B observations."""

from __future__ import annotations

from typing import Any

from storningsverket.config import Settings
from storningsverket.localize.horizon import first_unique_nic16, localize_horizon, schaefer_crossings
from storningsverket.localize.nls import localize_nls


def localize_observations(
    observations: list[dict[str, Any]],
    settings: Settings,
    *,
    h_tx_m: float = 10.0,
    heatmap: bool = False,
) -> dict[str, Any]:
    auonsson = first_unique_nic16(observations)
    crossings = schaefer_crossings(observations)
    horizon_samples = crossings if len(crossings) >= 3 else auonsson
    horizon = localize_horizon(
        horizon_samples,
        center_lat=settings.home.lat,
        center_lon=settings.home.lon,
        h_tx_m=h_tx_m,
    )
    nls = localize_nls(
        observations,
        center_lat=settings.home.lat,
        center_lon=settings.home.lon,
    )
    hm = None
    if heatmap:
        from storningsverket.localize.heatmap import compute_heatmap

        hm = compute_heatmap(
            observations,
            center_lat=settings.home.lat,
            center_lon=settings.home.lon,
            horizon_samples=horizon_samples,
            h_tx_m=h_tx_m,
        )
    return {
        "heatmap": hm,
        "horizon": horizon,
        "nls": nls,
        "n_observations": len(observations),
        "n_auonsson_samples": len(auonsson),
        "n_schaefer_crossings": len(crossings),
        "horizon_sample_kind": "schaefer_crossings" if len(crossings) >= 3 else "auonsson_first_unique",
    }
