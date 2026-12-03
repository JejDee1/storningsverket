"""Assemble the OSINT panel and correlate tips with LARM by time and area."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from storningsverket.geo import haversine_m
from storningsverket.osint.areas import area_tips, load_areas
from storningsverket.osint.navtex import fetch_warnings
from storningsverket.osint.rss import fetch_feeds
from storningsverket.osint.x_search import search_recent
from storningsverket.spaceweather import kp_tip, latest_kp

CORRELATE_KM = 150.0
CORRELATE_HOURS = 12.0
DISCLAIMER = "Alla OSINT-poster är tips med källänk, inte faktum."


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    s = ts.strip().replace(" ", "T")
    for cand in (s, s.replace("Z", ""), s[:19] + "Z"):
        try:
            return datetime.fromisoformat(cand.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def correlate_tips(
    tips: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    *,
    radius_km: float = CORRELATE_KM,
    hours: float = CORRELATE_HOURS,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Attach related_alerts to each tip when time and (if present) area overlap."""
    now = now or datetime.now(timezone.utc)
    window = timedelta(hours=hours)
    out: list[dict[str, Any]] = []
    for tip in tips:
        t = dict(tip)
        t["related_alerts"] = []
        tts = _parse_ts(t.get("ts"))
        tlat, tlon = t.get("lat"), t.get("lon")
        related: list[str] = []
        for a in alerts:
            if a.get("alert_class") not in ("störning", "spoofing", None) and a.get("kind") not in (
                "hex", "aircraft", "spoof", "sensor_range", "jammer",
            ):
                # still allow any LARM-like alert with id/lat
                pass
            ats = _parse_ts(a.get("ts") or a.get("bucket_start"))
            if tts and ats and abs((tts - ats).total_seconds()) > window.total_seconds():
                continue
            if tts and not ats and abs((tts - now).total_seconds()) > window.total_seconds():
                continue
            alat, alon = a.get("lat"), a.get("lon")
            if tlat is not None and tlon is not None and alat is not None and alon is not None:
                if haversine_m(float(tlat), float(tlon), float(alat), float(alon)) / 1000.0 > radius_km:
                    continue
            elif tlat is not None and alat is None:
                # tip has a place, alert does not — still time-correlate only
                pass
            related.append(a.get("id") or a.get("title") or "alert")
        t["related_alerts"] = related[:12]
        t["correlated"] = bool(related)
        out.append(t)
    # Sort: correlated first, then flagged Kp, then recent
    out.sort(key=lambda x: (not x.get("correlated"), x.get("kind") != "kp" or x.get("level") != "flag", x.get("ts") or ""), reverse=False)
    return out


def collect_tips(
    settings: Any,
    *,
    alerts: list[dict[str, Any]] | None = None,
    conn=None,
    client: httpx.Client | None = None,
    x_token: str = "",
    include_areas: bool = True,
) -> dict[str, Any]:
    """Fetch free-source tips (and optional X) and correlate them with current LARM."""
    osint_cfg = getattr(settings, "osint", None)
    enabled = True if osint_cfg is None else bool(getattr(osint_cfg, "enabled", True))
    x_enabled = bool(getattr(osint_cfg, "x_enabled", False)) if osint_cfg is not None else False
    tips: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        kp = latest_kp(client=client)
        tip = kp_tip(kp)
        if tip:
            tips.append(tip)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"kp: {exc}")

    try:
        tips.extend(fetch_warnings(client=client))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"navtex: {exc}")

    try:
        feeds = list(getattr(osint_cfg, "rss_feeds", None) or [])
        tips.extend(fetch_feeds(feeds or None, client=client))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"rss: {exc}")

    if include_areas:
        try:
            areas = load_areas(settings, client=client)
            # Do not dump every AIP area into the panel — only those near an alert, plus a count.
            all_areas = area_tips(areas)
            if alerts:
                near = correlate_tips(all_areas, alerts)
                tips.extend([t for t in near if t.get("correlated")])
            else:
                tips.append({
                    "id": "areas-summary",
                    "kind": "notam_area",
                    "title": f"{len(all_areas)} AIP-områden (fara/restriktion/TRA) från LFV",
                    "summary": "Visas på kartan när OSINT-lagret är på. Tips, inte faktum.",
                    "source": "Luftrumsdata: LFV (CC BY 4.0)",
                    "credit": "Luftrumsdata: LFV (CC BY 4.0)",
                    "tip": True,
                    "disclaimer": "Inte för navigering.",
                    "payload": {"n": len(all_areas)},
                })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"areas: {exc}")

    if conn is not None:
        try:
            from storningsverket.db import list_notams
            from storningsverket.notam.correlate import correlate as corr_notam
            from storningsverket.db import latest_hexes
            notams = list_notams(conn)
            hexes = latest_hexes(conn)
            cor = {c.get("notam_id") or c.get("id") for c in corr_notam(notams, hexes)}
            for n in notams:
                # Only GNSS-related NOTAMs are OSINT tips; the hundreds of routine
                # aerodrome/obstacle NOTAMs in the Baltic FIRs would drown them.
                if not n.get("gnss_related"):
                    continue
                nid = n.get("notam_id") or n.get("id") or n.get("q") or ""
                text = n.get("text") or n.get("body") or ""
                tips.append({
                    "id": f"notam-{nid}",
                    "kind": "notam",
                    "title": f"NOTAM {nid} {((n.get('location') or '').split() or [''])[0]}".strip(),
                    "summary": text[:400],
                    "url": None,
                    "source": n.get("source") or "NOTAM",
                    "lat": n.get("lat"),
                    "lon": n.get("lon"),
                    "ts": n.get("start") or n.get("created"),
                    "tip": True,
                    "disclaimer": "Tips från NOTAM, inte faktum. Korrelation i tid/yta är ett sammanträffande.",
                    "correlated": nid in cor or bool(n.get("id") in cor),
                })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"notam: {exc}")

    if x_enabled and x_token:
        try:
            tips.extend(search_recent(x_token, client=client))
        except Exception as exc:  # noqa: BLE001
            # already redacted inside search_recent
            errors.append(f"x: {exc}")

    if alerts:
        tips = correlate_tips(tips, alerts)
    else:
        for t in tips:
            t.setdefault("related_alerts", [])
            t.setdefault("correlated", False)

    return {
        "enabled": enabled,
        "x_enabled": bool(x_enabled and x_token),
        "x_configured": bool(x_token),
        "disclaimer": DISCLAIMER,
        "tips": tips,
        "n": len(tips),
        "errors": errors,
    }
