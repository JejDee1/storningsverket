"""Kystverket open AIS (Norway), keyless: a long-lived TCP connection in the background.

153.44.253.27:5631 streams raw NMEA from ~50 Norwegian base stations (coast to 40–60 NM
out, Skagerrak, North Sea near Norway, up to the Barents Sea). Every sentence has an IEC
tag block and the talker is ``!BSVDM`` (base station) – before v0.3.2 only ``!AIVDM`` was
accepted, so this source silently gave 0 vessels. Licence: NLOD, credit Kystverket.

A short sample every minute misses ships that report seldom (at anchor: every 3 min),
so the app keeps one connection open, remembers the newest position per MMSI and
reconnects with back-off. ``snapshot()`` is what the AIS ingest merges.
"""

from __future__ import annotations

import socket
import threading
import time
from typing import Any, Callable

from storningsverket.ais.decode import AisStreamDecoder

HOST = "153.44.253.27"
PORT = 5631
MAX_AGE_S = 900.0


class KystverketCollector:
    def __init__(self, settings: Any, *, host: str = HOST, port: int = PORT,
                 connect: Callable[[tuple[str, int], float], socket.socket] | None = None):
        self.settings = settings
        self.addr = (host, port)
        self.connect = connect or (lambda addr, t: socket.create_connection(addr, timeout=t))
        self.lock = threading.Lock()
        self.latest: dict[str, tuple[float, dict[str, Any]]] = {}
        self.static: dict[str, dict[str, Any]] = {}
        self.n_messages = 0
        self.n_lines = 0
        self.connected = False
        self.last_error: str | None = None
        self.last_rx: float | None = None
        self.connects = 0
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    # -- feeding ---------------------------------------------------------------
    def feed_line(self, decoder: AisStreamDecoder, text: str) -> None:
        from storningsverket.ais.sources import _in_radius, message_to_record

        self.n_lines += 1
        msg = decoder.push_line(text)
        if not msg:
            return
        with self.lock:
            self.n_messages += 1
            if msg.msg_type in (5, 24) and (msg.name or msg.callsign or msg.ship_type):
                old = self.static.get(msg.mmsi, {})
                self.static[msg.mmsi] = {
                    "name": msg.name or old.get("name"),
                    "ship_type": msg.ship_type if msg.ship_type is not None else old.get("ship_type"),
                    "callsign": msg.callsign or old.get("callsign"),
                    "imo": msg.imo or old.get("imo"),
                    "destination": msg.destination or old.get("destination"),
                }
                return
        rec = message_to_record(msg, "kystverket")
        if not rec or not _in_radius(rec["lat"], rec["lon"], self.settings):
            return
        with self.lock:
            self.latest[rec["mmsi"]] = (time.monotonic(), rec)

    def snapshot(self, max_age_s: float = MAX_AGE_S) -> list[dict[str, Any]]:
        now = time.monotonic()
        out = []
        with self.lock:
            for mmsi, (seen, rec) in list(self.latest.items()):
                if now - seen > max_age_s:
                    if now - seen > 4 * max_age_s:
                        self.latest.pop(mmsi, None)
                    continue
                r = dict(rec)
                for k, v in (self.static.get(mmsi) or {}).items():
                    if r.get(k) is None and v is not None:
                        r[k] = v
                out.append(r)
        return out

    # -- connection ------------------------------------------------------------
    def start(self) -> bool:
        if self.thread and self.thread.is_alive():
            return False
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="stv-kystverket", daemon=True)
        self.thread.start()
        return True

    def stop(self) -> None:
        self.stop_event.set()

    def _run(self) -> None:
        backoff = 5.0
        while not self.stop_event.is_set():
            sock = None
            try:
                sock = self.connect(self.addr, 15.0)
                self.connects += 1
                sock.settimeout(2.0)
                self.connected = True
                self.last_error = None
                decoder = AisStreamDecoder()
                buf = b""
                idle_since = time.monotonic()
                while not self.stop_event.is_set():
                    try:
                        chunk = sock.recv(65536)
                    except socket.timeout:
                        if time.monotonic() - idle_since > 120:
                            raise TimeoutError("ingen data på 2 min") from None
                        continue
                    if not chunk:
                        raise ConnectionError("anslutningen stängdes av Kystverket")
                    idle_since = self.last_rx = time.monotonic()
                    backoff = 5.0
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for line in lines:
                        self.feed_line(decoder, line.decode("ascii", "ignore"))
                    if len(buf) > 65536:
                        buf = b""
            except Exception as exc:  # noqa: BLE001 - keep trying, report in status
                self.last_error = _sv_error(exc)
            finally:
                self.connected = False
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            if self.stop_event.wait(backoff):
                return
            backoff = min(120.0, backoff * 2)

    def status(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "n_vessels": len(self.snapshot()),
            "n_messages": self.n_messages,
            "error": self.last_error,
            "last_rx_s": round(time.monotonic() - self.last_rx, 1) if self.last_rx else None,
        }


def _sv_error(exc: BaseException) -> str:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "ingen kontakt (tidsgräns) – brandvägg eller nätet blockerar port 5631?" if "2 min" not in str(exc) else "ingen data på 2 min"
    if isinstance(exc, ConnectionRefusedError):
        return "anslutning nekad"
    if isinstance(exc, OSError) and getattr(exc, "errno", None) in (101, 113, 10051, 10065):
        return "nätet nås inte"
    return f"{type(exc).__name__}: {str(exc)[:120]}"


_COLLECTOR: KystverketCollector | None = None


def get_collector() -> KystverketCollector | None:
    return _COLLECTOR


def start_collector(settings: Any, **kw: Any) -> KystverketCollector | None:
    global _COLLECTOR
    if not getattr(settings.ais, "kystverket", False):
        return None
    if _COLLECTOR is None:
        _COLLECTOR = KystverketCollector(settings, **kw)
    _COLLECTOR.start()
    return _COLLECTOR


def stop_collector() -> None:
    global _COLLECTOR
    if _COLLECTOR is not None:
        _COLLECTOR.stop()
    _COLLECTOR = None
