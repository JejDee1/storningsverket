"""Radio-horizon localization (Schäfer et al. 2023 and a simple NIC 1–6 variant).

Simple variant: first unique NIC 1–6 report per aircraft in a
3-hour window is treated as a horizon crossing; circles of
altitude-dependent radio-horizon radius are intersected on a grid.

Schäfer et al. 2023: start *and* end of a NIC anomaly (they treat values
of 5 or lower as anomalous; threshold discussed as 6) mark horizon
crossings when the jammed area fills the radio horizon.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from storningsverket.geo import haversine_m
from storningsverket.localize.geometry import radio_horizon_m


def _parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def first_unique_nic16(
    observations: Iterable[dict[str, Any]],
    *,
    window_hours: float = 3.0,
    nic_min: int = 1,
    nic_max: int = 6,
) -> list[dict[str, Any]]:
    """Simple selection: first NIC in [nic_min, nic_max] per ICAO per window."""
    by_icao: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for obs in observations:
        nic = obs.get("nic")
        if nic is None or obs.get("lat") is None or obs.get("lon") is None:
            continue
        if not (nic_min <= int(nic) <= nic_max):
            continue
        if obs.get("excluded_reason"):
            continue
        by_icao[str(obs["icao"])].append(obs)
    selected: list[dict[str, Any]] = []
    window = timedelta(hours=window_hours)
    for rows in by_icao.values():
        rows = sorted(rows, key=lambda r: r["ts"])
        last: datetime | None = None
        for row in rows:
            t = _parse_ts(row["ts"])
            if last is None or (t - last) >= window:
                selected.append(row)
                last = t
    return selected


def schaefer_crossings(
    observations: Iterable[dict[str, Any]],
    *,
    anomalous_max_nic: int = 5,
) -> list[dict[str, Any]]:
    """Start and end of a NIC-anomaly run per aircraft (Schäfer-style)."""
    by_icao: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for obs in observations:
        if obs.get("lat") is None or obs.get("lon") is None or obs.get("nic") is None:
            continue
        if obs.get("excluded_reason"):
            continue
        by_icao[str(obs["icao"])].append(obs)
    crossings: list[dict[str, Any]] = []
    for rows in by_icao.values():
        rows = sorted(rows, key=lambda r: r["ts"])
        prev_bad = None
        for row in rows:
            bad = int(row["nic"]) <= anomalous_max_nic
            if prev_bad is None:
                prev_bad = bad
                continue
            if bad != prev_bad:
                crossings.append(row)
            prev_bad = bad
    return crossings


def horizon_cost(
    lat: float,
    lon: float,
    h_tx_m: float,
    samples: list[dict[str, Any]],
    *,
    alt_key: str = "alt_baro",
    default_alt_ft: float = 35000.0,
) -> float:
    acc = 0.0
    for s in samples:
        alt_ft = s.get(alt_key)
        if alt_ft is None:
            alt_ft = default_alt_ft
        h_rx_m = max(0.0, float(alt_ft) * 0.3048)
        predicted = radio_horizon_m(h_tx_m, h_rx_m)
        observed = haversine_m(lat, lon, float(s["lat"]), float(s["lon"]))
        acc += (observed - predicted) ** 2
    return acc / max(1, len(samples))


def localize_horizon(
    samples: list[dict[str, Any]],
    *,
    center_lat: float,
    center_lon: float,
    half_span_km: float = 400.0,
    h_tx_m: float = 10.0,
    coarse_step_km: float = 20.0,
    fine_step_km: float = 4.0,
) -> dict[str, Any] | None:
    if len(samples) < 3:
        return None
    best: tuple[float, float, float] | None = None  # cost, lat, lon

    def search(clat: float, clon: float, span_km: float, step_km: float) -> None:
        nonlocal best
        n = max(3, int(2 * span_km / step_km))
        for i in range(n + 1):
            for j in range(n + 1):
                dlat = (i / n - 0.5) * 2 * (span_km / 111.32)
                dlon = (j / n - 0.5) * 2 * (span_km / (111.32 * max(0.2, abs(__import__("math").cos(__import__("math").radians(clat))))))
                lat = clat + dlat
                lon = clon + dlon
                cost = horizon_cost(lat, lon, h_tx_m, samples)
                if best is None or cost < best[0]:
                    best = (cost, lat, lon)

    search(center_lat, center_lon, half_span_km, coarse_step_km)
    assert best is not None
    search(best[1], best[2], coarse_step_km * 2, fine_step_km)
    assert best is not None
    rms_km = (best[0] ** 0.5) / 1000.0
    return {
        "method": "radio_horizon",
        "lat": best[1],
        "lon": best[2],
        "h_tx_m": h_tx_m,
        "n_samples": len(samples),
        "rms_km": rms_km,
        "note": "Radiohorisontmetod: var luftfartyg börjar och slutar vara störda jämförs med hur långt en sändare på marken når (radiohorisont med 4/3-jordradie). Bäst för starka störsändare.",
    }
