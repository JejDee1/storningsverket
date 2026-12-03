"""X8: geometry-quality warning when localization data is too thin.

Night, few aircraft or a short burst should not be collapsed into a single
point estimate. The UI then shows the methods side by side.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

THIN_AIRCRAFT = 6
VERY_THIN_AIRCRAFT = 3
SHORT_BURST_MIN = 15.0
NIGHT_HOURS = (21, 22, 23, 0, 1, 2, 3, 4)  # UTC


def _ts_list(rows: list[dict[str, Any]]) -> list[datetime]:
    out: list[datetime] = []
    for r in rows:
        ts = r.get("ts")
        if not ts:
            continue
        try:
            out.append(datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone.utc))
        except ValueError:
            continue
    return out


def geometry_quality(
    observations: list[dict[str, Any]],
    *,
    crossings: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assess whether the geometry is strong enough for a single-point estimate."""
    usable = [
        r for r in observations
        if r.get("lat") is not None and r.get("lon") is not None
        and (r.get("nic") is not None or r.get("alt_m") is not None)
        and not r.get("excluded_reason")
    ]
    icaos = {str(r.get("icao") or r.get("mmsi") or "") for r in usable if r.get("icao") or r.get("mmsi")}
    icaos.discard("")
    n_ac = len(icaos)
    sample = crossings if crossings else [r for r in usable if r.get("nic") is not None and int(r["nic"]) <= 6]
    times = _ts_list(sample or usable)
    span_min = 0.0
    hour = (now or (times[-1] if times else datetime.now(timezone.utc))).hour
    if times:
        span_min = (max(times) - min(times)).total_seconds() / 60.0
        hour = max(times).hour
    night = hour in NIGHT_HOURS
    warnings: list[str] = []
    if n_ac <= VERY_THIN_AIRCRAFT:
        warnings.append(f"Mycket få luftfartyg i underlaget ({n_ac} st).")
    elif n_ac < THIN_AIRCRAFT:
        warnings.append(f"Få luftfartyg i underlaget ({n_ac} st).")
    if span_min and span_min < SHORT_BURST_MIN:
        warnings.append(f"Kort skur ({span_min:.0f} min) — geometrin hinner inte stabiliseras.")
    if night and n_ac < 10:
        warnings.append("Natt / låg trafik (UTC). Andelen störda kan vara missvisande.")
    if len(sample) < 3:
        warnings.append("Färre än tre horisontpassager — horisontmetoden är osäker.")

    if n_ac <= VERY_THIN_AIRCRAFT or (n_ac < THIN_AIRCRAFT and span_min < SHORT_BURST_MIN):
        level = "very_thin"
    elif warnings:
        level = "thin"
    else:
        level = "ok"
    side_by_side = level != "ok"
    note = None
    if side_by_side:
        note = (
            "Underlaget är tunt. Visa metoderna sida vid sida i stället för en sammanslagen punkt."
        )
    return {
        "level": level,
        "thin": side_by_side,
        "show_methods_side_by_side": side_by_side,
        "warnings": warnings,
        "note": note,
        "n_aircraft": n_ac,
        "n_samples": len(sample),
        "span_minutes": round(span_min, 1),
        "night": night,
        "hour_utc": hour,
    }
