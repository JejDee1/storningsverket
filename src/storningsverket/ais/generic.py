"""Generic own AIS feed (any JSON over HTTP or WebSocket).

Accepts the shapes most free AIS tools emit: a list of vessels, {"vessels": [...]},
{"data": [...]}, a GeoJSON FeatureCollection, aisstream-style
{"MetaData": {...}, "Message": {"PositionReport": {...}}}, AISHub-style rows,
or single NMEA lines ("!AIVDM,...") in WebSocket text frames.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

_KEYS = {
    "mmsi": ("mmsi", "MMSI", "UserID", "userid", "user_id"),
    "lat": ("lat", "LAT", "latitude", "Latitude", "LATITUDE"),
    "lon": ("lon", "LON", "lng", "longitude", "Longitude", "LONGITUDE"),
    "sog": ("sog", "SOG", "speed", "Sog", "speedOverGround"),
    "cog": ("cog", "COG", "course", "Cog", "courseOverGround"),
    "heading": ("heading", "HEADING", "TrueHeading", "trueHeading", "hdg"),
    "name": ("name", "NAME", "shipname", "ShipName", "vesselName"),
    "nav_stat": ("nav_stat", "navstat", "NAVSTAT", "NavigationalStatus", "navStat"),
    "ship_type": ("ship_type", "type", "TYPE", "shipType", "Type"),
}


def _first(d: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def _num(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def record_from_obj(obj: dict[str, Any], source: str, ts: str | None = None) -> dict[str, Any] | None:
    if not isinstance(obj, dict):
        return None
    d = dict(obj)
    if isinstance(d.get("properties"), dict):  # GeoJSON feature
        props = dict(d["properties"])
        geom = d.get("geometry") or {}
        if isinstance(geom, dict) and geom.get("type") == "Point":
            c = geom.get("coordinates") or [None, None]
            props.setdefault("lon", c[0])
            props.setdefault("lat", c[1])
        if "mmsi" not in props and d.get("mmsi"):
            props["mmsi"] = d["mmsi"]
        d = props
    if isinstance(d.get("Message"), dict):  # aisstream-style
        meta = d.get("MetaData") or {}
        msg = next((v for v in d["Message"].values() if isinstance(v, dict)), {})
        d = {**msg, **{k: v for k, v in meta.items() if k in ("MMSI", "ShipName", "latitude", "longitude")}}
    mmsi = _first(d, _KEYS["mmsi"])
    lat, lon = _num(_first(d, _KEYS["lat"])), _num(_first(d, _KEYS["lon"]))
    if mmsi is None or lat is None or lon is None:
        return None
    # AISHub raw units (1/600000 degree) when the values are obviously not degrees
    if abs(lat) > 90 or abs(lon) > 180:
        lat, lon = lat / 600000.0, lon / 600000.0
        if abs(lat) > 90 or abs(lon) > 180:
            return None
    if lat == 91 or lon == 181:
        return None
    sog = _num(_first(d, _KEYS["sog"]))
    if sog is not None and sog >= 102.3:
        sog = None
    hd = _num(_first(d, _KEYS["heading"]))
    nav = _first(d, _KEYS["nav_stat"])
    st = _first(d, _KEYS["ship_type"])
    name = _first(d, _KEYS["name"])
    return {
        "ts": ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mmsi": str(int(float(mmsi))) if str(mmsi).replace(".", "", 1).isdigit() else str(mmsi),
        "source": source,
        "name": str(name).strip()[:40] if name else None,
        "ship_type": int(_num(st)) if _num(st) is not None else None,
        "lat": lat, "lon": lon,
        "sog": sog, "cog": _num(_first(d, _KEYS["cog"])),
        "heading": int(hd) if hd is not None and hd < 360 else None,
        "nav_stat": int(_num(nav)) if _num(nav) is not None else None,
    }


def records_from_payload(payload: Any, source: str) -> list[dict[str, Any]]:
    items: Any = payload
    if isinstance(payload, dict):
        if payload.get("type") == "FeatureCollection":
            items = payload.get("features") or []
        elif "Message" in payload or any(k in payload for k in _KEYS["mmsi"]):
            items = [payload]
        else:
            items = next((payload[k] for k in ("vessels", "data", "ships", "items", "results", "features") if isinstance(payload.get(k), list)), [])
    if isinstance(items, list) and len(items) == 2 and isinstance(items[0], dict) and isinstance(items[1], list):
        items = items[1]  # AISHub JSON: [header, rows]
    out = []
    for it in items if isinstance(items, list) else []:
        rec = record_from_obj(it, source)
        if rec:
            out.append(rec)
    return out
