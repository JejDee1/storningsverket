"""v0.5.0 (c): editable list of known / suspected jammer sites (OSINT) and their use as a prior.

The list is a tip layer, never a fact: each site carries its sources and a confidence (hög / medel /
låg). It is stored in <data_dir>/jammer_sites.json (created from DEFAULT_SITES on first use) and can
be edited in the app (STÖRPLATSER, Shift+O) or in the file.

Prior: an automatic estimate's likelihood cells are multiplied by 1 + w·exp(-(d/r)²) around each
active site (w = 1.0 / 0.5 / 0.2 for hög / medel / låg, r = site radius + 20 km). Where the data put
no likelihood near a site, the prior changes nothing, so data always override the list. The prior
never raises an estimate's quality grade.
"""

from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path
from typing import Any

CONF_W = {"hög": 1.0, "medel": 0.5, "låg": 0.2}
KM_LAT = 110.574
_LOCK = threading.Lock()

DEFAULT_SITES: list[dict[str, Any]] = [
    {
        "id": "kgd-okunevo", "name": "Okunevo antennplats (Kaliningrad)", "lat": 54.8267, "lon": 19.9538, "radius_km": 3,
        "kind": "störning + vilseledning", "confidence": "hög", "status": "aktiv",
        "note": "TDOA-pejling från fyra stationer vid Gdańskbukten (apr–jun 2025) pekar hit med ca 1 km precision. "
                "Antennplatsen ligger nära en känd telekrigsenhet. Koordinat för antennfältet enligt öppna satellitbilder.",
        "sources": [
            {"title": "Defense News 2025-07-02: Researchers home in on origins of Russia's Baltic GPS jamming",
             "url": "https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/"},
            {"title": "B. Heubl (OSINT, LinkedIn 2025-07-27): koordinat och höjd för antennfältet vid Okunevo",
             "url": "https://www.linkedin.com/posts/benheubl_electronicwarfare-electronicwarfare-jam-activity-7355335009240543232-jVXc"},
            {"title": "Gattis, Cydejko, Akos: Baltic sea GNSS jamming and spoofing emitter detection and localization (GPS Solutions, 2026)",
             "url": "https://doi.org/10.1007/s10291-026-02061-5"},
        ],
    },
    {
        "id": "kgd-baltiysk", "name": "Baltijsk örlogshamn (Kaliningrad)", "lat": 54.64, "lon": 19.89, "radius_km": 6,
        "kind": "störning", "confidence": "medel", "status": "aktiv",
        "note": "Störning i mars 2025 pejlades till hamnområdet sydväst om Baltijsk (Östersjöflottans bas).",
        "sources": [
            {"title": "Defense News 2025-07-02",
             "url": "https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/"},
        ],
    },
    {
        "id": "spb-west", "name": "Väster om S:t Petersburg (Kronstadt–Primorsk)", "lat": 60.15, "lon": 29.2, "radius_km": 60,
        "kind": "störning", "confidence": "medel", "status": "aktiv",
        "note": "Analys av flygplanens radiohorisonter lägger störkällan väster om S:t Petersburg, i ett område med "
                "Kronstadt och oljehamnen Primorsk. Estlands och Finlands myndigheter anger S:t Petersburgsregionen som ursprung. "
                "Bara ett område, ingen punkt.",
        "sources": [
            {"title": "Defense News 2025-07-02",
             "url": "https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/"},
            {"title": "ERR News: Estonia, Finland warn vessels of 'significantly increased' navigation system interference",
             "url": "https://news.err.ee/1609724025/estonia-finland-warn-vessels-of-significantly-increased-navigation-system-interference"},
            {"title": "Traficom 2025-06-13: Finland and Estonia warn vessels in the Gulf of Finland",
             "url": "https://www.traficom.fi/en/news/finland-and-estonia-warn-vessels-gulf-finland-increase-gnss-disruptions"},
        ],
    },
    {
        "id": "spb-southwest", "name": "Sydväst om S:t Petersburg (mot Narva)", "lat": 59.55, "lon": 28.9, "radius_km": 70,
        "kind": "störning", "confidence": "låg", "status": "historisk",
        "note": "Tidigare (2024) läge enligt samma typ av horisontanalys. Källan har sedan troligen flyttats nordväst om staden.",
        "sources": [
            {"title": "Defense News 2025-07-02",
             "url": "https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/"},
        ],
    },
    {
        "id": "kola-pechenga", "name": "Petjenga-dalen (Kolahalvön)", "lat": 69.55, "lon": 31.2, "radius_km": 25,
        "kind": "störning", "confidence": "medel", "status": "aktiv",
        "note": "2018 spårades störningen mot Finnmark till ryska telekrigsförband i Petjenga, ca 20 km från gränsen. "
                "Nkom mäter störning från östlig riktning men anger ingen exakt plats.",
        "sources": [
            {"title": "The Barents Observer 2026-05-22: Norway boosts GPS jamming detection amid Russian escalation",
             "url": "https://www.thebarentsobserver.com/news/norway-boosts-gps-jamming-detection-amid-russian-escalation/451004"},
            {"title": "The Barents Observer 2026-03-12: Jamming now occurring at lower altitudes",
             "url": "https://www.thebarentsobserver.com/news/jamming-now-occurring-at-lower-altitudes/446780"},
            {"title": "Nkom, mätrapport GPS-störning Finnmark (sept 2017)",
             "url": "https://rntfnd.org/wp-content/uploads/Norway-Comms-Auth-Report-GPS-Jamming-Sept-2017.pdf"},
        ],
    },
    {
        "id": "kola-olenya", "name": "Olenja flygbas (Kolahalvön)", "lat": 68.15, "lon": 33.46, "radius_km": 40,
        "kind": "störning", "confidence": "låg", "status": "aktiv",
        "note": "Enligt uppgift omfattande störsystem runt flygbasen, troligen som skydd mot drönare. Utanför STV:s normala område.",
        "sources": [
            {"title": "The Barents Observer 2026-05-22",
             "url": "https://www.thebarentsobserver.com/news/norway-boosts-gps-jamming-detection-amid-russian-escalation/451004"},
            {"title": "The Barents Observer 2024-05-31: Intensified GPS jamming is side effect of Russia's self-protection of Kola bases",
             "url": "https://www.thebarentsobserver.com/security/intensified-gps-jamming-is-side-effect-of-russias-selfprotection-of-kola-bases/166119"},
        ],
    },
]

