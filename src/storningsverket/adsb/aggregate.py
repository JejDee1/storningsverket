"""Spatial-temporal aggregation of unique aircraft per H3 cell and time bucket."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from storningsverket.config import AggregationConfig
from storningsverket.geo import cell_to_h3


def bucket_start_iso(ts_iso: str, bucket_seconds: int) -> str:
    dt = datetime.fromisoformat(ts_iso.replace("Z", "+00:00"))
    epoch = int(dt.timestamp())
    start = epoch - (epoch % bucket_seconds)
    return datetime.fromtimestamp(start, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def percent_bad(n_good: int, n_bad: int) -> float:
    """GPSJAM formula: 100 * max(0, n_bad - 1) / (n_good + n_bad)."""
    total = n_good + n_bad
    if total <= 0:
        return 0.0
    return 100.0 * max(0, n_bad - 1) / total


def classify_band(pct_bad: float, n_total: int, cfg: AggregationConfig) -> str:
    if n_total < cfg.min_sample_count:
        return "insufficient"
    if pct_bad > cfg.red_pct:
        return "red"
    if pct_bad >= cfg.yellow_pct:
        return "yellow"
    return "green"


def aggregate_hexes(observations: list[dict[str, Any]], cfg: AggregationConfig) -> list[dict[str, Any]]:
    """Count unique ICAO per cell/bucket. Excluded rows are dropped. Unknown is not good or bad."""
    # per (cell, bucket) -> icao -> status
    status: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for obs in observations:
        if obs.get("excluded_reason"):
            continue
        lat, lon = obs.get("lat"), obs.get("lon")
        icao = obs.get("icao")
        if lat is None or lon is None or not icao:
            continue
        cell = obs.get("h3_cell") or cell_to_h3(float(lat), float(lon), cfg.h3_resolution)
        bucket = bucket_start_iso(obs["ts"], cfg.bucket_seconds)
        key = (cell, bucket)
        current = status[key].get(icao, "unknown")
        if obs.get("degraded"):
            status[key][icao] = "bad"
        elif obs.get("integrity_unknown"):
            if current != "bad":
                status[key][icao] = "unknown"
        else:
            if current not in ("bad",):
                # once bad in the bucket, stay bad (first-degraded wins)
                if current != "bad":
                    status[key][icao] = "good" if current != "unknown" or not obs.get("integrity_unknown") else current
                    if current == "unknown":
                        # a later healthy report with NIC still leaves prior unknown
                        # unless this report is definitely good
                        status[key][icao] = "good"
                    else:
                        status[key][icao] = "good"

    rows: list[dict[str, Any]] = []
    for (cell, bucket), by_icao in status.items():
        n_good = sum(1 for v in by_icao.values() if v == "good")
        n_bad = sum(1 for v in by_icao.values() if v == "bad")
        n_unknown = sum(1 for v in by_icao.values() if v == "unknown")
        pct = percent_bad(n_good, n_bad)
        band = classify_band(pct, n_good + n_bad, cfg)
        rows.append(
            {
                "h3_cell": cell,
                "bucket_start": bucket,
                "bucket_seconds": cfg.bucket_seconds,
                "resolution": cfg.h3_resolution,
                "n_good": n_good,
                "n_bad": n_bad,
                "n_unknown": n_unknown,
                "pct_bad": round(pct, 3),
                "band": band,
            }
        )
    return rows
