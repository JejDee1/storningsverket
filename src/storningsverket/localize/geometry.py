"""Radio-horizon and free-space helpers used by localization.

The radio-horizon formula is the common 4/3-Earth approximation
d_km = 4.12 * (sqrt(h_tx_m) + sqrt(h_rx_m)), not a formula copied from a
paper. Schäfer et al. (2023) and the simple NIC 1–6 method use the same physical idea
(aircraft at a NIC transition lie near the jammer's line-of-sight horizon)
without us reproducing their code.
"""

from __future__ import annotations

import math

from storningsverket.geo import EARTH_RADIUS_M, haversine_m

# GPS L1 wavelength (1575.42 MHz). Used only as a free-space reference in the
# Liu-inspired NLS; the paper also assumes free-space / Friis propagation.
L1_WAVELENGTH_M = 299792458.0 / 1_575_420_000.0
# Liu et al. 2025: conservative aviation-receiver threshold, 25 dB-Hz, about -115 dBW.
LIU_JAM_THRESH_DBW = -115.0
RADIO_HORIZON_K = 4.12  # km / sqrt(m), 4/3 Earth


def radio_horizon_m(h_tx_m: float, h_rx_m: float) -> float:
    h_tx = max(0.0, h_tx_m)
    h_rx = max(0.0, h_rx_m)
    return RADIO_HORIZON_K * (math.sqrt(h_tx) + math.sqrt(h_rx)) * 1000.0


def fspl_db(distance_m: float, wavelength_m: float = L1_WAVELENGTH_M) -> float:
    """Friis free-space path loss in dB. Distance is clamped to 1 m."""
    d = max(1.0, distance_m)
    return 20.0 * math.log10(4.0 * math.pi * d / wavelength_m)


def received_power_dbw(p_tx_dbw: float, distance_m: float) -> float:
    return p_tx_dbw - fspl_db(distance_m)


def range_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return haversine_m(lat1, lon1, lat2, lon2)


def dest(lat: float, lon: float, bearing_deg: float, distance_m: float) -> tuple[float, float]:
    ang = distance_m / EARTH_RADIUS_M
    br = math.radians(bearing_deg)
    rlat1 = math.radians(lat)
    rlon1 = math.radians(lon)
    rlat2 = math.asin(math.sin(rlat1) * math.cos(ang) + math.cos(rlat1) * math.sin(ang) * math.cos(br))
    rlon2 = rlon1 + math.atan2(
        math.sin(br) * math.sin(ang) * math.cos(rlat1),
        math.cos(ang) - math.sin(rlat1) * math.sin(rlat2),
    )
    return math.degrees(rlat2), (math.degrees(rlon2) + 540.0) % 360.0 - 180.0