FIELDS = ("id", "name", "lat", "lon", "radius_km", "kind", "confidence", "status", "note", "sources", "updated")


def _path(settings: Any) -> Path:
    return Path(getattr(settings, "data_dir", "data")) / "jammer_sites.json"


def load(settings: Any) -> list[dict[str, Any]]:
    p = _path(settings)
    with _LOCK:
        if not p.exists():
            return [dict(s) for s in DEFAULT_SITES]
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return [s for s in (data.get("sites") if isinstance(data, dict) else data) or [] if isinstance(s, dict)]
        except (OSError, ValueError):
            return [dict(s) for s in DEFAULT_SITES]


def validate(site: dict[str, Any]) -> dict[str, Any]:
    """Clean one user-edited site; raises ValueError with a Swedish message."""
    out: dict[str, Any] = {}
    name = str(site.get("name") or "").strip()
    if not name:
        raise ValueError("namn saknas")
    try:
        lat, lon = float(site.get("lat")), float(site.get("lon"))
    except (TypeError, ValueError):
        raise ValueError(f"{name}: ogiltig position") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"{name}: position utanför jorden")
    try:
        r = float(site.get("radius_km") or 5)
    except (TypeError, ValueError):
        r = 5.0
    conf = str(site.get("confidence") or "låg").lower()
    if conf not in CONF_W:
        raise ValueError(f"{name}: säkerhet måste vara hög, medel eller låg")
    srcs = []
    for s in site.get("sources") or []:
        if isinstance(s, str):
            s = {"title": s, "url": s if s.startswith("http") else ""}
        url = str((s or {}).get("url") or "").strip()
        if url and not url.startswith(("https://", "http://")):
            raise ValueError(f"{name}: källänk måste börja med http(s)://")
        srcs.append({"title": str((s or {}).get("title") or url)[:240], "url": url[:500]})
    sid = str(site.get("id") or "").strip() or "egen-" + "".join(ch for ch in name.lower() if ch.isalnum())[:24]
    out.update({"id": sid[:48], "name": name[:120], "lat": round(lat, 5), "lon": round(lon, 5),
                "radius_km": round(max(0.5, min(r, 300.0)), 1), "kind": str(site.get("kind") or "störning")[:60],
                "confidence": conf, "status": "historisk" if str(site.get("status")) == "historisk" else "aktiv",
                "note": str(site.get("note") or "")[:1000], "sources": srcs,
                "updated": site.get("updated") or time.strftime("%Y-%m-%d")})
    return out


