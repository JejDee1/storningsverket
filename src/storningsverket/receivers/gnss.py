"""Own GNSS sensor (F6): u-blox UBX and NMEA 0183, over serial/USB or TCP.

Reads what a cheap u-blox receiver already reports about interference:

* C/N0 per satellite (UBX NAV-SAT, NMEA GSV) -> mean / per constellation
* jamming indicator (UBX MON-HW jamInd 0–255, MON-RF jamInd per RF block)
  and jamming state (0 unknown, 1 ok, 2 warning, 3 critical)
* fix / fix loss (UBX NAV-PVT fixType, NMEA GGA quality / RMC status)

A fix loss at a known, fixed sensor position is a strong local hint of
interference and feeds the X9 horizon-circle constraint. Nothing is written
to disk here; the manager stores events.
"""

from __future__ import annotations

import struct
import time
from collections import deque
from typing import Any, Callable

try:  # optional at runtime; bundled in the Windows build
    import serial  # type: ignore[import-not-found]  # pyserial
except Exception:  # noqa: BLE001
    serial = None  # type: ignore[assignment]

UBX_SYNC = b"\xb5\x62"
GNSS_ID = {0: "GPS", 1: "SBAS", 2: "Galileo", 3: "BeiDou", 5: "QZSS", 6: "GLONASS", 7: "NavIC"}
NMEA_TALKER = {"GP": "GPS", "GL": "GLONASS", "GA": "Galileo", "GB": "BeiDou", "BD": "BeiDou", "GQ": "QZSS", "GI": "NavIC"}
JAM_STATE = {0: "okänt", 1: "ok", 2: "varning", 3: "kritisk"}


def ubx_checksum(payload: bytes) -> bytes:
    a = b = 0
    for x in payload:
        a = (a + x) & 0xFF
        b = (b + a) & 0xFF
    return bytes((a, b))


def ubx_frame(cls: int, mid: int, payload: bytes) -> bytes:
    body = bytes((cls, mid)) + struct.pack("<H", len(payload)) + payload
    return UBX_SYNC + body + ubx_checksum(body)


class UbxParser:
    """Incremental UBX frame splitter. Yields (cls, id, payload); drops bad checksums."""

    def __init__(self) -> None:
        self.buf = b""
        self.n_bad = 0

    def feed(self, data: bytes) -> list[tuple[int, int, bytes]]:
        self.buf += data
        out: list[tuple[int, int, bytes]] = []
        while True:
            i = self.buf.find(UBX_SYNC)
            if i < 0:
                self.buf = self.buf[-1:] if self.buf.endswith(b"\xb5") else b""
                return out
            if i:
                self.buf = self.buf[i:]
            if len(self.buf) < 8:
                return out
            ln = struct.unpack_from("<H", self.buf, 4)[0]
            if ln > 8192:
                self.buf = self.buf[2:]
                self.n_bad += 1
                continue
            total = 6 + ln + 2
            if len(self.buf) < total:
                return out
            frame = self.buf[:total]
            self.buf = self.buf[total:]
            if ubx_checksum(frame[2:6 + ln]) != frame[6 + ln:]:
                self.n_bad += 1
                continue
            out.append((frame[2], frame[3], frame[6:6 + ln]))


def split_nmea_and_ubx(data: bytes) -> tuple[list[str], bytes]:
    """Separate NMEA text lines from binary UBX in a mixed stream chunk.

    Returns (complete NMEA lines, bytes that may hold UBX). Callers keep a
    small text buffer for partial NMEA lines themselves.
    """
    lines: list[str] = []
    rest = bytearray()
    i = 0
    n = len(data)
    while i < n:
        if data[i] == 0x24:  # '$'
            j = data.find(b"\n", i)
            if j < 0:
                rest += data[i:]
                break
            lines.append(data[i:j].decode("ascii", "ignore").strip())
            i = j + 1
        else:
            rest.append(data[i])
            i += 1
    return lines, bytes(rest)


