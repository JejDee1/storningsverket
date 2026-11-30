"""Cross-source validation: compare the same aircraft in adsb.fi and adsb.lol.

The free aggregators receive data from different (partly overlapping) feeder
networks and process it separately. If one source shows an aircraft with low
NIC or at a jumped position and the other does not, the alert is more likely
a feed artefact than real interference.

Budget: adsb.lol asks for well under ~500 requests per day and is also our
fallback source. The cross-check therefore samples: at most
``crosscheck.max_per_day`` (default 300) extra calls per UTC day, spread
evenly (one every 86400 / max_per_day seconds ≈ every 5 min). The shared
in-process RateBudget still enforces the 450/day cap for adsb.lol.
"""

from __future__ import annotations

import copy
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any, Callable

from storningsverket.config import Settings
from storningsverket.geo import haversine_m

KT_TO_KM_S = 0.000514444

# primary source -> secondary used for the comparison
PAIRS = {"adsb.fi": "adsb.lol", "adsb.lol": "adsb.fi", "airplanes.live": "adsb.fi", "readsb": "adsb.fi"}


def secondary_for(primary: str, settings: Settings) -> str | None:
    want = settings.crosscheck.secondary
    if want and want != "auto":
        return None if want == primary else want
    return PAIRS.get(primary)


def compare_snapshots(
    primary: list[dict[str, Any]],
    secondary: list[dict[str, Any]],
    *,
    dt_s: float = 0.0,
    position_tolerance_km: float = 5.0,
) -> dict[str, Any]:
    """Compare flagged observations of two sources. ``dt_s`` = |t_primary - t_secondary|."""
    sec = {
        o["icao"]: o
        for o in secondary
        if o.get("icao") and o.get("lat") is not None and not o.get("excluded_reason")
    }
    per: dict[str, dict[str, Any]] = {}
    n_deg_checked = n_deg_confirmed = 0
    for p in primary:
        icao = p.get("icao")
        if not icao or p.get("lat") is None or p.get("excluded_reason"):
            continue
        s = sec.get(icao)
        if s is None:
            continue
        reasons = []
        gs = max(float(p.get("gs") or 0.0), float(s.get("gs") or 0.0), 0.0)
        allowed = position_tolerance_km + gs * KT_TO_KM_S * abs(dt_s)
        d_km = haversine_m(p["lat"], p["lon"], s["lat"], s["lon"]) / 1000.0
        if d_km > allowed:
            reasons.append(f"position {d_km:.1f} km isär (tillåtet {allowed:.1f})")
        if p.get("nic") is not None and s.get("nic") is not None and bool(p.get("degraded")) != bool(s.get("degraded")):
            reasons.append(f"NIC {p.get('nic')} mot {s.get('nic')}")
        ok = not reasons
        per[icao] = {"ok": ok, "reason": "; ".join(reasons) or "överens", "distance_km": round(d_km, 2)}
        if p.get("degraded"):
            n_deg_checked += 1
            if ok:
                n_deg_confirmed += 1
    n_common = len(per)
    n_agree = sum(1 for v in per.values() if v["ok"])
    return {
        "n_common": n_common,
        "n_agree": n_agree,
        "n_disagree": n_common - n_agree,
        "agreement": round(n_agree / n_common, 3) if n_common else None,
        "n_deg_checked": n_deg_checked,
        "n_deg_confirmed": n_deg_confirmed,
        "per_icao": per,
    }


def _epoch(ts: str) -> float:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def due(conn: sqlite3.Connection, settings: Settings, now_ts: str) -> bool:
    cfg = settings.crosscheck
    if not cfg.enabled or cfg.max_per_day <= 0:
        return False
    day = now_ts[:10]
    n_today = conn.execute("SELECT COUNT(*) FROM crosscheck_runs WHERE substr(ts, 1, 10) = ?", (day,)).fetchone()[0]
    if n_today >= cfg.max_per_day:
        return False
    last = conn.execute("SELECT MAX(ts) FROM crosscheck_runs").fetchone()[0]
    if not last:
        return True
    return _epoch(now_ts) - _epoch(last) >= 86400.0 / cfg.max_per_day


def fetch_secondary(settings: Settings, name: str) -> dict[str, Any]:
    from storningsverket.adsb.client import fetch_v2_point

    s2 = copy.copy(settings)
    s2.adsb = replace(settings.adsb, sources=[name])
    return fetch_v2_point(s2)


def run_crosscheck(
    conn: sqlite3.Connection,
    settings: Settings,
    result: dict[str, Any],
    *,
    fetch: Callable[[Settings, str], dict[str, Any]] | None = None,
    force: bool = False,
) -> dict[str, Any] | None:
    """Fetch the secondary source, compare, mark observations.xsrc, log a run."""
    from storningsverket.adsb.ingest import process_payload

    primary = str(result.get("source") or "")
    secondary = secondary_for(primary, settings)
    if not secondary:
        return None
    if not force and not due(conn, settings, result["ts"]):
        return None
    fetch = fetch or fetch_secondary
    try:
        payload = fetch(settings, secondary)
        baselines = None
        if settings.flagging.baseline:
            from storningsverket.adsb.baseline import load_baselines

            baselines = load_baselines(
                conn, min_icao=settings.flagging.baseline_min_icao, min_type=settings.flagging.baseline_min_type
            )
        other = process_payload(payload, settings, secondary, baselines)
    except Exception as exc:  # noqa: BLE001
        conn.execute(
            "INSERT INTO crosscheck_runs (ts, primary_source, secondary_source, error) VALUES (?, ?, ?, ?)",
            (result["ts"], primary, secondary, str(exc)[:300]),
        )
        return {"ok": False, "error": str(exc), "secondary": secondary}
    dt = abs(_epoch(result["ts"]) - _epoch(other["ts"]))
    cmp = compare_snapshots(
        result["observations"], other["observations"], dt_s=dt,
        position_tolerance_km=settings.crosscheck.position_tolerance_km,
    )
    conn.executemany(
        "UPDATE observations SET xsrc = ?, xsrc_note = ? WHERE ts = ? AND icao = ?",
        [(1 if v["ok"] else 0, f"{secondary}: {v['reason']}", result["ts"], icao) for icao, v in cmp["per_icao"].items()],
    )
    conn.execute(
        """
        INSERT INTO crosscheck_runs (
            ts, primary_source, secondary_source, n_common, n_agree, n_disagree,
            n_deg_checked, n_deg_confirmed, dt_s
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            result["ts"], primary, secondary, cmp["n_common"], cmp["n_agree"], cmp["n_disagree"],
            cmp["n_deg_checked"], cmp["n_deg_confirmed"], dt,
        ),
    )
    for icao, v in cmp["per_icao"].items():
        for o in result["observations"]:
            if o.get("icao") == icao:
                o["xsrc"] = 1 if v["ok"] else 0
    out = {k: v for k, v in cmp.items() if k != "per_icao"}
    out.update({"ok": True, "secondary": secondary, "dt_s": dt})
    return out


def cross_source_term(aircraft: list[dict[str, Any]]) -> dict[str, Any]:
    """Share of degraded aircraft that the other source confirms (None if unchecked)."""
    checked = [a for a in aircraft if a.get("degraded") and a.get("xsrc") is not None]
    confirmed = sum(1 for a in checked if int(a["xsrc"]) == 1)
    return {
        "n_checked": len(checked),
        "n_confirmed": confirmed,
        "ratio": round(confirmed / len(checked), 3) if checked else None,
    }
