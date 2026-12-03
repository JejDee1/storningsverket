"""Run localization methods on a set of ADS-B observations (plus optional GNSS constraints)."""

from __future__ import annotations

from typing import Any

from storningsverket.config import Settings
from storningsverket.localize.gnss_constraint import constraints_from_fix_loss
from storningsverket.localize.horizon import first_unique_nic16, localize_horizon, schaefer_crossings
from storningsverket.localize.nls import localize_nls
from storningsverket.localize.pairwise import pairwise_intersections
from storningsverket.localize.quality import geometry_quality


def localize_observations(
    observations: list[dict[str, Any]],
    settings: Settings,
    *,
    h_tx_m: float = 10.0,
    heatmap: bool = False,
    gnss_losses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    nic16 = first_unique_nic16(observations)
    crossings = schaefer_crossings(observations)
    horizon_samples = crossings if len(crossings) >= 3 else nic16
    gnss_circles = constraints_from_fix_loss(gnss_losses or [], h_tx_m=h_tx_m)
    combined_samples = list(horizon_samples) + gnss_circles
    horizon = localize_horizon(
        combined_samples if len(combined_samples) >= 3 else horizon_samples,
        center_lat=settings.home.lat,
        center_lon=settings.home.lon,
        h_tx_m=h_tx_m,
    )
    nls = localize_nls(
        observations,
        center_lat=settings.home.lat,
        center_lon=settings.home.lon,
    )
    pairwise = pairwise_intersections(
        combined_samples,
        h_tx_m=h_tx_m,
        origin_lat=settings.home.lat,
        origin_lon=settings.home.lon,
    )
    quality = geometry_quality(observations, crossings=horizon_samples)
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
    methods = {
        "radio_horizon": horizon,
        "nls": nls,
        "pairwise_horizon": pairwise,
    }
    # X8: when the geometry is thin, do not collapse to a single point.
    if quality.get("show_methods_side_by_side"):
        primary = None
        primary_method = None
    else:
        primary = (pairwise or {}).get("peak") or (horizon and {"lat": horizon["lat"], "lon": horizon["lon"]})
        primary_method = "pairwise_horizon" if (pairwise or {}).get("peak") else ("radio_horizon" if horizon else None)
    return {
        "heatmap": hm,
        "horizon": horizon,
        "nls": nls,
        "pairwise": pairwise,
        "quality": quality,
        "methods": methods,
        "primary": primary,
        "primary_method": primary_method,
        "gnss_constraints": len(gnss_circles),
        "n_observations": len(observations),
        "n_nic16_samples": len(nic16),
        "n_schaefer_crossings": len(crossings),
        "horizon_sample_kind": "schaefer_crossings" if len(crossings) >= 3 else "nic16_first_unique",
    }
