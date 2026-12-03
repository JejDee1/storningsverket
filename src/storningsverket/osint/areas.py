"""O2: LFV danger / restricted / TRA areas drawn as OSINT map tips (CC BY 4.0).

Live ICAO NOTAM text is still imported via the existing notam file drop / DB.
These AIP areas (firing, military, temporary reserved) are the free WFS layer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from datetime import datetime, timezone

from storningsverket.atc.sectors import WFS_URL, _headers, _stale

LAYERS = ("mais:DNGA", "mais:RSTA", "mais:TRA")
CREDIT = "Luftrumsdata: LFV (CC BY 4.0)"
TIP = "Tips, inte faktum. AIP-områden visar var verksamhet kan förekomma; de bevisar inte GNSS-störning."
DISCLAIMER = "Inte för navigering. Kartläggning är ungefärlig."


def _cache_dir(settings: Any) -> Path:
    return Path(settings.resolved_data_dir) / "osint" / "areas"


def _centroid(geom: dict[str, Any]) -> tuple[float, float] | None:
    coords: list[list[float]] = []

    def walk(node: Any) -> None:
        if not isinstance(node, (list, tuple)):
            return
        if len(node) >= 2 and isinstance(node[0], (int, float)) and isinstance(node[1], (int, float)):
            coords.append([float(node[0]), float(node[1])])
            return
        for x in node:
            walk(x)

    walk((geom or {}).get("coordinates"))
    if not coords:
        return None
    lon = sum(c[0] for c in coords) / len(coords)
    lat = sum(c[1] for c in coords) / len(coords)
    return lat, lon


def _fetch_layer(layer: str, client: httpx.Client) -> dict[str, Any]:
    url = (
        f"{WFS_URL}?service=WFS&version=2.0.0&request=GetFeature"
        f"&typeNames={layer}&outputFormat=application/json&srsName=EPSG:4326"
    )
    r = client.get(url)
    r.raise_for_status()
    return r.json()


def load_areas(
    settings: Any,
    *,
    force: bool = False,
    client: httpx.Client | None = None,
    now=None,
) -> dict[str, Any]:
    """Cached GeoJSON collection of DNGA/RSTA/TRA, refreshed per AIRAC (WEF+28 d)."""
    now = now or datetime.now(timezone.utc)
    folder = _cache_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    cache = folder / "areas.json"
    if cache.is_file() and not force:
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            now = now or datetime.now(timezone.utc)
            if not _stale({"wef": data.get("wef"), "fetched": data.get("fetched")}, now):
                return data
        except (OSError, ValueError):
            pass
    own = client is None
    client = client or httpx.Client(timeout=60.0, headers=_headers(settings), follow_redirects=True)
    features: list[dict[str, Any]] = []
    wef = None
    try:
        for layer in LAYERS:
            try:
                fc = _fetch_layer(layer, client)
            except Exception:
                continue
            for feat in fc.get("features") or []:
                props = dict(feat.get("properties") or {})
                typ = props.get("TYPEOFAREA") or layer.split(":")[-1]
                name = props.get("NAMEOFAREA") or props.get("LOCATION") or typ
                if not wef and props.get("WEF"):
                    wef = str(props.get("WEF"))
                c = _centroid(feat.get("geometry") or {})
                props.update({"layer": layer, "credit": CREDIT, "tip": True, "disclaimer": TIP})
                features.append({
                    "type": "Feature",
                    "properties": props,
                    "geometry": feat.get("geometry"),
                    "id": f"area-{typ}-{props.get('IDNR') or name}",
                })
                if c:
                    features[-1]["properties"]["lat"] = c[0]
                    features[-1]["properties"]["lon"] = c[1]
    finally:
        if own:
            client.close()
    data = {
        "type": "FeatureCollection",
        "features": features,
        "wef": wef,
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "credit": CREDIT,
        "disclaimer": DISCLAIMER,
        "attribution": CREDIT,
    }
    try:
        cache.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return data


def area_tips(data: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Turn area features into OSINT tip rows (firing / danger / TRA)."""
    out: list[dict[str, Any]] = []
    for feat in (data or {}).get("features") or []:
        p = feat.get("properties") or {}
        typ = (p.get("TYPEOFAREA") or "").upper()
        name = p.get("NAMEOFAREA") or p.get("LOCATION") or typ
        comment = (p.get("COMMENT_2") or p.get("COMMENT_1") or "").strip()
        out.append({
            "id": feat.get("id") or f"area-{name}",
            "kind": "notam_area",
            "title": f"{typ} {name}".strip(),
            "summary": comment[:400] or "AIP-område (fara, restriktion eller TRA).",
            "url": None,
            "source": CREDIT,
            "credit": CREDIT,
            "lat": p.get("lat"),
            "lon": p.get("lon"),
            "geometry": feat.get("geometry"),
            "tip": True,
            "disclaimer": TIP,
            "payload": {"type": typ, "upper": p.get("UPPER"), "lower": p.get("LOWER"), "wef": p.get("WEF")},
        })
    return out