def save(settings: Any, sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    clean = [validate(s) for s in sites]
    ids = [s["id"] for s in clean]
    if len(set(ids)) != len(ids):
        raise ValueError("två platser har samma id")
    p = _path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "sites": clean}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    return clean


def _km(la1: float, lo1: float, la2: float, lo2: float) -> float:
    kx = 111.32 * math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((la2 - la1) * KM_LAT, (lo2 - lo1) * kx)


def apply_prior(est: dict[str, Any], sites: list[dict[str, Any]]) -> dict[str, Any]:
    """Re-weight est['cells'] by the site prior (in place) and note the nearest site."""
    active = [s for s in sites if s.get("status") != "historisk"]
    cells = est.get("cells") or []
    if active and cells:
        w, fmax = [], 1.0
        for c in cells:
            f = 1.0
            for s in active:
                r = float(s.get("radius_km") or 5) + 20.0
                d = _km(c["lat"], c["lon"], s["lat"], s["lon"])
                if d < 3 * r:
                    f += CONF_W.get(s.get("confidence"), 0.2) * math.exp(-(d / r) ** 2)
            w.append(c["p"] * f)
            fmax = max(fmax, f)
        tot = sum(w) or 1.0
        if fmax > 1.02:  # a site actually overlaps this estimate's likelihood surface
            step2 = None
            b = cells[0].get("bbox")
            if b:
                step2 = (b[3] - b[1]) * KM_LAT * (b[2] - b[0]) * 111.32 * math.cos(math.radians(cells[0]["lat"]))
            order = sorted(range(len(cells)), key=lambda i: -w[i])
            acc, a50, a90 = 0.0, None, None
            for k, i in enumerate(order):
                lvl = 50 if acc < 0.5 else 90 if acc < 0.9 else 99
                acc += w[i] / tot
                cells[i]["p"] = round(w[i] / tot, 6)
                cells[i]["hpd"] = lvl
                if step2 and a50 is None and acc >= 0.5:
                    a50 = round((k + 1) * step2, -2)
                if step2 and a90 is None and acc >= 0.9:
                    a90 = round((k + 1) * step2, -2)
            cells.sort(key=lambda c: -c["p"])
            pmax = cells[0]["p"] or 1.0
            for c in cells:
                c["rel"] = round(c["p"] / pmax, 4)
            try:
                from storningsverket.localize.ellipse import ellipse_from_cells

                est["ellipse"] = ellipse_from_cells(cells) or est.get("ellipse")
            except Exception:  # noqa: BLE001
                pass
            est["prior_applied"] = True
            if a50:
                est["area_50_km2_data"] = est.get("area_50_km2")
                est["area_50_km2"], est["area_90_km2"] = a50, a90 or est.get("area_90_km2")
    best = None
    r_est = math.sqrt(max(est.get("area_90_km2") or 0, 1) / math.pi)
    for s in sites:
        d = _km(est["lat"], est["lon"], s["lat"], s["lon"])
        if d <= max(50.0, r_est) + float(s.get("radius_km") or 0) and (best is None or d < best[0]):
            best = (d, s)
    if best:
        s = best[1]
        est["site"] = {"id": s["id"], "name": s["name"], "dist_km": round(best[0]), "confidence": s.get("confidence"),
                       "status": s.get("status")}
    return est


def geojson(sites: list[dict[str, Any]]) -> dict[str, Any]:
    feats = []
    for s in sites:
        ring = []
        r = float(s.get("radius_km") or 5)
        kx = 111.32 * max(0.2, math.cos(math.radians(s["lat"])))
        for i in range(49):
            a = i / 48 * 2 * math.pi
            ring.append([round(s["lon"] + r * math.sin(a) / kx, 5), round(s["lat"] + r * math.cos(a) / KM_LAT, 5)])
        props = {"id": s["id"], "name": s["name"], "confidence": s.get("confidence"), "status": s.get("status"),
                 "label": f"OSINT: {s['name']} ({s.get('confidence')}{', historisk' if s.get('status') == 'historisk' else ''})"}
        feats.append({"type": "Feature", "properties": {**props, "kind": "area"}, "geometry": {"type": "Polygon", "coordinates": [ring]}})
        feats.append({"type": "Feature", "properties": {**props, "kind": "point"}, "geometry": {"type": "Point", "coordinates": [s["lon"], s["lat"]]}})
    return {"type": "FeatureCollection", "features": feats}
