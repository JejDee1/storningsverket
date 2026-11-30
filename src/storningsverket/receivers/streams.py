"""Frame/line parsers for local receiver streams: BEAST binary, SBS (BaseStation) text."""

from __future__ import annotations

import time
from typing import Any

_BEAST_LEN = {0x31: 2, 0x32: 7, 0x33: 14}  # '1' Mode A/C, '2' Mode S short, '3' Mode S long


class BeastParser:
    """Incremental BEAST parser (readsb/dump1090 port 30005). Yields raw Mode S messages."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.n_frames = 0

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        out: list[bytes] = []
        b = self.buf
        i = 0
        n = len(b)
        while True:
            start = b.find(0x1A, i)
            if start < 0 or start + 1 >= n:
                i = start if start >= 0 else n
                break
            t = b[start + 1]
            if t not in _BEAST_LEN:
                i = start + (2 if t == 0x1A else 1)  # escaped data byte or unknown frame type: resync
                continue
            need = 6 + 1 + _BEAST_LEN[t]  # timestamp + signal + message
            frame = bytearray()
            j = start + 2
            while len(frame) < need and j < n:
                c = b[j]
                if c == 0x1A:
                    if j + 1 >= n:
                        break
                    if b[j + 1] != 0x1A:  # unescaped sync inside a frame: broken frame
                        frame = None  # type: ignore[assignment]
                        break
                    j += 1
                frame.append(c)
                j += 1
            if frame is None:
                i = j
                continue
            if len(frame) < need:
                i = start  # incomplete: wait for more bytes
                break
            self.n_frames += 1
            out.append(bytes(frame[7:]))
            i = j
        del self.buf[:i]
        if len(self.buf) > 65536:
            del self.buf[:-1024]
        return out


def _f(v: str) -> float | None:
    try:
        return float(v) if v.strip() != "" else None
    except ValueError:
        return None


class SbsTracker:
    """SBS-1 / BaseStation CSV (port 30003). No NIC/NACp in this format: integrity stays unknown."""

    def __init__(self) -> None:
        self.ac: dict[str, dict[str, Any]] = {}
        self.n_messages = 0

    def feed_line(self, line: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        p = line.strip().split(",")
        if len(p) < 11 or p[0] != "MSG":
            return False
        icao = p[4].strip().lower()
        if len(icao) != 6 or any(c not in "0123456789abcdef" for c in icao.lstrip("~")):
            return False
        self.n_messages += 1
        a = self.ac.setdefault(icao, {"hex": icao, "type": "sbs"})
        a["_seen"] = now
        g = lambda k: p[k] if len(p) > k else ""  # noqa: E731
        if g(10).strip():
            a["flight"] = g(10).strip()
        alt = _f(g(11))
        if alt is not None:
            a["alt_baro"] = alt
        gs, trk = _f(g(12)), _f(g(13))
        if gs is not None:
            a["gs"] = gs
        if trk is not None:
            a["track"] = trk
        lat, lon = _f(g(14)), _f(g(15))
        if lat is not None and lon is not None and abs(lat) <= 90 and abs(lon) <= 180:
            a["lat"], a["lon"], a["_pos_t"] = lat, lon, now
        vr = _f(g(16))
        if vr is not None:
            a["baro_rate"] = vr
        if g(17).strip():
            a["squawk"] = g(17).strip()
        if g(21).strip() in ("-1", "1") and alt is None:
            a["alt_baro"] = "ground"
        return True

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
