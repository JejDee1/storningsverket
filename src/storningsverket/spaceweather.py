"""NOAA SWPC planetary Kp (free JSON) — O4 display and F2 jam-assessment adjustment.

A raised Kp means geomagnetic activity that can degrade GNSS over a wide area.
That must not be reported as a local jammer: when Kp is at storm level and the
degradation is widespread, jamming alerts are stepped down. A tight local
cluster can still be a jammer even during a storm, so those keep their
priority and only get a note.
"""

from __future__ import annotations

import math
import time
from typing import Any

import httpx

from storningsverket.geo import haversine_m
from storningsverket.regions import region_of

KP_URL = "https://services.swpc.noaa.gov/json/planetary_k_index_1m.json"
SOURCE = "NOAA SWPC"
CREDIT = "Rymdväder: NOAA SWPC"
CACHE_SEC = 300.0
# G-scale: Kp 5 = G1, 6 = G2, 7 = G3, 8 = G4, 9 = G5
KP_STORM = 5.0
WIDESPREAD_HEXES = 8
WIDESPREAD_KM = 400.0

_CACHE: dict[str, Any] = {"t": 0.0, "data": None}
_TIP = "Tips, inte faktum. Rymdväder kan ge utbredd GNSS-degradering utan störsändare."


def _g_scale(kp: float | None) -> str | None:
    if kp is None:
        return None
    if kp >= 9:
        return "G5"
    if kp >= 8:
        return "G4"
    if kp >= 7:
        return "G3"
    if kp >= 6:
        return "G2"
    if kp >= 5:
        return "G1"
    return None


def parse_kp_payload(data: Any) -> dict[str, Any] | None:
    """Accept the 1-minute planetary Kp JSON list (or a pre-parsed last row)."""
    row = None
    if isinstance(data, list) and data:
        row = data[-1]
    elif isinstance(data, dict):
        row = data
    if not isinstance(row, dict):
        return None
    kp = row.get("kp_index")
    if kp is None:
        kp = row.get("estimated_kp") or row.get("Kp") or row.get("kp")
    try:
        kp_f = float(kp)
    except (TypeError, ValueError):
        return None
    est = row.get("estimated_kp")
    try:
        est_f = float(est) if est is not None else None
    except (TypeError, ValueError):
        est_f = None
    ts = str(row.get("time_tag") or row.get("time") or "")
    if ts and not ts.endswith("Z") and "T" in ts:
        ts = ts + "Z" if len(ts) == 19 else ts
    effective = est_f if est_f is not None else kp_f
    return {
        "kp": kp_f,
        "estimated_kp": est_f,
        "effective_kp": effective,
        "time": ts,
        "g_scale": _g_scale(effective),
        "source": SOURCE,
        "url": KP_URL,
        "credit": CREDIT,
        "storm": effective >= KP_STORM,
    }


def latest_kp(*, client: httpx.Client | None = None, now: float | None = None, ttl: float = CACHE_SEC) -> dict[str, Any] | None:
    """Cached fetch. ``client`` is injectable for tests. Never raises on network failure."""
    now = time.monotonic() if now is None else now
    cached = _CACHE.get("data")
    if cached is not None and now - float(_CACHE.get("t") or 0) < ttl:
        return cached
    own = client is None
    client = client or httpx.Client(timeout=12.0, headers={"User-Agent": "Storningsverket/Pejl-m26"}, follow_redirects=True)
    try:
        r = client.get(KP_URL)
        r.raise_for_status()
        parsed = parse_kp_payload(r.json())
    except Exception:
        return cached
    finally:
        if own:
            client.close()
    if parsed:
        _CACHE["t"] = now
        _CACHE["data"] = parsed
    return parsed


def clear_kp_cache() -> None:
    _CACHE["t"] = 0.0
    _CACHE["data"] = None


