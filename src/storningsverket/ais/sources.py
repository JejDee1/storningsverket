"""Free AIS sources: Digitraffic REST, Kystverket TCP, optional aisstream.io."""

from __future__ import annotations

import socket
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from storningsverket.ais.decode import AisMessage, AisStreamDecoder
from storningsverket.config import Settings
from storningsverket.geo import haversine_m

DIGITRAFFIC_LOCATIONS = "https://meri.digitraffic.fi/api/ais/v1/locations"
DIGITRAFFIC_VESSELS = "https://meri.digitraffic.fi/api/ais/v1/vessels"
# Official docs: https://www.digitraffic.fi/en/marine-traffic/
# Instructions (gzip mandatory, Digitraffic-User, 60 req/min without header):
# https://www.digitraffic.fi/en/support/instructions/
# Licence: CC BY 4.0 (Fintraffic / Digitraffic).

KYSTVERKET_HOST = "153.44.253.27"
KYSTVERKET_PORT = 5631
# Official: https://www.kystverket.no/en/sea-transport-and-ports/ais/access-to-ais-data/
# Licence: NLOD (credit Kystverket). Open feed; fishing <15 m and leisure <45 m excluded.

AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"
# Docs: https://aisstream.io/documentation — free API key; see ais/aisstream.py.


DIGITRAFFIC_USER = "Storningsverket/Pejl m/26"


def _user_headers(settings: Settings) -> dict[str, str]:
    # Application nickname only — Digitraffic forbids PII in this header.
    return {
        "Digitraffic-User": DIGITRAFFIC_USER,
        "Accept-Encoding": "gzip",
        "User-Agent": settings.adsb.user_agent,
    }


def _in_radius(lat: float, lon: float, settings: Settings) -> bool:
    cov = getattr(settings, "coverage", None)
    if cov is not None and cov.enabled and cov.ais_follow and cov.bbox:
        (s_, w_), (n_, e_) = cov.bbox
        return s_ <= lat <= n_ and w_ <= lon <= e_
    radius_nm = settings.ais.radius_nm or settings.region.radius_nm
    radius_m = float(radius_nm) * 1852.0
    return haversine_m(settings.home.lat, settings.home.lon, lat, lon) <= radius_m


def _iso_from_ms(ms: int | None) -> str:
    if not ms:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def message_to_record(msg: AisMessage, source: str, ts: str | None = None) -> dict[str, Any] | None:
    if msg.lat is None or msg.lon is None:
        return None
    return {
        "ts": ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mmsi": msg.mmsi,
        "source": source,
        "name": msg.name,
        "ship_type": msg.ship_type,
        "lat": msg.lat,
        "lon": msg.lon,
        "sog": msg.sog,
        "cog": msg.cog,
        "heading": msg.heading,
        "nav_stat": msg.nav_stat,
        "callsign": msg.callsign,
        "imo": msg.imo,
        "destination": msg.destination,
    }


def fetch_digitraffic(settings: Settings, client: httpx.Client | None = None) -> list[dict[str, Any]]:
    """Latest Finnish AIS positions as a GeoJSON FeatureCollection, then radius filter."""
    own = client is None
    client = client or httpx.Client(timeout=30.0, headers=_user_headers(settings), follow_redirects=True)
    try:
        headers = _user_headers(settings)
        loc = client.get(DIGITRAFFIC_LOCATIONS, headers=headers)
        loc.raise_for_status()
        data = loc.json()
        names: dict[str, dict[str, Any]] = {}
        try:
            meta = client.get(DIGITRAFFIC_VESSELS, headers=headers)
            if meta.status_code == 200:
                body = meta.json()
                items = body if isinstance(body, list) else body.get("vessels") or body.get("features") or []
                for item in items:
                    props = item.get("properties") if isinstance(item, dict) and "properties" in item else item
                    if not isinstance(props, dict):
                        continue
                    mmsi = str(props.get("mmsi") or item.get("mmsi") or "")
                    if mmsi:
                        names[mmsi] = props
        except httpx.HTTPError:
            names = {}
        rows: list[dict[str, Any]] = []
        for feat in data.get("features") or []:
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates") or []
            props = feat.get("properties") or {}
            if len(coords) < 2:
                continue
            lon, lat = float(coords[0]), float(coords[1])
            if not _in_radius(lat, lon, settings):
                continue
            mmsi = str(props.get("mmsi") or feat.get("mmsi") or "")
            extra = names.get(mmsi) or {}
            ts_ms = props.get("timestampExternal")
            rows.append(
                {
                    "ts": _iso_from_ms(int(ts_ms) if ts_ms else None),
                    "mmsi": mmsi,
                    "source": "digitraffic",
                    "name": (extra.get("name") or extra.get("shipName") or "").strip() or None,
                    "ship_type": extra.get("type") or extra.get("shipType"),
                    "lat": lat,
                    "lon": lon,
                    "sog": props.get("sog"),
                    "cog": props.get("cog"),
                    "heading": props.get("heading") if props.get("heading") not in (511, None) else None,
                    "nav_stat": props.get("navStat"),
                    "callsign": (extra.get("callSign") or "").strip() or None,
                    "imo": str(extra.get("imo")) if extra.get("imo") else None,
                    "destination": (extra.get("destination") or "").strip() or None,
                }
            )
        return rows
    finally:
        if own:
            client.close()


def fetch_kystverket(settings: Settings, *, seconds: float | None = None) -> list[dict[str, Any]]:
    """Sample the open Kystverket NMEA TCP stream and keep position reports in range."""
    seconds = float(seconds if seconds is not None else settings.ais.kystverket_seconds)
    decoder = AisStreamDecoder()
    by_mmsi: dict[str, dict[str, Any]] = {}
    static: dict[str, AisMessage] = {}
    deadline = time.monotonic() + max(0.5, seconds)
    sock = socket.create_connection((KYSTVERKET_HOST, KYSTVERKET_PORT), timeout=8)
    try:
        sock.settimeout(1.0)
        buf = b""
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    text = line.decode("ascii", errors="ignore")
                except Exception:
                    continue
                msg = decoder.push_line(text)
                if not msg:
                    continue
                if msg.msg_type == 5 and msg.name:
                    static[msg.mmsi] = msg
                    if msg.mmsi in by_mmsi:
                        by_mmsi[msg.mmsi]["name"] = msg.name
                        by_mmsi[msg.mmsi]["ship_type"] = msg.ship_type
                        by_mmsi[msg.mmsi]["callsign"] = msg.callsign
                        by_mmsi[msg.mmsi]["imo"] = msg.imo
                        by_mmsi[msg.mmsi]["destination"] = msg.destination
                    continue
                rec = message_to_record(msg, "kystverket")
                if not rec:
                    continue
                if not _in_radius(rec["lat"], rec["lon"], settings):
                    continue
                if rec["mmsi"] in static:
                    rec["name"] = static[rec["mmsi"]].name
                    rec["ship_type"] = static[rec["mmsi"]].ship_type
                    rec["callsign"] = static[rec["mmsi"]].callsign
                    rec["imo"] = static[rec["mmsi"]].imo
                    rec["destination"] = static[rec["mmsi"]].destination
                by_mmsi[rec["mmsi"]] = rec
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return list(by_mmsi.values())


def fetch_aisstream(settings: Settings, *, seconds: float | None = None) -> list[dict[str, Any]]:
    """aisstream.io for the west coast. Kept for older imports; see ais/aisstream.py."""
    from storningsverket.ais.aisstream import fetch_aisstream_window

    return fetch_aisstream_window(settings, seconds=seconds if seconds is not None else settings.ais.aisstream_seconds)
