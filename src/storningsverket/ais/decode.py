"""Minimal ITU-R M.1371 decoder for AIS position and static messages.

No third-party AIS library. Handles AIVDM/AIVDO, optional NMEA-4 tag blocks,
and two-part type 5 messages. Positions use 1/10 000 minute units.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


def _sixbit(c: str) -> int:
    v = ord(c) - 48
    if v > 40:
        v -= 8
    return v & 0x3F


def payload_bits(payload: str) -> str:
    return "".join(f"{_sixbit(c):06b}" for c in payload)


def ubits(bits: str, start: int, width: int) -> int:
    return int(bits[start : start + width], 2)


def sbits(bits: str, start: int, width: int) -> int:
    v = ubits(bits, start, width)
    sign = 1 << (width - 1)
    if v & sign:
        v -= 1 << width
    return v


def ais_text(bits: str, start: int, width: int) -> str:
    chars = []
    for i in range(start, start + width, 6):
        v = ubits(bits, i, 6)
        if v == 0:
            chars.append("@")
        elif v < 32:
            chars.append(chr(v + 64))
        else:
            chars.append(chr(v))
    return "".join(chars).replace("@", " ").strip()


def lon_lat(bits: str, lon_start: int) -> tuple[float | None, float | None]:
    lon_raw = sbits(bits, lon_start, 28)
    lat_raw = sbits(bits, lon_start + 28, 27)
    if lon_raw == 0x6791AC0 or abs(lon_raw) >= 180 * 600000:
        lon = None
    else:
        lon = lon_raw / 600000.0
    if lat_raw == 0x3412140 or abs(lat_raw) >= 90 * 600000:
        lat = None
    else:
        lat = lat_raw / 600000.0
    return lon, lat


def nmea_checksum_ok(sentence: str) -> bool:
    body, _, csum = sentence.strip().partition("*")
    if not csum or not body.startswith("!"):
        # Tag-block prefixed: use the part starting at '!'
        if "!" in body:
            body = body[body.index("!") :]
        else:
            return False
        body, _, csum = (body + "*" + csum).partition("*")
    try:
        expect = int(csum[:2], 16)
    except ValueError:
        return False
    acc = 0
    for ch in body[1:]:
        acc ^= ord(ch)
    return acc == expect


_VDM_RE = re.compile(r"^![A-Z]{2}VD[MO],")


def split_nmea(line: str) -> str | None:
    """Return the !xxVDM/!xxVDO sentence (any talker), stripping IEC tag blocks."""
    raw = line.strip()
    if not raw:
        return None
    if raw.startswith("\\") and "\\!" in raw.replace("\\\\", ""):
        idx = raw.find("!")
        if idx >= 0:
            raw = raw[idx:]
    elif "!" in raw and not raw.startswith("!"):
        raw = raw[raw.index("!") :]
    # Any talker: !AIVDM (own transponder/receiver), !BSVDM (base station – the whole
    # Kystverket open stream), !ABVDM, !ANVDM, !ARVDM, !AXVDM, !SAVDM … and the *VDO variants.
    if _VDM_RE.match(raw):
        return raw
    return None


@dataclass
class AisMessage:
    msg_type: int
    mmsi: str
    lat: float | None = None
    lon: float | None = None
    sog: float | None = None
    cog: float | None = None
    heading: int | None = None
    nav_stat: int | None = None
    name: str | None = None
    ship_type: int | None = None
    callsign: str | None = None
    imo: str | None = None
    destination: str | None = None
    pos_acc: bool | None = None
    channel: str = ""
    raw: str = ""


@dataclass
class MultipartBuffer:
    parts: dict[int, str] = field(default_factory=dict)
    total: int = 0
    channel: str = ""
    fill_bits: int = 0

    def add(self, seq: int, payload: str, total: int, channel: str, fill_bits: int) -> str | None:
        self.total = total
        self.channel = channel
        self.fill_bits = fill_bits
        self.parts[seq] = payload
        if len(self.parts) == total and all(i in self.parts for i in range(1, total + 1)):
            return "".join(self.parts[i] for i in range(1, total + 1))
        return None


def bits_to_payload(bitstring: str) -> str:
    """Test helper: pack a bit string into an AIS payload."""
    if len(bitstring) % 6:
        bitstring += "0" * (6 - len(bitstring) % 6)
    out = []
    for i in range(0, len(bitstring), 6):
        v = int(bitstring[i : i + 6], 2)
        out.append(chr(v + 48) if v < 40 else chr(v + 56))
    return "".join(out)


def _sog(raw: int) -> float | None:
    if raw == 1023:
        return None
    return raw / 10.0


def _cog(raw: int) -> float | None:
    if raw == 3600:
        return None
    return raw / 10.0


def _heading(raw: int) -> int | None:
    if raw == 511:
        return None
    return raw


def decode_payload(payload: str, *, channel: str = "", raw: str = "", fill_bits: int = 0) -> AisMessage | None:
    bits = payload_bits(payload)
    if fill_bits:
        bits = bits[: max(0, len(bits) - fill_bits)]
    if len(bits) < 38:
        return None
    msg_type = ubits(bits, 0, 6)
    mmsi = f"{ubits(bits, 8, 30):09d}"
    msg = AisMessage(msg_type=msg_type, mmsi=mmsi, channel=channel, raw=raw)
    if msg_type in (1, 2, 3) and len(bits) >= 137:
        msg.nav_stat = ubits(bits, 38, 4)
        msg.sog = _sog(ubits(bits, 50, 10))
        msg.pos_acc = bool(ubits(bits, 60, 1))
        msg.lon, msg.lat = lon_lat(bits, 61)
        msg.cog = _cog(ubits(bits, 116, 12))
        msg.heading = _heading(ubits(bits, 128, 9))
        return msg
    if msg_type == 18 and len(bits) >= 133:
        msg.sog = _sog(ubits(bits, 46, 10))
        msg.pos_acc = bool(ubits(bits, 56, 1))
        msg.lon, msg.lat = lon_lat(bits, 57)
        msg.cog = _cog(ubits(bits, 112, 12))
        msg.heading = _heading(ubits(bits, 124, 9))
        return msg
    if msg_type == 19 and len(bits) >= 307:
        msg.sog = _sog(ubits(bits, 46, 10))
        msg.pos_acc = bool(ubits(bits, 56, 1))
        msg.lon, msg.lat = lon_lat(bits, 57)
        msg.cog = _cog(ubits(bits, 112, 12))
        msg.heading = _heading(ubits(bits, 124, 9))
        msg.name = ais_text(bits, 143, 120)
        msg.ship_type = ubits(bits, 263, 8)
        return msg
    if msg_type == 5 and len(bits) >= 421:
        msg.ship_type = ubits(bits, 232, 8)
        msg.name = ais_text(bits, 112, 120)
        imo = ubits(bits, 40, 30)
        msg.imo = str(imo) if imo else None
        msg.callsign = ais_text(bits, 70, 42) or None
        msg.destination = ais_text(bits, 302, 120) or None
        return msg
    if msg_type == 24 and len(bits) >= 160:
        # Class B static data: part A = name, part B = ship type + call sign
        part = ubits(bits, 38, 2)
        if part == 0:
            msg.name = ais_text(bits, 40, 120) or None
        elif part == 1 and len(bits) >= 132:
            msg.ship_type = ubits(bits, 40, 8) or None
            msg.callsign = ais_text(bits, 90, 42) or None
        return msg
    return msg if msg_type else None


class AisStreamDecoder:
    """Reassemble multi-sentence AIVDM and yield decoded messages."""

    def __init__(self) -> None:
        self._buf: dict[tuple[str, str], MultipartBuffer] = {}

    def push_line(self, line: str) -> AisMessage | None:
        sentence = split_nmea(line)
        if not sentence:
            return None
        # checksum is advisory; keep the sentence even if the trailer is truncated
        try:
            fields = sentence.split(",")
            total = int(fields[1])
            seq = int(fields[2])
            msg_id = fields[3] or ""
            channel = fields[4] or ""
            payload = fields[5]
            fill_and_csum = fields[6] if len(fields) > 6 else "0"
            fill_bits = int(fill_and_csum.split("*")[0] or "0")
        except (IndexError, ValueError):
            return None
        if total == 1:
            return decode_payload(payload, channel=channel, raw=sentence, fill_bits=fill_bits)
        # Multi-part messages from different base stations (Kystverket: tag block "s:<station>")
        # can share the sequential id; keep them apart by source.
        src = ""
        raw_line = line.strip()
        if raw_line.startswith("\\"):
            for part in raw_line[1:].split("\\", 1)[0].split("*", 1)[0].split(","):
                if part.startswith("s:"):
                    src = part[2:]
        key = (src + "|" + msg_id, channel)
        buf = self._buf.get(key) or MultipartBuffer()
        assembled = buf.add(seq, payload, total, channel, fill_bits)
        if assembled is None:
            self._buf[key] = buf
            return None
        self._buf.pop(key, None)
        return decode_payload(assembled, channel=channel, raw=sentence, fill_bits=buf.fill_bits)