def is_widespread(hexes: list[dict[str, Any]]) -> bool:
    """True when red/yellow cells look like a wide (space-weather-like) pattern."""
    cells = [h for h in hexes if h.get("band") in ("red", "yellow") and h.get("h3_cell")]
    if len(cells) >= WIDESPREAD_HEXES:
        return True
    pts: list[tuple[float, float]] = []
    regions: set[str] = set()
    for h in cells:
        lat, lon = h.get("lat"), h.get("lon")
        if lat is None or lon is None:
            try:
                import h3
                lat, lon = h3.cell_to_latlng(h["h3_cell"])
            except Exception:
                continue
        pts.append((float(lat), float(lon)))
        regions.add(region_of(float(lat), float(lon)))
    if len(regions) >= 3:
        return True
    if len(pts) >= 2:
        span = 0.0
        for i, a in enumerate(pts):
            for b in pts[i + 1 :]:
                span = max(span, haversine_m(a[0], a[1], b[0], b[1]))
        if span / 1000.0 >= WIDESPREAD_KM:
            return True
    return False


def _step_down(priority: str) -> str:
    return {"P1": "P2", "P2": "P3", "P3": "P3"}.get(priority, priority)


def apply_space_weather(
    alerts: list[dict[str, Any]],
    hexes: list[dict[str, Any]],
    kp_info: dict[str, Any] | None,
    *,
    threshold: float = KP_STORM,
) -> list[dict[str, Any]]:
    """Downgrade widespread NIC-jamming alerts when Kp is at storm level (F2)."""
    if not kp_info or kp_info.get("effective_kp") is None:
        return alerts
    kp = float(kp_info["effective_kp"])
    if kp < threshold:
        return alerts
    widespread = is_widespread(hexes)
    g = kp_info.get("g_scale") or ""
    note = (
        f"Rymdväder Kp={kp:.1f}"
        + (f" ({g})" if g else "")
        + " (NOAA SWPC) kan ge utbredd GNSS-degradering."
    )
    out: list[dict[str, Any]] = []
    for a in alerts:
        b = dict(a)
        if b.get("alert_class") != "störning":
            out.append(b)
            continue
        sw = {"kp": kp, "g_scale": g, "url": KP_URL, "credit": CREDIT, "tip": _TIP, "widespread": widespread}
        if widespread or b.get("kind") == "aircraft":
            old = b.get("priority") or "P3"
            b["priority"] = _step_down(old)
            sw["adjusted"] = True
            sw["priority_before"] = old
            detail = (b.get("detail") or "").rstrip()
            b["detail"] = (detail + " " + note + " Larmnivån är nedgraderad för att minska falsklarm.").strip()
        else:
            sw["adjusted"] = False
            detail = (b.get("detail") or "").rstrip()
            b["detail"] = (detail + " " + note + " Mönstret är lokalt, så nivån behålls.").strip()
        b["space_weather"] = sw
        out.append(b)
    return out


def kp_tip(kp_info: dict[str, Any] | None) -> dict[str, Any] | None:
    """OSINT tip row for the panel (O4). Never presented as a fact about a jammer."""
    if not kp_info:
        return None
    kp = kp_info.get("effective_kp")
    if kp is None:
        return None
    g = kp_info.get("g_scale")
    title = f"Rymdväder Kp {float(kp):.1f}" + (f" ({g})" if g else "")
    level = "flag" if kp_info.get("storm") else "info"
    return {
        "id": f"kp-{kp_info.get('time') or 'latest'}",
        "kind": "kp",
        "title": title,
        "summary": (
            "Planetärt K-index från NOAA SWPC. Förhöjt Kp kan störa GNSS över stora områden "
            "och ska inte ensamt tas som tecken på en störsändare."
        ),
        "url": KP_URL,
        "source": SOURCE,
        "credit": CREDIT,
        "ts": kp_info.get("time"),
        "tip": True,
        "disclaimer": _TIP,
        "level": level,
        "payload": {"kp": kp, "g_scale": g, "storm": bool(kp_info.get("storm"))},
    }
