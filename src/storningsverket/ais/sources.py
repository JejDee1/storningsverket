"""Free AIS sources: Digitraffic REST, Kystverket TCP, optional aisstream.io."""

from __future__ import annotations

import json
import os
import socket
import ssl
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
# Docs: https://aisstream.io/documentation — API key required; optional here.


def _user_headers(settings: Settings) -> dict[str, str]:
    # Application nickname only — Digitraffic forbids PII in this header.
    return {
        "Digitraffic-User": settings.adsb.user_agent.split()[0],
        "Accept-Encoding": "gzip",
        "User-Agent": settings.adsb.user_agent,
    }


def _in_radius(lat: float, lon: float, settings: Settings) -> bool:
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
                    continue
                rec = message_to_record(msg, "kystverket")
                if not rec:
                    continue
                if not _in_radius(rec["lat"], rec["lon"], settings):
                    continue
                if rec["mmsi"] in static:
                    rec["name"] = static[rec["mmsi"]].name
                    rec["ship_type"] = static[rec["mmsi"]].ship_type
                by_mmsi[rec["mmsi"]] = rec
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return list(by_mmsi.values())


def fetch_aisstream(settings: Settings, *, seconds: float | None = None) -> list[dict[str, Any]]:
    """Optional aisstream.io WebSocket (requires API key). Stdlib-only client."""
    import base64
    import os as _os

    key = settings.ais.aisstream_key or _os.environ.get("STV_AISSTREAM_KEY") or ""
    if not key:
        return []
    seconds = float(seconds if seconds is not None else min(8.0, settings.ais.kystverket_seconds))
    radius_nm = settings.ais.radius_nm or settings.region.radius_nm
    # rough bounding box (~1 deg lat = 60 nm)
    dlat = (radius_nm / 60.0) + 0.2
    dlon = (radius_nm / (60.0 * max(0.2, abs(__import__("math").cos(__import__("math").radians(settings.home.lat)))))) + 0.2
    box = [
        [settings.home.lat + dlat, settings.home.lon - dlon],
        [settings.home.lat - dlat, settings.home.lon + dlon],
    ]
    raw_key = _os.urandom(16)
    b64_key = base64.b64encode(raw_key).decode("ascii")
    host = "stream.aisstream.io"
    path = "/v0/stream"
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {b64_key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    ).encode("ascii")
    ctx = ssl.create_default_context()
    sock = ctx.wrap_socket(socket.create_connection((host, 443), timeout=10), server_hostname=host)
    rows: list[dict[str, Any]] = []
    try:
        sock.sendall(req)
        header = b""
        while b"\r\n\r\n" not in header:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("aisstream handshake closed")
            header += chunk
        head, _, rest = header.partition(b"\r\n\r\n")
        if b"101" not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"aisstream handshake failed: {head.split(b'\r')[0]!r}")
        sub = json.dumps(
            {
                "APIKey": key,
                "BoundingBoxes": [box],
                "FilterMessageTypes": [
                    "PositionReport",
                    "StandardClassBPositionReport",
                    "ExtendedClassBPositionReport",
                ],
            }
        ).encode("utf-8")
        sock.sendall(_ws_mask_frame(sub))
        sock.settimeout(1.0)
        deadline = time.monotonic() + max(1.0, seconds)
        buf = rest
        while time.monotonic() < deadline:
            try:
                chunk = sock.recv(8192)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
            frames, buf = _ws_extract_texts(buf)
            for text in frames:
                try:
                    ev = json.loads(text)
                except json.JSONDecodeError:
                    continue
                rec = _aisstream_record(ev)
                if rec and _in_radius(rec["lat"], rec["lon"], settings):
                    rows.append(rec)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    # unique by mmsi, last wins
    uniq: dict[str, dict[str, Any]] = {}
    for rec in rows:
        uniq[rec["mmsi"]] = rec
    return list(uniq.values())


def _ws_mask_frame(payload: bytes) -> bytes:
    import os as _os

    mask = _os.urandom(4)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    n = len(payload)
    if n < 126:
        hdr = bytes([0x81, 0x80 | n])
    elif n < 65536:
        hdr = bytes([0x81, 0x80 | 126]) + n.to_bytes(2, "big")
    else:
        hdr = bytes([0x81, 0x80 | 127]) + n.to_bytes(8, "big")
    return hdr + mask + masked


def _ws_extract_texts(buf: bytes) -> tuple[list[str], bytes]:
    out: list[str] = []
    while len(buf) >= 2:
        b1, b2 = buf[0], buf[1]
        opcode = b1 & 0x0F
        masked = b2 & 0x80
        n = b2 & 0x7F
        idx = 2
        if n == 126:
            if len(buf) < 4:
                break
            n = int.from_bytes(buf[2:4], "big")
            idx = 4
        elif n == 127:
            if len(buf) < 10:
                break
            n = int.from_bytes(buf[2:10], "big")
            idx = 10
        if masked:
            if len(buf) < idx + 4 + n:
                break
            mask = buf[idx : idx + 4]
            idx += 4
            data = bytes(buf[idx + i] ^ mask[i % 4] for i in range(n))
        else:
            if len(buf) < idx + n:
                break
            data = buf[idx : idx + n]
        buf = buf[idx + n :]
        if opcode == 0x1:
            out.append(data.decode("utf-8", errors="replace"))
        elif opcode == 0x8:
            break
    return out, buf


def _aisstream_record(ev: dict[str, Any]) -> dict[str, Any] | None:
    meta = ev.get("MetaData") or {}
    msg = ev.get("Message") or {}
    body = None
    for key in ("PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"):
        if key in msg:
            body = msg[key]
            break
    lat = meta.get("Latitude")
    lon = meta.get("Longitude")
    if body:
        lat = body.get("Latitude", lat)
        lon = body.get("Longitude", lon)
    if lat is None or lon is None:
        return None
    mmsi = str(meta.get("MMSI") or (body or {}).get("UserID") or "")
    if not mmsi:
        return None
    return {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mmsi": mmsi,
        "source": "aisstream",
        "name": (meta.get("ShipName") or "").strip() or None,
        "ship_type": None,
        "lat": float(lat),
        "lon": float(lon),
        "sog": (body or {}).get("Sog"),
        "cog": (body or {}).get("Cog"),
        "heading": (body or {}).get("TrueHeading") if (body or {}).get("TrueHeading") not in (511, None) else None,
        "nav_stat": (body or {}).get("NavigationalStatus"),
    }
