"""Swedish ATC sectors, TMA and CTR from LFV Digital AIM WFS (CC BY 4.0).

Layers (GeoJSON, EPSG:4326): mais:ATCCS_ESMM, mais:ATCCS_ESOS, mais:TMAS, mais:CTR
at https://daim.lfv.se/geoserver/wfs. Cached under <data_dir>/atc/ and refreshed
when the product's WEF (AIRAC effective date) plus 28 days has passed.

Frequencies come from a maintained table (data/atc_radio.csv), not from the WFS.
A LYSSNA flag means the channel is on Flygradio Live's published list — the
button opens https://flygradiolive.se/ in the browser; streams are never embedded.
Not for navigation; radio mapping is approximate.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("stv.atc")

WFS_URL = "https://daim.lfv.se/geoserver/wfs"
LAYERS = ("mais:ATCCS_ESMM", "mais:ATCCS_ESOS", "mais:TMAS", "mais:CTR")
ATTRIBUTION = "Luftrumsdata: LFV (CC BY 4.0)"
RADIO_ATTRIBUTION = "Radio: Flygradio Live"
LISTEN_URL = "https://flygradiolive.se/"
DISCLAIMER = "Inte för navigering. Radiofrekvenser och koppling till sektor är ungefärliga."
AIRAC_DAYS = 28
_DATA = Path(__file__).resolve().parent.parent / "data" / "atc_radio.csv"


@lru_cache(maxsize=1)
def radio_table() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with _DATA.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            freqs = [x.strip() for x in (r.get("freqs") or "").split(";") if x.strip()]
            rows.append({
                "icao": (r.get("icao") or "").strip().upper(),
                "role": (r.get("role") or "").strip().upper(),
                "call": (r.get("call") or "").strip(),
                "freqs": freqs,
                "listen": (r.get("listen") or "").strip() in ("1", "true", "ja"),
                "notes": (r.get("notes") or "").strip(),
            })
    return rows


def radio_for(icao: str | None, typ: str | None, name: str | None = None) -> list[dict[str, Any]]:
    """Matching radio channels for a WFS feature. ACC/TMA/CTR pick ACC/APP/TWR rows."""
    icao = (icao or "").strip().upper()
    typ_u = (typ or "").upper()
    name_u = (name or "").upper()
    want = []
    if typ_u in ("ACCS", "ACC") or (icao in ("ESMM", "ESOS") and "CTR" not in name_u and "TMA" not in name_u):
        want.append("ACC")
    if typ_u in ("TMAS", "TMA") or "TMA" in name_u:
        want.append("APP")
    if typ_u == "CTR" or "CTR" in name_u:
        want.append("TWR")
    if not want:
        want = ["TWR", "APP", "ACC"]
    out = []
    for row in radio_table():
        if row["icao"] != icao:
            continue
        if row["role"] not in want:
            continue
        out.append(row)
    return out


def _cache_dir(settings: Any) -> Path:
    return Path(settings.resolved_data_dir) / "atc"


def _headers(settings: Any | None = None) -> dict[str, str]:
    ua = "Storningsverket/Pejl-m26 (+https://github.com/JejDee1/storningsverket)"
    if settings is not None:
        ua = getattr(getattr(settings, "adsb", None), "user_agent", None) or ua
    return {"User-Agent": ua, "Accept": "application/json"}


def _fetch_layer(layer: str, client: httpx.Client) -> dict[str, Any]:
    r = client.get(
        WFS_URL,
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": layer,
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
        },
        timeout=60.0,
    )
    r.raise_for_status()
    data = r.json()
    if data.get("type") != "FeatureCollection":
        raise RuntimeError(f"LFV WFS {layer} gav inte GeoJSON")
    return data


def _normalize(layer: str, feat: dict[str, Any]) -> dict[str, Any]:
    p = feat.get("properties") or {}
    geom = feat.get("geometry") or {}
    name = p.get("NAMEOFAREA") or p.get("LOCATION") or ""
    typ = p.get("TYPEOFAREA") or layer.split(":")[-1]
    icao = (p.get("POSITIONINDICATOR") or "").strip().upper() or None
    if icao == "ES S":  # two Stockholm CTR sub-sectors in the WFS lack a full ICAO
        icao = "ESSA"
    return {
        "type": "Feature",
        "id": feat.get("id") or p.get("IDNR"),
        "properties": {
            "layer": layer,
            "typ": typ,
            "name": name,
            "icao": icao,
            "upper": p.get("UPPER") or "",
            "lower": p.get("LOWER") or "",
            "wef": p.get("WEF") or "",
            "operator": p.get("NAMEOFOPERATOR") or "",
            "radio": [
                {
                    "icao": r["icao"],
                    "role": r["role"],
                    "call": r["call"],
                    "freqs": r["freqs"],
                    "listen": r["listen"],
                }
                for r in radio_for(icao, typ, name)
            ],
        },
        "geometry": geom,
    }


def _wef_from(features: list[dict[str, Any]]) -> str | None:
    wefs = [f["properties"].get("wef") for f in features if f["properties"].get("wef")]
    return max(wefs) if wefs else None


def _stale(meta: dict[str, Any], now: datetime) -> bool:
    wef = meta.get("wef")
    try:
        start = date.fromisoformat(wef) if wef else None
    except ValueError:
        start = None
    if start is None:
        fetched = meta.get("fetched")
        try:
            start = datetime.fromisoformat(fetched.replace("Z", "+00:00")).date() if fetched else date.min
        except ValueError:
            return True
    return now.date() >= start + timedelta(days=AIRAC_DAYS)


def load_sectors(
    settings: Any,
    *,
    client: httpx.Client | None = None,
    force: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a FeatureCollection with radio attached. Uses the cache when fresh."""
    now = now or datetime.now(timezone.utc)
    root = _cache_dir(settings)
    root.mkdir(parents=True, exist_ok=True)
    cache_path = root / "sectors.geojson"
    meta_path = root / "meta.json"
    meta: dict[str, Any] = {}
    if meta_path.is_file() and cache_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            meta = {}
    use_cache = cache_path.is_file() and meta and not force and not _stale(meta, now)
    if use_cache:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        data["meta"] = {**meta, "cached": True, "attribution": ATTRIBUTION, "radio": RADIO_ATTRIBUTION,
                        "disclaimer": DISCLAIMER, "listen_url": LISTEN_URL}
        return data

    own = client is None
    client = client or httpx.Client(timeout=60.0, headers=_headers(settings), follow_redirects=True)
    features: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        for layer in LAYERS:
            try:
                raw = _fetch_layer(layer, client)
                for feat in raw.get("features") or []:
                    features.append(_normalize(layer, feat))
            except Exception as exc:  # noqa: BLE001 — one layer must not drop the cache of others
                errors.append(f"{layer}: {type(exc).__name__}")
                log.warning("LFV WFS %s misslyckades: %s", layer, exc)
    finally:
        if own:
            client.close()

    if not features:
        if cache_path.is_file():
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            data["meta"] = {**meta, "cached": True, "stale": True, "error": "; ".join(errors) or "ingen data",
                            "attribution": ATTRIBUTION, "radio": RADIO_ATTRIBUTION,
                            "disclaimer": DISCLAIMER, "listen_url": LISTEN_URL}
            return data
        return {
            "type": "FeatureCollection",
            "features": [],
            "meta": {
                "cached": False, "error": "; ".join(errors) or "ingen data",
                "attribution": ATTRIBUTION, "radio": RADIO_ATTRIBUTION,
                "disclaimer": DISCLAIMER, "listen_url": LISTEN_URL,
            },
        }

    wef = _wef_from(features)
    meta = {
        "wef": wef,
        "n": len(features),
        "fetched": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "layers": list(LAYERS),
        "errors": errors,
    }
    data = {"type": "FeatureCollection", "features": features, "meta": meta}
    cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    data["meta"] = {**meta, "cached": False, "attribution": ATTRIBUTION, "radio": RADIO_ATTRIBUTION,
                    "disclaimer": DISCLAIMER, "listen_url": LISTEN_URL}
    return data
