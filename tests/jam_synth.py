"""Synthetic jammer scenario for v0.5.0 tests: straight aircraft tracks through a jammer's
radio horizon, NIC 0 inside, NIC 8 outside, one sample per 30 s."""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone

from storningsverket.localize.jam import horizon_km


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scenario(jam_lat: float, jam_lon: float, *, r_power_km: float = 180.0, now: float | None = None,
             n_tracks: int = 14, minutes: int = 40, prefix: str = "a") -> list[dict]:
    now = now or time.time()
    rows = []
    kx = 111.32 * math.cos(math.radians(jam_lat))
    for i in range(n_tracks):
        hdg = math.radians(i * 360.0 / n_tracks + 7)
        off = (i % 5 - 2) * 45.0  # km offset from the jammer, so chords differ
        alt_ft = 30000 + (i % 4) * 3000
        reach = min(horizon_km(alt_ft * 0.3048), r_power_km)
        v = 14.0  # km per 30 s (~900 km/h)
        steps = minutes * 2
        for k in range(steps):
            s = (k - steps / 2) * v
            x = s * math.sin(hdg) + off * math.cos(hdg)
            y = s * math.cos(hdg) - off * math.sin(hdg)
            lat, lon = jam_lat + y / 110.574, jam_lon + x / kx
            nic = 0 if math.hypot(x, y) < reach else 8
            rows.append({"ts": _iso(now - (steps - k) * 30), "icao": f"{prefix}{i:05x}", "source": "syn",
                         "msg_type": "adsb_icao", "flight": None, "lat": lat, "lon": lon, "alt_baro": alt_ft,
                         "nic": nic, "nac_p": 9 if nic else 0, "sil": 3, "rc": None, "gps_ok_before": None,
                         "degraded": 1 if nic < 7 else 0, "low_nic": 1 if nic < 7 else 0, "low_nacp": 0,
                         "integrity_unknown": 0, "excluded_reason": None, "h3_cell": None})
    return rows