def _nmea_ok(sentence: str) -> bool:
    star = sentence.rfind("*")
    if star < 0:
        return True
    cs = 0
    for c in sentence[1:star]:
        cs ^= ord(c)
    try:
        return int(sentence[star + 1:star + 3], 16) == cs
    except ValueError:
        return False


def _nmea_coord(v: str, hemi: str) -> float | None:
    if not v:
        return None
    try:
        dot = v.index(".")
        deg = float(v[: dot - 2])
        minutes = float(v[dot - 2:])
    except (ValueError, IndexError):
        return None
    x = deg + minutes / 60.0
    return -x if hemi in ("S", "W") else x


class GnssState:
    """Live state of one GNSS sensor plus a short event log (fix loss / jamming)."""

    def __init__(self, *, on_event: Callable[[dict[str, Any]], None] | None = None,
                 jam_ind_warn: int = 100, cno_drop_db: float = 8.0, clock: Callable[[], float] = time.time):
        self.on_event = on_event
        self.jam_ind_warn = jam_ind_warn
        self.cno_drop_db = cno_drop_db
        self.clock = clock
        self.fix: bool | None = None
        self.fix_type: int | None = None
        self.lat: float | None = None
        self.lon: float | None = None
        self.alt_m: float | None = None
        self.num_sv: int | None = None
        self.cno: dict[str, list[float]] = {}
        self._gsv: dict[str, dict[int, float]] = {}
        self.jam_ind: int | None = None
        self.jam_state: int | None = None
        self.rf_jam: list[int] = []
        self.cno_baseline: float | None = None
        self.last_fix_t: float | None = None
        self.n_msgs = 0
        self.events: deque[dict[str, Any]] = deque(maxlen=200)
        self._jam_flag = False
        self._cno_flag = False

    # ---- derived
    @property
    def mean_cno(self) -> float | None:
        vals = [v for vs in self.cno.values() for v in vs if v > 0]
        return round(sum(vals) / len(vals), 1) if vals else None

    def per_constellation(self) -> dict[str, float]:
        return {k: round(sum(v) / len(v), 1) for k, v in self.cno.items() if v}

    def snapshot(self) -> dict[str, Any]:
        return {
            "fix": self.fix, "fix_type": self.fix_type, "lat": self.lat, "lon": self.lon, "alt_m": self.alt_m,
            "num_sv": self.num_sv, "mean_cno": self.mean_cno, "cno": self.per_constellation(),
            "cno_baseline": None if self.cno_baseline is None else round(self.cno_baseline, 1),
            "jam_ind": self.jam_ind, "jam_state": self.jam_state,
            "jam_state_text": JAM_STATE.get(self.jam_state or 0, "okänt") if self.jam_state is not None else None,
            "rf_jam": list(self.rf_jam), "messages": self.n_msgs, "events": list(self.events)[-20:],
        }

    def _emit(self, kind: str, detail: str, **extra: Any) -> None:
        ev = {"t": self.clock(), "kind": kind, "detail": detail, "lat": self.lat, "lon": self.lon,
              "alt_m": self.alt_m, "mean_cno": self.mean_cno, "jam_ind": self.jam_ind, **extra}
        self.events.append(ev)
        if self.on_event:
            try:
                self.on_event(ev)
            except Exception:  # noqa: BLE001 - storage must never stop the reader
                pass

    # ---- updates
    def set_fix(self, ok: bool, fix_type: int | None = None) -> None:
        self.fix_type = fix_type if fix_type is not None else self.fix_type
        if ok:
            self.last_fix_t = self.clock()
            if self.fix is False:
                self._emit("fix_back", "Fix tillbaka.")
        elif self.fix is True:
            self._emit("fix_loss", "Egen GNSS tappade fix vid känd position — möjlig störning nära sensorn.")
        self.fix = ok

    def set_cno(self, constellation: str, values: list[float]) -> None:
        self.cno[constellation] = [float(v) for v in values if v is not None]
        m = self.mean_cno
        if m is None:
            return
        if self.fix and not self._cno_flag:
            self.cno_baseline = m if self.cno_baseline is None else 0.98 * self.cno_baseline + 0.02 * m
        if self.cno_baseline is not None:
            drop = self.cno_baseline - m
            if drop >= self.cno_drop_db and not self._cno_flag:
                self._cno_flag = True
                self._emit("cno_drop", f"C/N0 föll {drop:.1f} dB under normalnivån ({m:.1f} dB-Hz).", drop_db=round(drop, 1))
            elif drop < self.cno_drop_db / 2 and self._cno_flag:
                self._cno_flag = False

    def set_jam(self, jam_ind: int | None = None, jam_state: int | None = None) -> None:
        if jam_ind is not None:
            self.jam_ind = int(jam_ind)
        if jam_state is not None:
            self.jam_state = int(jam_state)
        bad = (self.jam_ind is not None and self.jam_ind >= self.jam_ind_warn) or (self.jam_state in (2, 3))
        if bad and not self._jam_flag:
            self._jam_flag = True
            st = JAM_STATE.get(self.jam_state or 0, "okänt")
            self._emit("jamming", f"Mottagarens störindikator: jamInd {self.jam_ind}, läge {st}.")
        elif not bad and self._jam_flag:
            self._jam_flag = False
            self._emit("jamming_end", "Störindikatorn normal igen.")

    # ---- UBX
    def handle_ubx(self, cls: int, mid: int, p: bytes) -> None:
        self.n_msgs += 1
        if cls == 0x01 and mid == 0x07 and len(p) >= 92:  # NAV-PVT
            fix_type = p[20]
            flags = p[21]
            num_sv = p[23]
            lon, lat = struct.unpack_from("<ii", p, 24)
            h_msl = struct.unpack_from("<i", p, 36)[0]
            self.num_sv = num_sv
            ok = fix_type in (2, 3, 4) and bool(flags & 0x01)
            if ok:
                self.lat, self.lon, self.alt_m = lat * 1e-7, lon * 1e-7, h_msl / 1000.0
            self.set_fix(ok, fix_type)
        elif cls == 0x01 and mid == 0x35 and len(p) >= 8:  # NAV-SAT
            num = p[5]
            per: dict[str, list[float]] = {}
            for k in range(num):
                off = 8 + 12 * k
                if off + 12 > len(p):
                    break
                gid, _svid, cno = p[off], p[off + 1], p[off + 2]
                if cno:
                    per.setdefault(GNSS_ID.get(gid, str(gid)), []).append(float(cno))
            self.cno = {}
            for k2, v in per.items():
                self.set_cno(k2, v)
        elif cls == 0x0A and mid == 0x09 and len(p) >= 60:  # MON-HW
            flags = p[22]
            jam_state = (flags >> 2) & 0x03
            jam_ind = p[45]
            self.set_jam(jam_ind, jam_state)
        elif cls == 0x0A and mid == 0x38 and len(p) >= 4:  # MON-RF
            n = p[1]
            rf: list[int] = []
            state = 0
            for k in range(n):
                off = 4 + 24 * k
                if off + 24 > len(p):
                    break
                state = max(state, p[off + 1] & 0x03)  # flags: jammingState
                rf.append(p[off + 16])  # jamInd
            self.rf_jam = rf
            if rf:
                self.set_jam(max(rf), state)

    # ---- NMEA
    def handle_nmea(self, line: str) -> None:
        line = line.strip()
        if not line.startswith("$") or not _nmea_ok(line):
            return
        body = line[1:].split("*", 1)[0]
        f = body.split(",")
        if len(f[0]) < 5:
            return
        talker, typ = f[0][:2], f[0][2:5]
        self.n_msgs += 1
        if typ == "GGA" and len(f) >= 10:
            q = int(f[6] or 0) if f[6].isdigit() else 0
            if q > 0:
                self.lat, self.lon = _nmea_coord(f[2], f[3]), _nmea_coord(f[4], f[5])
                try:
                    self.alt_m = float(f[9]) if f[9] else self.alt_m
                except ValueError:
                    pass
            try:
                self.num_sv = int(f[7]) if f[7] else self.num_sv
            except ValueError:
                pass
            self.set_fix(q > 0, 3 if q > 0 else 0)
        elif typ == "RMC" and len(f) >= 3:
            if f[2] == "V" and self.fix is True:
                self.set_fix(False, 0)
        elif typ == "GSV" and len(f) >= 4:
            cons = NMEA_TALKER.get(talker, talker)
            try:
                total, idx = int(f[1]), int(f[2])
            except ValueError:
                return
            cur = self._gsv.setdefault(cons, {})
            if idx == 1:
                cur.clear()
            for k in range(4, len(f) - 3, 4):
                try:
                    prn = int(f[k])
                    snr = float(f[k + 3]) if f[k + 3] else 0.0
                except (ValueError, IndexError):
                    continue
                if snr > 0:
                    cur[prn] = snr
            if idx == total:
                self.set_cno(cons, list(cur.values()))

    def feed_bytes(self, data: bytes, ubx: UbxParser, text_buf: list[bytes]) -> None:
        """Feed a raw chunk (mixed NMEA + UBX)."""
        data = (text_buf[0] if text_buf else b"") + data
        lines, rest = split_nmea_and_ubx(data)
        text_buf[:] = [b""]
        # keep an unterminated NMEA tail for the next chunk
        if rest.startswith(b"$") and b"\n" not in rest:
            text_buf[0] = rest
            rest = b""
        for ln in lines:
            self.handle_nmea(ln)
        for cls, mid, payload in ubx.feed(rest):
            self.handle_ubx(cls, mid, payload)


