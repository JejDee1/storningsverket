"""Synthetic flights around a known jammer, for validation only."""

from __future__ import annotations

from typing import Any

from storningsverket.localize.geometry import dest, radio_horizon_m, received_power_dbw, LIU_JAM_THRESH_DBW
from storningsverket.geo import haversine_m
import math


def make_scenario(
    *,
    jam_lat: float,
    jam_lon: float,
    h_tx_m: float = 10.0,
    p_tx_dbw: float | None = None,
    n_tracks: int = 16,
    alt_ft: float = 35000.0,
    fill_horizon: bool = True,
) -> list[dict[str, Any]]:
    """Aircraft fly inbound on evenly spaced bearings.

    If fill_horizon is True, NIC drops to 0 inside the radio horizon
    (Schäfer's strong-jammer assumption). If False, NIC drops only where
    free-space received power exceeds Liu's -115 dBW threshold — a weaker
    jammer whose affected radius is smaller than the radio horizon.
    """
    h_rx_m = alt_ft * 0.3048
    rh = radio_horizon_m(h_tx_m, h_rx_m)
    if p_tx_dbw is None:
        # just strong enough to exceed the threshold at ~0.7 * radio horizon
        # Pr = Ptx - FSPL(d) = thresh  =>  Ptx = thresh + FSPL
        from storningsverket.localize.geometry import fspl_db

        reach = rh * (1.0 if fill_horizon else 0.35)
        p_tx_dbw = LIU_JAM_THRESH_DBW + fspl_db(reach)
    rows: list[dict[str, Any]] = []
    for i in range(n_tracks):
        icao = f"s{i:04x}"
        brg = i * (360.0 / n_tracks)
        # sample from 1.4 * rh down to 5 km
        for k, scale in enumerate((1.4, 1.15, 1.02, 0.95, 0.7, 0.4, 0.15)):
            lat, lon = dest(jam_lat, jam_lon, brg, rh * scale)
            d = haversine_m(jam_lat, jam_lon, lat, lon)
            slant = math.hypot(d, h_rx_m)
            pr = received_power_dbw(p_tx_dbw, slant)
            if fill_horizon:
                nic = 0 if d <= rh else 8
            else:
                nic = 0 if pr >= LIU_JAM_THRESH_DBW else 8
            rows.append(
                {
                    "ts": f"2026-11-30T12:{k:02d}:{i:02d}Z",
                    "icao": icao,
                    "lat": lat,
                    "lon": lon,
                    "alt_baro": alt_ft,
                    "nic": nic,
                    "nac_p": 0 if nic == 0 else 9,
                    "excluded_reason": None,
                    "degraded": 1 if nic < 7 else 0,
                }
            )
    return rows
