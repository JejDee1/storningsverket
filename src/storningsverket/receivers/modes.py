"""Minimal Mode S / ADS-B (DF17/18) decoder for a local receiver (BEAST feed).

Decodes what Störningsverket needs: identity and emitter category, airborne
position (CPR, global even/odd pair then local relative to the last fix),
ground speed/track/vertical rate, NIC (from the position type code + NIC
supplement A) and NACp/SIL/version (operational status). Written from the
public ICAO Doc 9871 / DO-260B layouts; no third-party decoder is bundled.
"""

from __future__ import annotations

import math
import time
from typing import Any

_CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"
_GEN = 0x1FFF409


def crc_ok(msg: bytes) -> bool:
    """Mode S parity: for DF17/18 the CRC over all 112 bits is zero."""
    if len(msg) < 7:
        return False
    crc = 0
    for byte in msg[:-3]:
        crc ^= byte << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= _GEN
    return (crc & 0xFFFFFF) == int.from_bytes(msg[-3:], "big")


def _bits(me: int, start: int, n: int) -> int:
    """ME field (56 bits, 1-indexed like the standard): bits start..start+n-1."""
    return (me >> (56 - (start + n - 1))) & ((1 << n) - 1)


def _nl(lat: float) -> int:
    if lat == 0:
        return 59
    if abs(lat) >= 87:
        return 1 if abs(lat) > 87 else 2
    a = 1 - math.cos(math.pi / 30)
    b = math.cos(math.pi / 180 * abs(lat)) ** 2
    return int(math.floor(2 * math.pi / math.acos(1 - a / b)))


def cpr_global(even: tuple[int, int], odd: tuple[int, int], newest_odd: bool) -> tuple[float, float] | None:
    le, lo_ = even[0] / 131072.0, odd[0] / 131072.0
    ne, no = even[1] / 131072.0, odd[1] / 131072.0
    j = math.floor(59 * le - 60 * lo_ + 0.5)
    rle = 360.0 / 60 * (j % 60 + le)
    rlo = 360.0 / 59 * (j % 59 + lo_)
    if rle >= 270:
        rle -= 360
    if rlo >= 270:
        rlo -= 360
    if _nl(rle) != _nl(rlo):
        return None
    lat = rlo if newest_odd else rle
    nl = _nl(lat)
    m = math.floor(ne * (nl - 1) - no * nl + 0.5)
    if newest_odd:
        ni = max(nl - 1, 1)
        lon = 360.0 / ni * (m % ni + no)
    else:
        ni = max(nl, 1)
        lon = 360.0 / ni * (m % ni + ne)
    if lon >= 180:
        lon -= 360
    return lat, lon


def cpr_local(cpr: tuple[int, int], odd: bool, ref_lat: float, ref_lon: float) -> tuple[float, float]:
    i = 1 if odd else 0
    yz, xz = cpr[0] / 131072.0, cpr[1] / 131072.0
    dlat = 360.0 / (60 - i)
    j = math.floor(ref_lat / dlat) + math.floor(0.5 + (ref_lat % dlat) / dlat - yz)
    lat = dlat * (j + yz)
    ni = _nl(lat) - i
    dlon = 360.0 / ni if ni > 0 else 360.0
    m = math.floor(ref_lon / dlon) + math.floor(0.5 + (ref_lon % dlon) / dlon - xz)
    lon = dlon * (m + xz)
    return lat, lon


# Position type code -> NIC (NIC supplement A decides between the pairs)
_NIC = {9: 11, 10: 10, 12: 7, 13: 6, 14: 5, 15: 4, 17: 1, 18: 0, 20: 11, 21: 10, 22: 0}


def _nic(tc: int, sup_a: int) -> int:
    if tc == 11:
        return 9 if sup_a else 8
    if tc == 16:
        return 3 if sup_a else 2
    return _NIC.get(tc, 0)


def _alt_baro(code: int) -> float | None:
    if code == 0:
        return None
    if code & 0x10:  # Q bit: 25 ft steps
        n = ((code & 0xFE0) >> 1) | (code & 0xF)
        return float(n * 25 - 1000)
    return None  # Gillham (100 ft) - rare on ADS-B, skipped


def _dist_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


