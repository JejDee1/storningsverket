"""Derive band-inference inputs from a stored snapshot."""

from __future__ import annotations

from typing import Any

from storningsverket.infer.bands import infer_bands


def counts_from_rows(
    aircraft: list[dict[str, Any]],
    vessels: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ac = [a for a in aircraft if not a.get("excluded_reason")]
    n_adsb = len(ac)
    n_deg = sum(1 for a in ac if a.get("degraded"))
    cells = {a.get("h3_cell") for a in ac if a.get("degraded") and a.get("h3_cell")}
    vessels = vessels or []
    n_ais = len(vessels)
    n_ais_same = sum(1 for v in vessels if v.get("h3_cell") in cells) if cells else 0
    return infer_bands(
        n_adsb=n_adsb,
        n_adsb_degraded=n_deg,
        n_ais=n_ais,
        n_ais_same_cells=n_ais_same,
    )
