"""Normalize airplanes.live / adsb.lol / readsb aircraft objects to one schema."""

from __future__ import annotations

from typing import Any


def _alt_baro(value: Any) -> float | None:
    if value is None:
        return None
    if value == "ground":
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _trim(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def extract_aircraft_list(payload: dict[str, Any]) -> list[dict[str, Any]]:
    if isinstance(payload.get("ac"), list):
        return payload["ac"]
    if isinstance(payload.get("aircraft"), list):
        return payload["aircraft"]
    return []


def payload_timestamp(payload: dict[str, Any]) -> float | None:
    now = payload.get("now")
    if now is None:
        return None
    try:
        value = float(now)
    except (TypeError, ValueError):
        return None
    # airplanes.live / adsbexchange v2: milliseconds; readsb aircraft.json: seconds
    if value > 1e12:
        return value / 1000.0
    if value > 1e10:
        return value / 1000.0
    return value


def normalize_aircraft(raw: dict[str, Any], *, source: str, ts_iso: str) -> dict[str, Any]:
    last = raw.get("lastPosition") or {}
    lat = raw.get("lat")
    lon = raw.get("lon")
    if lat is None or lon is None:
        lat = last.get("lat")
        lon = last.get("lon")
    icao = str(raw.get("hex") or "").strip().lower()
    return {
        "ts": ts_iso,
        "icao": icao,
        "source": source,
        "msg_type": _trim(raw.get("type")),
        "flight": _trim(raw.get("flight")),
        "lat": float(lat) if lat is not None else None,
        "lon": float(lon) if lon is not None else None,
        "alt_baro": _alt_baro(raw.get("alt_baro")),
        "gs": _as_float(raw.get("gs")),
        "track": _as_float(raw.get("track")),
        "ac_type": _trim(raw.get("t")),
        "reg": _trim(raw.get("r")),
        "ac_desc": _trim(raw.get("desc")),
        "operator": _trim(raw.get("ownOp")),
        "squawk": _trim(raw.get("squawk")),
        "category": _trim(raw.get("category")),
        "db_flags": _as_int(raw.get("dbFlags")),  # adsb.fi / airplanes.live: bit 0 = military
        "nic": _as_int(raw.get("nic") if raw.get("nic") is not None else last.get("nic")),
        "nac_p": _as_int(raw.get("nac_p")),
        "sil": _as_int(raw.get("sil")),
        "rc": _as_int(raw.get("rc") if raw.get("rc") is not None else last.get("rc")),
        "gps_ok_before": _as_float(raw.get("gpsOkBefore") or raw.get("gps_ok_before")),
        "gps_ok_lat": _as_float(raw.get("gpsOkLat") or raw.get("gps_ok_lat")),
        "gps_ok_lon": _as_float(raw.get("gpsOkLon") or raw.get("gps_ok_lon")),
        "seen_pos": _as_float(raw.get("seen_pos")),
        "mlat": raw.get("mlat") or [],
        "tisb": raw.get("tisb") or [],
        "hex_raw": icao,
    }


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
