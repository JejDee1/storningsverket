#!/usr/bin/env python3
"""Sensor simulator for Störningsverket: real wire formats from fake receivers.

Emits what readsb / dump1090 / AIS-catcher send, so the app's own-sensor inputs can be tested
end to end without hardware:

  * BEAST binary (TCP, like readsb port 30005): DF17 Mode S frames with valid CRC -
    identification (TC 4), airborne position (CPR even/odd, TC 11 = NIC 8 or TC 18 = NIC 0),
    velocity (TC 19) and operational status (TC 31, NACp).
  * SBS / BaseStation CSV (TCP, port 30003): MSG,1 / MSG,3 / MSG,4.
  * readsb JSON (HTTP, /data/aircraft.json).
  * AIS NMEA 0183 !AIVDM over TCP and UDP: types 1, 2, 3, 5 (two-part), 18 and 24 A/B.
  * Generic own AIS as JSON over HTTP (/ais/ships.json) and over WebSocket (JSON + NMEA frames).
  * u-blox GNSS over TCP: NMEA GGA/RMC/GSV mixed with UBX NAV-PVT, NAV-SAT, MON-HW and MON-RF.
    Every 60 s the GNSS sensor near the "jammed" area loses fix for 20 s: C/N0 falls,
    jamInd rises and jamming state goes critical.

Targets move. Fault cases: a sensor that drops and comes back, garbage on the wire, a port
with nothing behind it, real aircraft mirrored from adsb.fi (duplicates the network also sees),
and a "jammed" area where every aircraft reports NIC 0 / NACp 0.

Usage:
  python scripts/sim_sensors.py serve [--minutes 10] [--no-mirror]      # run the fake receivers
  python scripts/sim_sensors.py sensors                                  # sensor list (JSON) for the app
  python scripts/sim_sensors.py check http://127.0.0.1:8000/ [--apply]   # verify the app sees it
  python scripts/sim_sensors.py run http://127.0.0.1:8000/ [--minutes 3] # serve + apply + check

Only the Python standard library is used. Nothing here needs a key.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import socket
import socketserver
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# ---------------------------------------------------------------- Mode S / ADS-B encoder
_GEN = 0x1FFF409
_CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"


def modes_crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= _GEN
    return crc & 0xFFFFFF


def df17(icao: str, me: int) -> bytes:
    head = bytes([0x8D]) + bytes.fromhex(icao) + me.to_bytes(7, "big")
    return head + modes_crc(head).to_bytes(3, "big")


def _put(me: int, start: int, n: int, value: int) -> int:
    """Set ME bits start..start+n-1 (1-indexed, 56-bit field)."""
    shift = 56 - (start + n - 1)
    return me | ((value & ((1 << n) - 1)) << shift)


def me_ident(callsign: str, tc: int = 4, cat: int = 3) -> int:
    me = _put(0, 1, 5, tc)
    me = _put(me, 6, 3, cat)
    cs = (callsign.upper() + "        ")[:8]
    for i, ch in enumerate(cs):
        idx = _CHARSET.find(ch) if ch != "#" else 0
        me = _put(me, 9 + 6 * i, 6, max(idx, 0) if ch != " " else 32)
    return me


def _nl(lat: float) -> int:
    if lat == 0:
        return 59
    if abs(lat) >= 87:
        return 1 if abs(lat) > 87 else 2
    a = 1 - math.cos(math.pi / 30)
    b = math.cos(math.pi / 180 * abs(lat)) ** 2
    return int(math.floor(2 * math.pi / math.acos(1 - a / b)))


def cpr_encode(lat: float, lon: float, odd: bool) -> tuple[int, int]:
    i = 1 if odd else 0
    dlat = 360.0 / (60 - i)
    yz = math.floor(131072 * ((lat % dlat) / dlat) + 0.5)
    rlat = dlat * (yz / 131072 + math.floor(lat / dlat))
    ni = max(_nl(rlat) - i, 1)
    dlon = 360.0 / ni
    xz = math.floor(131072 * ((lon % dlon) / dlon) + 0.5)
    return yz & 0x1FFFF, xz & 0x1FFFF


def me_position(lat: float, lon: float, alt_ft: float, odd: bool, tc: int = 11) -> int:
    me = _put(0, 1, 5, tc)
    n = int(round((alt_ft + 1000) / 25))
    code = ((n & 0x7F0) << 1) | 0x10 | (n & 0xF)
    me = _put(me, 9, 12, code)
    me = _put(me, 22, 1, 1 if odd else 0)
    yz, xz = cpr_encode(lat, lon, odd)
    me = _put(me, 23, 17, yz)
    return _put(me, 40, 17, xz)


def me_velocity(gs_kt: float, track_deg: float, vr_fpm: float = 0.0) -> int:
    ve = gs_kt * math.sin(math.radians(track_deg))
    vn = gs_kt * math.cos(math.radians(track_deg))
    me = _put(0, 1, 5, 19)
    me = _put(me, 6, 3, 1)
    me = _put(me, 14, 1, 1 if ve < 0 else 0)
    me = _put(me, 15, 10, int(round(abs(ve))) + 1)
    me = _put(me, 25, 1, 1 if vn < 0 else 0)
    me = _put(me, 26, 10, int(round(abs(vn))) + 1)
    me = _put(me, 37, 1, 1 if vr_fpm < 0 else 0)
    return _put(me, 38, 9, int(round(abs(vr_fpm) / 64)) + 1)


def me_opstatus(nac_p: int, sil: int = 3, version: int = 2) -> int:
    me = _put(0, 1, 5, 31)
    me = _put(me, 6, 3, 0)
    me = _put(me, 41, 3, version)
    me = _put(me, 44, 1, 0)
    me = _put(me, 45, 4, nac_p)
    return _put(me, 51, 2, sil)


def beast_frame(msg: bytes, signal: int = 180) -> bytes:
    ts = int(time.monotonic() * 12e6) & 0xFFFFFFFFFFFF
    body = ts.to_bytes(6, "big") + bytes([signal]) + msg
    return b"\x1a3" + body.replace(b"\x1a", b"\x1a\x1a")


# ---------------------------------------------------------------- AIS encoder
def _sixbit_text(s: str, nchars: int) -> list[tuple[int, int]]:
    out = []
    s = (s.upper() + "@" * nchars)[:nchars]
    for ch in s:
        o = ord(ch)
        v = o - 64 if 64 <= o < 96 else (o if 32 <= o < 64 else 0)
        out.append((v, 6))
    return out


def _bits(fields: list[tuple[int, int]]) -> str:
    return "".join(format(v & ((1 << n) - 1), f"0{n}b") for v, n in fields)


def _armor(bits: str) -> tuple[str, int]:
    fill = (-len(bits)) % 6
    bits += "0" * fill
    out = []
    for i in range(0, len(bits), 6):
        v = int(bits[i:i + 6], 2)
        v += 48
        if v > 87:
            v += 8
        out.append(chr(v))
    return "".join(out), fill


def nmea(payload: str, fill: int, total: int = 1, num: int = 1, seq: str = "", chan: str = "A", talker: str = "AI") -> str:
    body = f"{talker}VDM,{total},{num},{seq},{chan},{payload},{fill}"
    cs = 0
    for c in body:
        cs ^= ord(c)
    return f"!{body}*{cs:02X}"


def ais_position(mmsi: int, lat: float, lon: float, sog: float, cog: float, hdg: int, msg_type: int = 1, status: int = 0) -> list[str]:
    if msg_type in (1, 2, 3):
        f = [(msg_type, 6), (0, 2), (mmsi, 30), (status, 4), (-128, 8), (int(sog * 10), 10), (1, 1),
             (int(round(lon * 600000)), 28), (int(round(lat * 600000)), 27), (int(cog * 10) % 3600, 12), (hdg % 360, 9),
             (int(time.time()) % 60, 6), (0, 2), (0, 3), (0, 1), (0, 19)]
    else:  # 18, class B
        f = [(18, 6), (0, 2), (mmsi, 30), (0, 8), (int(sog * 10), 10), (1, 1),
             (int(round(lon * 600000)), 28), (int(round(lat * 600000)), 27), (int(cog * 10) % 3600, 12), (hdg % 360, 9),
             (int(time.time()) % 60, 6), (0, 2), (1, 1), (0, 1), (1, 1), (1, 1), (1, 1), (0, 1), (0, 1), (0, 20)]
    p, fill = _armor(_bits(f))
    return [nmea(p, fill, chan="A" if mmsi % 2 else "B")]


_SEQ = [0]


def ais_static5(mmsi: int, name: str, callsign: str, ship_type: int, dest: str, imo: int = 0) -> list[str]:
    f = [(5, 6), (0, 2), (mmsi, 30), (0, 2), (imo, 30)] + _sixbit_text(callsign, 7) + _sixbit_text(name, 20) + [
        (ship_type, 8), (60, 9), (20, 9), (6, 6), (6, 6), (1, 4), (12, 4), (1, 5), (12, 5), (0, 6), (55, 8)] + _sixbit_text(dest, 20) + [(0, 1), (0, 1)]
    payload, fill = _armor(_bits(f))
    _SEQ[0] = (_SEQ[0] + 1) % 10
    a, b = payload[:60], payload[60:]
    return [nmea(a, 0, 2, 1, str(_SEQ[0])), nmea(b, fill, 2, 2, str(_SEQ[0]))]


def ais_static24(mmsi: int, name: str, callsign: str, ship_type: int) -> list[str]:
    fa = [(24, 6), (0, 2), (mmsi, 30), (0, 2)] + _sixbit_text(name, 20)
    fb = [(24, 6), (0, 2), (mmsi, 30), (1, 2), (ship_type, 8)] + _sixbit_text("SIMVND", 7) + _sixbit_text(callsign, 7) + [(5, 9), (3, 9), (2, 6), (2, 6), (0, 6)]
    out = []
    for f in (fa, fb):
        p, fill = _armor(_bits(f))
        out.append(nmea(p, fill))
    return out


# ---------------------------------------------------------------- moving targets
def _move(lat: float, lon: float, brg: float, km: float) -> tuple[float, float]:
    d = km / 6371.0
    b = math.radians(brg)
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180


class Aircraft:
    """Flies a circle of radius r_km around (clat, clon)."""

    def __init__(self, icao: str, callsign: str, clat: float, clon: float, r_km: float, alt: float, gs: float, low_nic: bool = False, phase: float = 0.0):
        self.icao, self.callsign, self.clat, self.clon, self.r_km = icao, callsign, clat, clon, r_km
        self.alt, self.gs, self.low_nic, self.phase = alt, gs, low_nic, phase
        self.t0 = time.time()

    def state(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        ang_speed = (self.gs * 1.852 / 3600.0) / max(self.r_km, 0.5)  # rad/s
        a = self.phase + (now - self.t0) * ang_speed
        lat, lon = _move(self.clat, self.clon, math.degrees(a), self.r_km)
        track = (math.degrees(a) + 90) % 360
        return {"hex": self.icao, "flight": self.callsign, "lat": lat, "lon": lon, "alt": self.alt, "gs": self.gs, "track": track,
                "nic": 0 if self.low_nic else 8, "nac_p": 0 if self.low_nic else 9}


class Vessel:
    def __init__(self, mmsi: int, name: str, callsign: str, ship_type: int, lat: float, lon: float, cog: float, sog: float,
                 dest: str, msg_type: int = 1, back_and_forth_km: float = 6.0):
        self.mmsi, self.name, self.callsign, self.ship_type = mmsi, name, callsign, ship_type
        self.lat0, self.lon0, self.cog, self.sog, self.dest, self.msg_type, self.span = lat, lon, cog, sog, dest, msg_type, back_and_forth_km
        self.t0 = time.time()

    def state(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        km = (now - self.t0) * self.sog * 1.852 / 3600.0
        k = km % (2 * self.span)
        fwd = k <= self.span
        lat, lon = _move(self.lat0, self.lon0, self.cog, k if fwd else 2 * self.span - k)
        return {"lat": lat, "lon": lon, "cog": self.cog if fwd else (self.cog + 180) % 360, "sog": self.sog}


# ---------------------------------------------------------------- scenario
PLACES = {
    "goteborg": (57.708, 11.974), "trollhattan": (58.283, 12.289), "varberg": (57.106, 12.250),
    "boras": (57.721, 12.940), "hamnen": (57.690, 11.900), "marstrand": (57.887, 11.585),
    "uddevalla": (58.350, 11.920), "stromstad": (58.940, 11.170),
}
PORTS = {"beast1": 30005, "beast2": 30105, "sbs": 30003, "json": 18080, "nmea_tcp": 10110, "nmea_udp": 10111, "closed": 30999,
         "gnss": 12947, "ais_ws": 18081}
# Another app on the same machine may already listen on the AIS UDP port (UDP has no
# "connection refused", so datagrams would silently go to it): STV_SIM_UDP_PORT moves it.
PORTS["nmea_udp"] = int(os.environ.get("STV_SIM_UDP_PORT") or PORTS["nmea_udp"])
GNSS_SITE = (58.350, 11.920, 45.0)  # SIM Uddevalla GNSS: ~10 km from the jammed area


def _ring(prefix: str, n: int, base_hex: int, place: tuple[float, float], r0: float, r_step: float, low_nic: bool = False, cs_base: int = 100) -> list[Aircraft]:
    out = []
    for i in range(n):
        out.append(Aircraft(f"{base_hex + i:06x}", f"{prefix}{cs_base + i}", place[0], place[1], r0 + r_step * i,
                            alt=8000 + 2500 * (i % 12), gs=220 + 25 * (i % 7), low_nic=low_nic, phase=i * 0.9))
    return out


def build_scenario() -> dict[str, Any]:
    gbg, thn, vbg, bor = PLACES["goteborg"], PLACES["trollhattan"], PLACES["varberg"], PLACES["boras"]
    jam_center = (58.43, 11.95)  # the "jammed" area NW of Trollhättan: everyone there reports NIC 0 / NACp 0
    sc = {
        "beast1": _ring("SIMG", 10, 0x4AF100, gbg, 12, 7),
        "beast2": _ring("SIMT", 6, 0x4AF200, thn, 15, 9) + [
            Aircraft(f"{0x4AF280 + i:06x}", f"SIMJ{300 + i}", jam_center[0], jam_center[1], 1.5 + 0.6 * i, 9000 + 1500 * i, 140 + 10 * i, low_nic=True, phase=i * 0.7)
            for i in range(9)],
        "sbs": _ring("SIMV", 8, 0x4AF300, vbg, 10, 8),
        "json": _ring("SIMB", 7, 0x4AF400, bor, 10, 9),
        # 4AF100..4AF103 are also heard by the Varberg SBS sensor -> two own sensors on one target
        "shared": ["4af100", "4af101", "4af102", "4af103"],
        "nmea_tcp": [
            Vessel(265990001, "SIM STENA TEST", "SIMA1", 60, 57.672, 11.70, 250, 14, "FREDERIKSHAVN", 1),
            Vessel(265990002, "SIM TANKER", "SIMA2", 80, 57.640, 11.62, 200, 9, "GOTEBORG", 2),
            Vessel(265990003, "SIM LOTSEN", "SIMA3", 50, 57.690, 11.78, 270, 18, "VINGA", 3),
            Vessel(265990004, "SIM LASTFARTYG", "SIMA4", 70, 57.610, 11.55, 330, 11, "ROTTERDAM", 1),
            Vessel(265990005, "SIM SEGLARE", "SIMB1", 36, 57.700, 11.66, 180, 5, "", 18),
        ],
        "nmea_udp": [
            Vessel(265990011, "SIM FISKE 11", "SIMU1", 30, 57.900, 11.45, 280, 7, "SKAGEN", 1),
            Vessel(265990012, "SIM COASTER", "SIMU2", 70, 57.950, 11.38, 10, 10, "UDDEVALLA", 3),
            Vessel(265990013, "SIM SEGEL B", "SIMU3", 37, 57.870, 11.52, 230, 6, "", 18),
            Vessel(265990014, "SIM RIB B", "SIMU4", 37, 57.860, 11.48, 300, 22, "", 18),
            # also heard by the TCP sensor (overlapping coverage) -> one vessel, two sources
            Vessel(265990001, "SIM STENA TEST", "SIMA1", 60, 57.672, 11.70, 250, 14, "FREDERIKSHAVN", 1),
        ],
        "ais_http": [
            Vessel(265990021, "SIM HTTP FARJA", "SIMH1", 60, 58.900, 11.05, 200, 15, "SANDEFJORD", 1),
            Vessel(265990022, "SIM HTTP LOTS", "SIMH2", 50, 58.870, 11.10, 90, 12, "STROMSTAD", 1),
            Vessel(265990023, "SIM HTTP FISKE", "SIMH3", 30, 58.950, 10.98, 320, 8, "", 1),
        ],
        "ais_ws": [
            Vessel(265990031, "SIM WS TANKER", "SIMW1", 80, 58.200, 11.20, 180, 11, "GOTEBORG", 1),
            Vessel(265990032, "SIM WS COASTER", "SIMW2", 70, 58.150, 11.25, 20, 9, "LYSEKIL", 1),
        ],
    }
    return sc


def sensors_for_app(host: str = "127.0.0.1") -> list[dict[str, Any]]:
    """The list to save in the app (INSTÄLLNINGAR → SENSORER), one per simulator output."""
    def own(place: str, name: str) -> dict[str, Any]:
        lat, lon = PLACES[place]
        return {"position": "egen", "place_name": name, "lat": lat, "lon": lon, "alt_m": 40}

    return [
        {"id": "sim-beast-gbg", "name": "SIM Göteborg BEAST", "kind": "beast", "host": host, "port": PORTS["beast1"], **own("goteborg", "Göteborg")},
        {"id": "sim-beast-thn", "name": "SIM Trollhättan BEAST", "kind": "beast", "host": host, "port": PORTS["beast2"], **own("trollhattan", "Trollhättan")},
        {"id": "sim-sbs-vbg", "name": "SIM Varberg SBS", "kind": "sbs", "host": host, "port": PORTS["sbs"], **own("varberg", "Varberg")},
        {"id": "sim-json-bor", "name": "SIM Borås JSON", "kind": "json", "url": f"http://{host}:{PORTS['json']}/data/aircraft.json", **own("boras", "Borås")},
        {"id": "sim-ais-tcp", "name": "SIM Hamnen AIS TCP", "kind": "nmea-tcp", "host": host, "port": PORTS["nmea_tcp"], **own("hamnen", "Göteborgs hamn")},
        {"id": "sim-ais-udp", "name": "SIM Marstrand AIS UDP", "kind": "nmea-udp", "host": "127.0.0.1", "port": PORTS["nmea_udp"], **own("marstrand", "Marstrand")},
        {"id": "sim-closed", "name": "SIM Stängd port", "kind": "sbs", "host": host, "port": PORTS["closed"], "position": "hem"},
        {"id": "sim-ais-http", "name": "SIM Strömstad AIS JSON", "kind": "ais-http", "url": f"http://{host}:{PORTS['json']}/ais/ships.json", **own("stromstad", "Strömstad")},
        {"id": "sim-ais-ws", "name": "SIM Lysekil AIS WebSocket", "kind": "ais-ws", "url": f"ws://{host}:{PORTS['ais_ws']}/ais", **own("marstrand", "Marstrand")},
        {"id": "sim-gnss", "name": "SIM Uddevalla GNSS", "kind": "gnss", "host": host, "port": PORTS["gnss"], "baud": 115200,
         "position": "egen", "place_name": "Uddevalla", "lat": GNSS_SITE[0], "lon": GNSS_SITE[1], "alt_m": GNSS_SITE[2]},
    ]


# ---------------------------------------------------------------- u-blox GNSS encoder (UBX + NMEA)
def _ubx(cls: int, mid: int, payload: bytes) -> bytes:
    import struct

    body = bytes((cls, mid)) + struct.pack("<H", len(payload)) + payload
    a = b = 0
    for x in body:
        a = (a + x) & 0xFF
        b = (b + a) & 0xFF
    return b"\xb5\x62" + body + bytes((a, b))


def ubx_nav_pvt(lat: float, lon: float, alt_m: float, fix: bool, num_sv: int) -> bytes:
    import struct

    p = bytearray(92)
    p[20], p[21], p[23] = (3 if fix else 0), (1 if fix else 0), (num_sv if fix else 0)
    struct.pack_into("<iiii", p, 24, int(round(lon * 1e7)), int(round(lat * 1e7)), int(alt_m * 1000), int(alt_m * 1000))
    return _ubx(0x01, 0x07, bytes(p))


def ubx_nav_sat(cnos: list[tuple[int, int, int]]) -> bytes:
    p = bytearray(8 + 12 * len(cnos))
    p[4], p[5] = 1, len(cnos)
    for k, (gid, sv, cno) in enumerate(cnos):
        p[8 + 12 * k], p[9 + 12 * k], p[10 + 12 * k] = gid, sv, cno
    return _ubx(0x01, 0x35, bytes(p))


def ubx_mon_hw(jam_ind: int, jam_state: int) -> bytes:
    p = bytearray(60)
    p[22] = (jam_state & 3) << 2
    p[45] = jam_ind & 0xFF
    return _ubx(0x0A, 0x09, bytes(p))


def ubx_mon_rf(jam_ind: int, jam_state: int) -> bytes:
    p = bytearray(4 + 24)
    p[1] = 1
    p[4 + 1], p[4 + 16] = jam_state & 3, jam_ind & 0xFF
    return _ubx(0x0A, 0x38, bytes(p))


def nmea0183(body: str) -> str:
    cs = 0
    for c in body:
        cs ^= ord(c)
    return f"${body}*{cs:02X}"


def _nmea_ll(v: float, pos: str, neg: str, deg_w: int) -> tuple[str, str]:
    h = pos if v >= 0 else neg
    v = abs(v)
    d = int(v)
    return f"{d:0{deg_w}d}{(v - d) * 60:07.4f}", h


def gnss_burst(t: float, jammed: bool, rnd: random.Random) -> bytes:
    lat, lon, alt = GNSS_SITE
    hhmmss = time.strftime("%H%M%S", time.gmtime())
    sats = [(0, 3, 44), (0, 7, 41), (0, 9, 38), (0, 16, 46), (0, 27, 40), (2, 4, 43), (2, 11, 39), (2, 19, 42), (6, 2, 37), (6, 12, 35), (3, 21, 36)]
    if jammed:
        sats = [(g, sv, max(0, c - 22 - rnd.randint(0, 6))) for g, sv, c in sats]
        sats = [x for x in sats if x[2] >= 18][:3]
    else:
        sats = [(g, sv, c + rnd.randint(-2, 2)) for g, sv, c in sats]
    fix = not jammed
    la, lh = _nmea_ll(lat, "N", "S", 2)
    lo, oh = _nmea_ll(lon, "E", "W", 3)
    lines = [
        nmea0183(f"GPGGA,{hhmmss}.00,{la},{lh},{lo},{oh},{1 if fix else 0},{len(sats) if fix else 0:02d},0.9,{alt:.1f},M,35.0,M,,"),
        nmea0183(f"GPRMC,{hhmmss}.00,{'A' if fix else 'V'},{la},{lh},{lo},{oh},0.0,0.0,{time.strftime('%d%m%y', time.gmtime())},,,A"),
    ]
    gps = [x for x in sats if x[0] == 0]
    if gps:
        fields = ",".join(f"{sv:02d},45,180,{c}" for _, sv, c in gps[:4])
        lines.append(nmea0183(f"GPGSV,1,1,{len(gps):02d},{fields}"))
    out = ("\r\n".join(lines) + "\r\n").encode()
    out += ubx_nav_pvt(lat, lon, alt, fix, len(sats))
    out += ubx_nav_sat(sats)
    ji = (210 + rnd.randint(0, 30)) if jammed else (12 + rnd.randint(0, 8))
    st = 3 if jammed else 1
    out += ubx_mon_hw(ji, st)
    out += ubx_mon_rf(ji, st)
    return out


# ---------------------------------------------------------------- minimal WebSocket server (stdlib)
class WsBroadcaster:
    """Tiny RFC 6455 server: handshake, then unmasked text frames to every client."""

    def __init__(self, port: int, log: "Log"):
        self.port, self.log = port, log
        self.clients: list[socket.socket] = []
        self.lock = threading.Lock()
        self.srv: socket.socket | None = None
        self.n_accepts = 0

    def start(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(8)
        self.srv = srv
        threading.Thread(target=self._accept, daemon=True, name="sim-ws").start()

    def _accept(self) -> None:
        import base64
        import hashlib

        while self.srv is not None:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            try:
                c.settimeout(5)
                req = b""
                while b"\r\n\r\n" not in req and len(req) < 8192:
                    chunk = c.recv(1024)
                    if not chunk:
                        break
                    req += chunk
                key = ""
                for ln in req.decode("latin-1").split("\r\n"):
                    if ln.lower().startswith("sec-websocket-key:"):
                        key = ln.split(":", 1)[1].strip()
                acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
                c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Accept: {acc}\r\n\r\n").encode())
                c.settimeout(None)
                with self.lock:
                    self.clients.append(c)
                self.n_accepts += 1
                self.log.event(f"ais_ws: klient ansluten ({self.n_accepts})")
            except OSError:
                c.close()

    @staticmethod
    def _frame(text: str) -> bytes:
        data = text.encode()
        n = len(data)
        if n < 126:
            head = bytes((0x81, n))
        elif n < 65536:
            head = bytes((0x81, 126)) + n.to_bytes(2, "big")
        else:
            head = bytes((0x81, 127)) + n.to_bytes(8, "big")
        return head + data

    def send(self, text: str) -> None:
        fr = self._frame(text)
        with self.lock:
            for c in list(self.clients):
                try:
                    c.sendall(fr)
                except OSError:
                    self.clients.remove(c)

    def stop(self) -> None:
        srv, self.srv = self.srv, None
        if srv:
            srv.close()
        with self.lock:
            for c in self.clients:
                c.close()
            self.clients.clear()


# ---------------------------------------------------------------- servers
class Broadcaster:
    """TCP server: every client gets everything sent. Can be taken down and brought back (fault case)."""

    def __init__(self, name: str, port: int, log: "Log"):
        self.name, self.port, self.log = name, port, log
        self.clients: list[socket.socket] = []
        self.lock = threading.Lock()
        self.srv: socket.socket | None = None
        self.up = False
        self.n_accepts = 0
        self.bytes = 0

    def start(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(8)
        srv.settimeout(0.5)
        self.srv, self.up = srv, True
        threading.Thread(target=self._accept, args=(srv,), daemon=True, name=f"sim-{self.name}").start()

    def _accept(self, srv: socket.socket) -> None:
        while self.up and self.srv is srv:
            try:
                c, _ = srv.accept()
            except (socket.timeout, OSError):
                continue
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                self.clients.append(c)
            self.n_accepts += 1
            self.log.event(f"{self.name}: klient ansluten (#{self.n_accepts})")

    def send(self, data: bytes) -> None:
        with self.lock:
            for c in list(self.clients):
                try:
                    c.sendall(data)
                    self.bytes += len(data)
                except OSError:
                    self.clients.remove(c)
                    try:
                        c.close()
                    except OSError:
                        pass

    def down(self) -> None:
        self.up = False
        with self.lock:
            for c in self.clients:
                try:
                    c.shutdown(socket.SHUT_RDWR)
                    c.close()
                except OSError:
                    pass
            self.clients = []
        if self.srv:
            self.srv.close()
            self.srv = None
        self.log.event(f"{self.name}: NERE (port {self.port} stängd)")

    def stop(self) -> None:
        self.down()


class Log:
    def __init__(self, quiet: bool = False):
        self.events: list[str] = []
        self.quiet = quiet
        self.t0 = time.time()

    def event(self, s: str) -> None:
        line = f"[{time.time() - self.t0:6.1f}s] {s}"
        self.events.append(line)
        if not self.quiet:
            print(line, flush=True)


class Simulator:
    def __init__(self, *, mirror: bool = True, faults: bool = True, drop_at: float = 90.0, drop_len: float = 25.0, quiet: bool = False,
                 udp_target: tuple[str, int] = ("127.0.0.1", PORTS["nmea_udp"])):
        self.sc = build_scenario()
        self.log = Log(quiet)
        self.mirror, self.faults, self.drop_at, self.drop_len = mirror, faults, drop_at, drop_len
        self.udp_target = udp_target
        self.stop_ev = threading.Event()
        self.servers = {k: Broadcaster(k, PORTS[k], self.log) for k in ("beast1", "beast2", "sbs", "nmea_tcp", "gnss")}
        self.ws = WsBroadcaster(PORTS["ais_ws"], self.log)
        self.t0 = time.time()
        self.gnss_jammed = False
        self.mirrored: list[dict[str, Any]] = []
        self.http: ThreadingHTTPServer | None = None
        self.tick_n = 0
        self.drop_done = False
        self.json_hits = 0
        self.stats = {"beast_frames": 0, "beast_bad": 0, "sbs_lines": 0, "sbs_garbage": 0, "nmea_lines": 0, "nmea_bad": 0, "udp_datagrams": 0,
                      "ais_http_hits": 0, "ais_ws_frames": 0, "gnss_bursts": 0, "gnss_jam_phases": 0}

    # -- outputs
    def _beast_ac(self, ac: Aircraft) -> bytes:
        s = ac.state()
        tc = 18 if ac.low_nic else 11
        odd = self.tick_n % 2 == 1
        frames = [df17(ac.icao, me_position(s["lat"], s["lon"], s["alt"], odd, tc)),
                  df17(ac.icao, me_position(s["lat"], s["lon"], s["alt"], not odd, tc)),
                  df17(ac.icao, me_velocity(s["gs"], s["track"], 0))]
        if self.tick_n % 5 == 0:
            frames.append(df17(ac.icao, me_ident(ac.callsign)))
            frames.append(df17(ac.icao, me_opstatus(0 if ac.low_nic else 9)))
        self.stats["beast_frames"] += len(frames)
        return b"".join(beast_frame(f) for f in frames)

    @staticmethod
    def _sbs_lines(s: dict[str, Any]) -> list[str]:
        now = time.gmtime()
        d, t = time.strftime("%Y/%m/%d", now), time.strftime("%H:%M:%S.000", now)
        hx = s["hex"].upper()
        pre = f",1,1,{hx},1,{d},{t},{d},{t}"
        return [
            f"MSG,1{pre},{s.get('flight') or ''},,,,,,,,,,,0",
            f"MSG,3{pre},,{int(s['alt'])},,,{s['lat']:.5f},{s['lon']:.5f},,,0,0,0,0",
            f"MSG,4{pre},,,{int(s['gs'])},{int(s['track'])},,,0,,,,,0",
        ]

    def _json_doc(self) -> dict[str, Any]:
        self.json_hits += 1
        out = []
        for ac in self.sc["json"]:
            s = ac.state()
            out.append({"hex": s["hex"], "flight": s["flight"] + "  ", "alt_baro": int(s["alt"]), "gs": s["gs"], "track": round(s["track"], 1),
                        "lat": round(s["lat"], 6), "lon": round(s["lon"], 6), "nic": s["nic"], "nac_p": s["nac_p"], "sil": 3, "version": 2,
                        "seen_pos": round(random.uniform(0.1, 1.5), 1), "seen": 0.2, "rssi": -18.5, "type": "adsb_icao", "category": "A3", "messages": 100})
        return {"now": time.time(), "messages": 1000 + self.json_hits, "aircraft": out}

    def _fetch_mirror(self) -> None:
        lat, lon = PLACES["varberg"]
        try:
            req = urllib.request.Request(f"https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/120", headers={"User-Agent": "stv-sim/0.3.3"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.load(r)
            ac = [a for a in (d.get("ac") or d.get("aircraft") or []) if a.get("lat") is not None and isinstance(a.get("alt_baro"), (int, float))]
            ac.sort(key=lambda a: a.get("seen_pos") or 99)
            self.mirrored = [{"hex": a["hex"].lstrip("~"), "flight": (a.get("flight") or "").strip(), "lat": a["lat"], "lon": a["lon"],
                              "alt": a["alt_baro"], "gs": a.get("gs") or 0, "track": a.get("track") or 0, "t": time.time()} for a in ac[:4] if not a["hex"].startswith("~")]
            self.log.event(f"adsb.fi-spegling: {len(self.mirrored)} riktiga flygplan sänds också på SBS ({', '.join(m['hex'] for m in self.mirrored)})")
        except Exception as exc:  # noqa: BLE001
            self.log.event(f"adsb.fi-spegling misslyckades: {type(exc).__name__}")

    def _mirror_states(self) -> list[dict[str, Any]]:
        out = []
        for m in self.mirrored:
            dt = time.time() - m["t"]
            lat, lon = _move(m["lat"], m["lon"], m["track"], m["gs"] * 1.852 / 3600 * dt)
            out.append({**m, "lat": lat, "lon": lon})
        return out

    # -- main loop
    def tick(self, udp: socket.socket) -> None:
        self.tick_n += 1
        rnd = random.Random(self.tick_n)
        # BEAST 1 (Göteborg) and BEAST 2 (Trollhättan, incl. the jammed cluster)
        b1 = b"".join(self._beast_ac(a) for a in self.sc["beast1"])
        if self.faults and self.tick_n % 3 == 0:  # garbage: random bytes + a frame with a broken CRC
            bad = bytearray(df17("4af1ff", me_velocity(300, 90)))
            bad[6] ^= 0x40
            b1 += os.urandom(23) + beast_frame(bytes(bad))
            self.stats["beast_bad"] += 1
        self.servers["beast1"].send(b1)
        if self.servers["beast2"].up:
            self.servers["beast2"].send(b"".join(self._beast_ac(a) for a in self.sc["beast2"]))
        # SBS (Varberg) + shared targets + adsb.fi mirrors + garbage
        lines: list[str] = []
        for ac in self.sc["sbs"]:
            lines += self._sbs_lines(ac.state())
        by_hex = {a.icao: a for a in self.sc["beast1"]}
        for hx in self.sc["shared"]:
            lines += self._sbs_lines(by_hex[hx].state())
        for m in self._mirror_states():
            lines += self._sbs_lines(m)
        if self.faults and self.tick_n % 2 == 0:
            lines += ["MSG,3,1,1,ZZZZZZ,1,garbage", "\x00\xff\xfeHELLO", "MSG,3,1,1,4AF3FF,1,,,,,,,,,,,99.9.9,abc,,,", "STA,,,,,"]
            self.stats["sbs_garbage"] += 4
        self.stats["sbs_lines"] += len(lines)
        self.servers["sbs"].send(("\r\n".join(lines) + "\r\n").encode("ascii", "replace"))
        # AIS over TCP
        tl: list[str] = []
        for v in self.sc["nmea_tcp"]:
            s = v.state()
            tl += ais_position(v.mmsi, s["lat"], s["lon"], s["sog"], s["cog"], int(s["cog"]), v.msg_type)
            if self.tick_n % 10 == 1:
                tl += ais_static24(v.mmsi, v.name, v.callsign, v.ship_type) if v.msg_type == 18 else ais_static5(v.mmsi, v.name, v.callsign, v.ship_type, v.dest)
        if self.faults and self.tick_n % 4 == 0:
            tl += ["!AIVDM,1,1,,A,13u?etPv2;0n:dDPwUM1U1Cb069D,0*FF", "garbage line ###", "!AIVDM,2,1,7,A,55?MbV02;H;s<HtKR20EHE:0@T4@Dn2222222216L961O5Gf0NSQEp6ClRp8,0*1C"]
            self.stats["nmea_bad"] += 3
        self.stats["nmea_lines"] += len(tl)
        self.servers["nmea_tcp"].send(("\r\n".join(tl) + "\r\n").encode())
        # AIS over UDP (one datagram per sentence group, like AIS-catcher)
        for v in self.sc["nmea_udp"]:
            s = v.state()
            group = ais_position(v.mmsi, s["lat"], s["lon"], s["sog"], s["cog"], int(s["cog"]), v.msg_type)
            if self.tick_n % 10 == 2:
                group += ais_static24(v.mmsi, v.name, v.callsign, v.ship_type) if v.msg_type == 18 else ais_static5(v.mmsi, v.name, v.callsign, v.ship_type, v.dest)
            try:
                udp.sendto(("\r\n".join(group) + "\r\n").encode(), self.udp_target)
                self.stats["udp_datagrams"] += 1
            except OSError:
                pass
        if self.faults and self.tick_n % 6 == 0:
            try:
                udp.sendto(os.urandom(40), self.udp_target)
            except OSError:
                pass
        # AIS over WebSocket: JSON objects and, every third tick, one NMEA frame
        for v in self.sc["ais_ws"]:
            st = v.state()
            self.ws.send(json.dumps({"MMSI": v.mmsi, "ShipName": v.name, "Latitude": round(st["lat"], 6), "Longitude": round(st["lon"], 6),
                                     "Sog": st["sog"], "Cog": round(st["cog"], 1), "TrueHeading": int(st["cog"]), "NavigationalStatus": 0}))
            self.stats["ais_ws_frames"] += 1
        if self.tick_n % 3 == 0:
            v = self.sc["ais_ws"][0]
            st = v.state()
            self.ws.send("\r\n".join(ais_position(v.mmsi, st["lat"], st["lon"], st["sog"], st["cog"], int(st["cog"]), 1)))
        if self.faults and self.tick_n % 7 == 0:
            self.ws.send("{inte json")
        # GNSS: 60 s cycle, jammed (fix lost) from 25 s to 45 s
        phase = (time.time() - self.t0) % 60.0
        jam = 25.0 <= phase < 45.0
        if jam and not self.gnss_jammed:
            self.stats["gnss_jam_phases"] += 1
            self.log.event("gnss: STÖRNING börjar – fix tappas, C/N0 faller, jamInd hög")
        if not jam and self.gnss_jammed:
            self.log.event("gnss: störning slut – fix tillbaka")
        self.gnss_jammed = jam
        burst = gnss_burst(phase, jam, rnd)
        if self.faults and self.tick_n % 5 == 0:
            burst += b"\xb5\x62\x01\x07\x05\x00garbage" + b"$GPGGA,broken*00\r\n"
        self.servers["gnss"].send(burst)
        self.stats["gnss_bursts"] += 1

    def start(self) -> None:
        for s in self.servers.values():
            s.start()
        sim = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                path = self.path.split("?")[0]
                if path == "/ais/ships.json":
                    sim.stats["ais_http_hits"] += 1
                    ships = []
                    for v in sim.sc["ais_http"]:
                        st = v.state()
                        ships.append({"mmsi": v.mmsi, "name": v.name, "lat": round(st["lat"], 6), "lon": round(st["lon"], 6),
                                      "speed": st["sog"], "course": round(st["cog"], 1), "heading": int(st["cog"]), "shiptype": v.ship_type})
                    body = json.dumps({"vessels": ships}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if path != "/data/aircraft.json":
                    self.send_error(404)
                    return
                body = json.dumps(sim._json_doc()).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", PORTS["json"]), H)
        threading.Thread(target=self.http.serve_forever, daemon=True, name="sim-json").start()
        self.ws.start()
        self.log.event("simulator igång: BEAST :%d :%d, SBS :%d, JSON :%d (+ /ais/ships.json), NMEA TCP :%d, NMEA UDP -> :%d, AIS WS :%d, GNSS :%d, stängd port :%d" % (
            PORTS["beast1"], PORTS["beast2"], PORTS["sbs"], PORTS["json"], PORTS["nmea_tcp"], self.udp_target[1], PORTS["ais_ws"], PORTS["gnss"], PORTS["closed"]))
        threading.Thread(target=self._loop, daemon=True, name="sim-loop").start()

    def _loop(self) -> None:
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t0 = time.time()
        last_mirror = 0.0
        while not self.stop_ev.is_set():
            t = time.time() - t0
            if self.mirror and time.time() - last_mirror > 30:
                last_mirror = time.time()
                threading.Thread(target=self._fetch_mirror, daemon=True).start()
            if self.faults and not self.drop_done and t >= self.drop_at and self.servers["beast2"].up:
                self.servers["beast2"].down()
            if self.faults and not self.drop_done and not self.servers["beast2"].up and t >= self.drop_at + self.drop_len:
                self.servers["beast2"].start()
                self.drop_done = True
                self.log.event(f"beast2: UPPE igen på port {PORTS['beast2']} (väntar på att appen återansluter)")
            try:
                self.tick(udp)
            except Exception as exc:  # noqa: BLE001
                self.log.event(f"tick-fel: {exc}")
            self.stop_ev.wait(1.0)
        udp.close()

    def stop(self) -> None:
        self.stop_ev.set()
        for s in self.servers.values():
            s.stop()
        self.ws.stop()
        if self.http:
            self.http.shutdown()


# ---------------------------------------------------------------- checks against the app
def _get(url: str, timeout: float = 30) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def _post(url: str, body: Any, timeout: float = 120) -> Any:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read() or b"{}")


def apply_sensors(base: str, keep_existing: bool = True) -> dict[str, Any]:
    cur = _get(base + "api/settings").get("sensor_config") or []
    mine = sensors_for_app()
    ids = {s["id"] for s in mine}
    keep = [s for s in cur if s["id"] not in ids] if keep_existing else []
    return _post(base + "api/settings/sensors", {"sensors": keep + mine})


def remove_sensors(base: str) -> dict[str, Any]:
    cur = _get(base + "api/settings").get("sensor_config") or []
    return _post(base + "api/settings/sensors", {"sensors": [s for s in cur if not str(s["id"]).startswith("sim-")]})


def snapshot(base: str) -> dict[str, Any]:
    _post(base + "api/ingest", {})
    _post(base + "api/ingest-ais", {})
    st = _get(base + "api/status")
    ac = _get(base + "api/aircraft")["features"]
    vs = _get(base + "api/vessels")["features"]
    al = _get(base + "api/alerts")["alerts"]
    hx = _get(base + "api/hexes")["features"]
    try:
        gn = _get(base + "api/gnss/sensors")
    except Exception:  # noqa: BLE001 - older app versions
        gn = {"sensors": [], "events": []}
    return {"status": st, "aircraft": [f["properties"] for f in ac], "vessels": [f["properties"] for f in vs], "alerts": al, "hexes": hx, "gnss": gn}


def evaluate(snap: dict[str, Any]) -> list[tuple[str, bool, str]]:
    """Checks -> (name, ok, detail). Swedish names, used in the report table."""
    sc = build_scenario()
    res: list[tuple[str, bool, str]] = []
    rec = {x["id"]: x for x in (snap["status"].get("receivers") or {}).get("sensors") or []}
    ac = {str(a.get("icao") or "").lower(): a for a in snap["aircraft"]}
    vs = {str(v.get("mmsi")): v for v in snap["vessels"]}
    for sid, src_key in (("sim-beast-gbg", "beast1"), ("sim-beast-thn", "beast2"), ("sim-sbs-vbg", "sbs"), ("sim-json-bor", "json")):
        s = rec.get(sid) or {}
        want = [a.icao for a in sc[src_key]]
        seen = [h for h in want if h in ac]
        tagged = [h for h in seen if f"@{sid}" in str(ac[h].get("source"))]
        res.append((f"{sid}: levererar", bool(s.get("receiving")), f"{s.get('targets', 0)} mål, {s.get('messages', 0)} medd., fel={s.get('error')}"))
        res.append((f"{sid}: mål på kartan med sensortagg", len(tagged) >= max(1, len(want) - 2), f"{len(tagged)}/{len(want)} (taggade/väntade)"))
    for sid, key in (("sim-ais-tcp", "nmea_tcp"), ("sim-ais-udp", "nmea_udp")):
        s = rec.get(sid) or {}
        want = sorted({str(v.mmsi) for v in sc[key]})
        tagged = [m for m in want if m in vs and f"@{sid}" in str(vs[m].get("source"))]
        named = [m for m in tagged if (vs[m].get("name") or "").startswith("SIM")]
        res.append((f"{sid}: levererar", bool(s.get("receiving")), f"{s.get('targets', 0)} fartyg, {s.get('messages', 0)} medd., fel={s.get('error')}"))
        res.append((f"{sid}: fartyg med sensortagg + namn (typ 5/24)", len(tagged) >= len(want) - 1 and len(named) >= len(want) - 2, f"{len(tagged)}/{len(want)} taggade, {len(named)} med namn"))
    g, t = rec.get("sim-beast-gbg") or {}, rec.get("sim-ais-tcp") or {}
    res.append(("skräpdata avvisas (BEAST CRC, NMEA-kontrollsumma)", (g.get("bad") or 0) > 0 and (t.get("bad") or 0) > 0 and t.get("targets") == len(sc["nmea_tcp"]),
                f"BEAST felaktiga={g.get('bad')}, NMEA felaktiga={t.get('bad')}, AIS TCP-fartyg={t.get('targets')} (väntat {len(sc['nmea_tcp'])})"))
    s = rec.get("sim-closed") or {}
    res.append(("sim-closed: stängd port ger FEL", (not s.get("receiving")) and "nekad" in str(s.get("error") or ""), str(s.get("error"))))
    both = [h for h in sc["shared"] if h in ac and "@sim-beast-gbg" in str(ac[h].get("source")) and "@sim-sbs-vbg" in str(ac[h].get("source"))]
    res.append(("samma flygplan från två sensorer slås ihop", len(both) >= len(sc["shared"]) - 1, f"{len(both)}/{len(sc['shared'])}: " + (str(ac[both[0]].get('source')) if both else "-")))
    dup = sorted({str(v.get("mmsi")) for v in snap["vessels"] if "@sim-ais-tcp" in str(v.get("source")) and "@sim-ais-udp" in str(v.get("source"))})
    res.append(("samma fartyg från två AIS-sensorer slås ihop", "265990001" in dup, ",".join(dup) or "-"))
    net = [a for a in snap["aircraft"] if str(a.get("source", "")).startswith("egen:sbs@sim-sbs-vbg+") and not str(a.get("icao", "")).startswith("4af")]
    res.append(("spegling av adsb.fi: egen sensor + nät i källan", len(net) >= 1, (f"{len(net)} st, t.ex. {net[0].get('icao')} {net[0].get('source')}" if net else "inga (nätet nere eller inga flygplan nära Varberg)")))
    jam = [h for h in (a.icao for a in sc["beast2"] if a.low_nic) if h in ac]
    low = [h for h in jam if ac[h].get("degraded") or (ac[h].get("nic") is not None and ac[h]["nic"] < 7)]
    res.append(("störda området: NIC 0 flaggas", len(low) >= len(jam) - 1 and len(jam) >= 5, f"{len(low)}/{len(jam)} flaggade"))
    red = [h for h in snap["hexes"] if (h.get("properties") or {}).get("band") == "red"]
    jam_lat, jam_lon = 58.43, 11.95
    near = [h for h in red if abs(_centroid(h)[0] - jam_lat) < 0.25 and abs(_centroid(h)[1] - jam_lon) < 0.4]
    res.append(("störda området: röd hexagon", len(near) >= 1, f"{len(near)} röda nära 58.43 N 11.95 E (totalt {len(red)} röda)"))
    alarms = [a for a in snap["alerts"] if _alert_near(a, jam_lat, jam_lon)]
    res.append(("störda området: larm", len(alarms) >= 1, f"{len(alarms)} larm nära området, t.ex. {(alarms[0].get('title') or alarms[0].get('kind') or '')[:60] if alarms else '-'}"))
    for sid, key in (("sim-ais-http", "ais_http"), ("sim-ais-ws", "ais_ws")):
        s = rec.get(sid) or {}
        want = sorted({str(v.mmsi) for v in sc[key]})
        tagged = [m for m in want if m in vs and f"@{sid}" in str(vs[m].get("source"))]
        res.append((f"{sid}: levererar (egen AIS, valfri källa)", bool(s.get("receiving")) or s.get("targets", 0) > 0, f"{s.get('targets', 0)} fartyg, {s.get('messages', 0)} medd., fel={s.get('error')}"))
        res.append((f"{sid}: fartyg på kartan med sensortagg", len(tagged) >= len(want) - 1, f"{len(tagged)}/{len(want)}"))
    g = rec.get("sim-gnss") or {}
    gs = (g.get("gnss") or {})
    res.append(("sim-gnss: GNSS-sensor levererar (NMEA + UBX)", bool(g.get("receiving")), f"{g.get('messages', 0)} medd., fix={gs.get('fix')}, C/N0={gs.get('mean_cno')}, jamInd={gs.get('jam_ind')}, felaktiga={g.get('bad')}"))
    evs = (snap.get("gnss") or {}).get("events") or []
    kinds = {e.get("kind") for e in evs if e.get("sensor_id") == "sim-gnss"}
    res.append(("sim-gnss: fix förlorad + störindikator registreras", {"fix_loss", "jamming"} <= kinds, ", ".join(sorted(k for k in kinds if k)) or "-"))
    gal = [a for a in snap["alerts"] if a.get("kind") == "gnss_sensor"]
    res.append(("sim-gnss: larm i LARM", len(gal) >= 1, (gal[0].get("title") if gal else "-")))
    return res


def _centroid(f: dict[str, Any]) -> tuple[float, float]:
    g = f.get("geometry") or {}
    ring = (g.get("coordinates") or [[[0, 0]]])[0]
    return (sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring))


def _alert_near(a: dict[str, Any], lat: float, lon: float) -> bool:
    for k in ("lat", "center_lat"):
        if a.get(k) is not None:
            return abs(float(a[k]) - lat) < 0.3 and abs(float(a.get("lon", a.get("center_lon", 0))) - lon) < 0.5
    txt = json.dumps(a)
    return "4af28" in txt or "SIMJ" in txt


def print_table(rows: list[tuple[str, bool, str]]) -> None:
    w = max(len(r[0]) for r in rows)
    for name, ok, det in rows:
        print(f"{'OK ' if ok else 'FEL'}  {name.ljust(w)}  {det}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve")
    p.add_argument("--minutes", type=float, default=10)
    p.add_argument("--no-mirror", action="store_true")
    p.add_argument("--no-faults", action="store_true")
    p.add_argument("--drop-at", type=float, default=90)
    p.add_argument("--drop-len", type=float, default=25)
    sub.add_parser("sensors")
    p = sub.add_parser("check")
    p.add_argument("url")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", default="")
    p = sub.add_parser("run")
    p.add_argument("url")
    p.add_argument("--minutes", type=float, default=3)
    p.add_argument("--keep", action="store_true", help="leave the SIM sensors in the app afterwards")
    p.add_argument("--no-mirror", action="store_true")
    a = ap.parse_args()
    if a.cmd == "sensors":
        print(json.dumps(sensors_for_app(), ensure_ascii=False, indent=2))
        return 0
    if a.cmd == "serve":
        sim = Simulator(mirror=not a.no_mirror, faults=not a.no_faults, drop_at=a.drop_at, drop_len=a.drop_len)
        sim.start()
        try:
            time.sleep(a.minutes * 60)
        except KeyboardInterrupt:
            pass
        sim.stop()
        print(json.dumps(sim.stats), flush=True)
        return 0
    base = a.url.rstrip("/") + "/"
    if a.cmd == "check":
        if a.apply:
            print("sensorer sparade:", apply_sensors(base).get("ok"))
            time.sleep(20)
        rows = evaluate(snapshot(base))
        print_table(rows)
        if a.json:
            with open(a.json, "w", encoding="utf-8") as fh:
                json.dump(rows, fh, ensure_ascii=False, indent=1)
        return 0 if all(ok for _, ok, _ in rows) else 1
    # run
    sim = Simulator(mirror=not a.no_mirror, drop_at=40, drop_len=15)
    sim.start()
    try:
        r = apply_sensors(base)
        print("sensorer sparade i appen:", r.get("ok"), r.get("error") or "")
        time.sleep(max(75.0, a.minutes * 60))
        rows = evaluate(snapshot(base))
        rec = {x["id"]: x for x in (_get(base + "api/status").get("receivers") or {}).get("sensors") or []}
        reconnected = sim.servers["beast2"].n_accepts >= 2 and rec.get("sim-beast-thn", {}).get("receiving")
        rows.append(("sim-beast-thn: återansluter efter avbrott", bool(reconnected), f"{sim.servers['beast2'].n_accepts} anslutningar"))
        print_table(rows)
        for e in sim.log.events:
            print("  ", e)
        return 0 if all(ok for _, ok, _ in rows) else 1
    finally:
        if not a.keep:
            remove_sensors(base)
        sim.stop()


if __name__ == "__main__":
    sys.exit(main())
