"""X9: own GNSS fix-loss at a known site adds a radio-horizon circle constraint."""

from __future__ import annotations

from typing import Any

from storningsverket.localize.geometry import radio_horizon_m


def constraints_from_fix_loss(
    events: list[dict[str, Any]],
    *,
    h_tx_m: float = 10.0,
) -> list[dict[str, Any]]:
    """Turn GNSS fix-loss (or high jam indicator) events into horizon-circle samples.

    Each event needs a known ``lat``, ``lon`` and antenna height ``alt_m`` (the
    sensor site). The radius is the radio horizon between that height and a
    assumed jammer height ``h_tx_m``. These samples can be appended to the
    aircraft horizon set before pairwise / horizon localisation.
    """
    out: list[dict[str, Any]] = []
    for ev in events:
        if ev.get("lat") is None or ev.get("lon") is None:
            continue
        lost = ev.get("fix_lost") or ev.get("fix") == 0 or ev.get("fix_ok") is False or ev.get("kind") == "fix_loss"
        jam = ev.get("jam_ind")
        if not lost and ev.get("kind") != "jamming" and not (jam is not None and int(jam) >= 50):
            continue
        alt_m = float(ev.get("alt_m") if ev.get("alt_m") is not None else ev.get("height_m") or 0.0)
        radius = radio_horizon_m(h_tx_m, max(0.0, alt_m))
        out.append({
            "lat": float(ev["lat"]),
            "lon": float(ev["lon"]),
            "alt_m": alt_m,
            "alt_baro": None,
            "radius_m": radius,
            "ts": ev.get("ts"),
            "icao": ev.get("sensor_id") or "gnss",
            "source": "gnss_fix_loss",
            "note": "Egen GNSS-sensor: fix borta / störindikator — horisontcirkel som bivillkor.",
        })
    return out