def open_serial(device: str, baud: int):  # pragma: no cover - hardware
    if serial is None:
        raise RuntimeError("pyserial saknas – kan inte öppna serieport")
    return serial.Serial(device, baudrate=int(baud or 115200), timeout=1.0)


# ---- builders used by sim_sensors and tests
def nav_pvt(lat: float, lon: float, alt_m: float, *, fix: bool = True, num_sv: int = 14) -> bytes:
    p = bytearray(92)
    p[20] = 3 if fix else 0
    p[21] = 0x01 if fix else 0x00
    p[23] = num_sv if fix else 0
    struct.pack_into("<ii", p, 24, int(round(lon * 1e7)), int(round(lat * 1e7)))
    struct.pack_into("<i", p, 32, int(alt_m * 1000))
    struct.pack_into("<i", p, 36, int(alt_m * 1000))
    return ubx_frame(0x01, 0x07, bytes(p))


def nav_sat(cnos: list[tuple[int, int, int]]) -> bytes:
    p = bytearray(8 + 12 * len(cnos))
    p[4] = 1
    p[5] = len(cnos)
    for k, (gid, svid, cno) in enumerate(cnos):
        off = 8 + 12 * k
        p[off], p[off + 1], p[off + 2] = gid, svid, cno
    return ubx_frame(0x01, 0x35, bytes(p))


def mon_hw(jam_ind: int, jam_state: int) -> bytes:
    p = bytearray(60)
    p[22] = (jam_state & 0x03) << 2
    p[45] = jam_ind & 0xFF
    return ubx_frame(0x0A, 0x09, bytes(p))


def mon_rf(blocks: list[tuple[int, int]]) -> bytes:
    """blocks: (jam_state, jam_ind)."""
    p = bytearray(4 + 24 * len(blocks))
    p[1] = len(blocks)
    for k, (st, ind) in enumerate(blocks):
        off = 4 + 24 * k
        p[off + 1] = st & 0x03
        p[off + 16] = ind & 0xFF
    return ubx_frame(0x0A, 0x38, bytes(p))


def nmea(body: str) -> str:
    cs = 0
    for c in body:
        cs ^= ord(c)
    return f"${body}*{cs:02X}\r\n"