class Tracker:
    """Per-aircraft state built from decoded messages. ``snapshot()`` gives readsb-like dicts."""

    def __init__(self, ref: tuple[float, float] | None = None, max_range_km: float = 700.0):
        self.ref = ref
        self.max_range_km = max_range_km
        self.ac: dict[str, dict[str, Any]] = {}
        self.n_messages = 0
        self.n_bad_crc = 0

    def _get(self, icao: str, now: float) -> dict[str, Any]:
        a = self.ac.get(icao)
        if a is None:
            a = self.ac[icao] = {"hex": icao, "_seen": now}
        a["_seen"] = now
        return a

    def feed(self, msg: bytes, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if len(msg) != 14:
            return False
        df = msg[0] >> 3
        if df not in (17, 18):
            return False
        if not crc_ok(msg):
            self.n_bad_crc += 1
            return False
        self.n_messages += 1
        cf = msg[0] & 7
        icao = msg[1:4].hex()
        me = int.from_bytes(msg[4:11], "big")
        tc = _bits(me, 1, 5)
        a = self._get(icao, now)
        if df == 18:
            a["type"] = "tisb_icao" if cf in (2, 3, 5) else ("adsr_icao" if cf == 6 else "adsb_icao_nt")
            if cf in (2, 3, 5):
                a["tisb"] = ["lat", "lon"]
        else:
            a["type"] = "adsb_icao"
        if 1 <= tc <= 4:
            cat = _bits(me, 6, 3)
            if cat:
                a["category"] = "DCBA"[tc - 1] + str(cat)
            cs = "".join(_CHARSET[_bits(me, 9 + 6 * i, 6)] for i in range(8)).replace("#", "").strip()
            if cs:
                a["flight"] = cs
        elif 9 <= tc <= 18 or 20 <= tc <= 22:
            self._position(a, me, tc, now)
        elif tc == 19:
            self._velocity(a, me)
        elif tc == 31:
            st = _bits(me, 6, 3)
            if st in (0, 1):
                a["version"] = _bits(me, 41, 3)
                a["_sup_a"] = _bits(me, 44, 1)
                a["nac_p"] = _bits(me, 45, 4)
                a["sil"] = _bits(me, 51, 2)
        return True

    def _position(self, a: dict[str, Any], me: int, tc: int, now: float) -> None:
        if tc <= 18:
            alt = _alt_baro(_bits(me, 9, 12))
            if alt is not None:
                a["alt_baro"] = alt
        else:
            m = _bits(me, 9, 12)
            if m:
                a["alt_geom"] = round(m * 3.28084)
        a["nic"] = _nic(tc, int(a.get("_sup_a", 0)))
        odd = bool(_bits(me, 22, 1))
        cpr = (_bits(me, 23, 17), _bits(me, 40, 17))
        a["_odd" if odd else "_even"] = (cpr, now)
        pos = None
        other = a.get("_even" if odd else "_odd")
        if other and now - other[1] <= 10.0:
            ev, od = (other[0], cpr) if odd else (cpr, other[0])
            pos = cpr_global(ev, od, newest_odd=odd)
        if pos is None and a.get("lat") is not None and now - a.get("_pos_t", 0) < 60:
            pos = cpr_local(cpr, odd, a["lat"], a["lon"])
        if pos is None:
            return
        if self.ref is not None and _dist_km(self.ref, pos) > self.max_range_km:
            return
        if a.get("lat") is not None and now - a.get("_pos_t", 0) < 30 and _dist_km((a["lat"], a["lon"]), pos) > 40:
            return  # implausible jump between two fixes - wait for a fresh pair
        a["lat"], a["lon"] = round(pos[0], 6), round(pos[1], 6)
        a["_pos_t"] = now

    def _velocity(self, a: dict[str, Any], me: int) -> None:
        st = _bits(me, 6, 3)
        if st in (1, 2):
            vew, vns = _bits(me, 15, 10), _bits(me, 26, 10)
            if vew and vns:
                k = 4 if st == 2 else 1
                ve = (vew - 1) * k * (-1 if _bits(me, 14, 1) else 1)
                vn = (vns - 1) * k * (-1 if _bits(me, 25, 1) else 1)
                a["gs"] = round(math.hypot(ve, vn), 1)
                a["track"] = round(math.degrees(math.atan2(ve, vn)) % 360, 1)
        elif st in (3, 4) and _bits(me, 14, 1):
            a["track"] = round(_bits(me, 15, 10) * 360 / 1024, 1)  # magnetic heading as best guess
        vr = _bits(me, 38, 9)
        if vr:
            a["baro_rate"] = (vr - 1) * 64 * (-1 if _bits(me, 37, 1) else 1)

    def snapshot(self, now: float | None = None, max_age_s: float = 60.0) -> list[dict[str, Any]]:
        now = time.monotonic() if now is None else now
        out = []
        for icao, a in list(self.ac.items()):
            if now - a["_seen"] > 300:
                del self.ac[icao]
                continue
            if a.get("lat") is None or now - a.get("_pos_t", 0) > max_age_s:
                continue
            rec = {k: v for k, v in a.items() if not k.startswith("_")}
            rec["seen_pos"] = round(now - a["_pos_t"], 1)
            out.append(rec)
        return out
