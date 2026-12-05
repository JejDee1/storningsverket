"""Background readers for optional own receivers, with status and connection tests.

ADS-B (readsb / dump1090 / dump1090-fa):
  * ``beast`` - binary BEAST over TCP (normally port 30005). Full ADS-B incl. NIC/NACp.
  * ``sbs``   - SBS-1/BaseStation CSV over TCP (port 30003). No NIC/NACp in this format.
  * ``json``  - aircraft.json over HTTP or a file path (polled every 5 s).
AIS (AIS-catcher, rtl-ais, any NMEA 0183 AIVDM/AIVDO source):
  * ``tcp``   - connect to a TCP server that sends NMEA lines.
  * ``udp``   - listen for NMEA datagrams (AIS-catcher/rtl-ais default 10110).

Any number of sensors may run at once (v0.3.3, ``sensors:`` list); each has its own id, which
tags every target it delivers (source ``egen:<typ>@<id>``). With kind ``av`` (off) no thread runs.
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import asdict
from typing import Any

from storningsverket.receivers.modes import Tracker
from storningsverket.receivers.streams import BeastParser, SbsTracker

ADSB_KINDS = ("av", "beast", "sbs", "json")
AIS_KINDS = ("av", "tcp", "udp")
DEFAULT_PORTS = {"beast": 30005, "sbs": 30003, "tcp": 10110, "udp": 10110}
DEFAULT_JSON_URL = "http://127.0.0.1:8080/data/aircraft.json"
LABEL = {
    "beast": "BEAST", "sbs": "SBS", "json": "JSON", "tcp": "NMEA TCP", "udp": "NMEA UDP",
    "ais-http": "AIS JSON/HTTP", "ais-ws": "AIS WEBSOCKET", "gnss": "GNSS",
}



IDLE_S = 90.0  # v0.5.0 watchdog: a half-open link that sends nothing for this long is reconnected


def _idle_check(since: float) -> None:
    if time.monotonic() - since > IDLE_S:
        raise TimeoutError(f"ingen data på {int(IDLE_S)} s, ansluter om")

class ReceiverError(ValueError):
    pass


def validate_input(family: str, raw: dict[str, Any]) -> dict[str, Any]:
    kinds = ADSB_KINDS if family == "adsb" else AIS_KINDS
    kind = str(raw.get("kind") or "av").strip().lower()
    if kind not in kinds:
        raise ReceiverError(f"Okänd typ '{kind}'. Tillåtna: {', '.join(kinds)}.")
    host = str(raw.get("host") or "127.0.0.1").strip()
    if not host or len(host) > 253 or any(c in host for c in " /\\\"'#:\n\t") and not _is_ipv6(host):
        raise ReceiverError("Ogiltig värd (t.ex. 127.0.0.1 eller raspberrypi.local).")
    try:
        port = int(raw.get("port") or DEFAULT_PORTS.get(kind, 0))
    except (TypeError, ValueError) as exc:
        raise ReceiverError("Porten måste vara ett heltal.") from exc
    if kind not in ("av", "json") and not (1 <= port <= 65535):
        raise ReceiverError("Porten ska vara 1–65535.")
    url = str(raw.get("url") or "").strip()
    if kind == "json":
        url = url or DEFAULT_JSON_URL
        if len(url) > 400 or any(c in url for c in "\"'\n\t#"):
            raise ReceiverError("Ogiltig adress till aircraft.json.")
    out = {"kind": kind, "host": host, "port": port if kind != "av" else int(raw.get("port") or 0), "url": url}
    out.update(validate_position(raw))
    return out


LIST_KIND_TO_INPUT = {"beast": "beast", "sbs": "sbs", "json": "json", "nmea-tcp": "tcp", "nmea-udp": "udp", "av": "av",
                      "ais-http": "ais-http", "ais-ws": "ais-ws", "gnss": "gnss"}
KIND_LABEL = {"av": "AV", "beast": "ADS-B BEAST", "sbs": "ADS-B SBS", "json": "ADS-B JSON", "nmea-tcp": "AIS NMEA TCP", "nmea-udp": "AIS NMEA UDP", "ais-http": "AIS JSON/HTTP", "ais-ws": "AIS WebSocket", "gnss": "GNSS u-blox"}
MAX_SENSORS = 200  # practical guard only; the UI has no limit


def _clean_text(v: Any, n: int = 40) -> str:
    return "".join(c for c in str(v or "") if c.isprintable() and c not in '"\\{}[]#:').strip()[:n]


def validate_sensor(raw: dict[str, Any], index: int = 0) -> dict[str, Any]:
    """One entry of the ``sensors:`` list -> clean dict (SensorConfig fields). Swedish errors."""
    from storningsverket.config import SENSOR_KIND_ALIAS, SENSOR_KINDS, sensor_family

    raw = raw if isinstance(raw, dict) else {}
    kind = str(raw.get("kind") or "av").strip().lower()
    kind = SENSOR_KIND_ALIAS.get(kind, kind)
    if kind not in SENSOR_KINDS:
        raise ReceiverError(f"Okänd typ '{kind}'. Tillåtna: {', '.join(SENSOR_KINDS)}.")
    sid = "".join(c for c in str(raw.get("id") or "") if c.isalnum() or c in "-_")[:24]
    if not sid:
        import secrets
        sid = "s" + secrets.token_hex(3)
    if kind in ("gnss", "ais-http", "ais-ws"):
        host = str(raw.get("host") or "127.0.0.1").strip()
        try:
            port = int(raw.get("port") or (0 if kind in ("ais-http", "ais-ws") else 2947))
        except (TypeError, ValueError):
            port = 0
        device = _clean_text(raw.get("device") or "", 80)
        try:
            baud = int(raw.get("baud") or 115200)
        except (TypeError, ValueError):
            baud = 115200
        url = str(raw.get("url") or "").strip() if kind in ("ais-http", "ais-ws", "json") else ""
        pos = validate_position({**raw, "name": raw.get("place_name") or ""})
        out = {
            "id": sid, "name": _clean_text(raw.get("name")), "kind": kind,
            "host": host, "port": port, "url": url,
            "position": pos["position"], "place_name": pos["name"] if pos["position"] == "egen" else "",
            "lat": pos["lat"], "lon": pos["lon"], "alt_m": pos["alt_m"],
        }
        if kind == "gnss":
            out["device"] = device
            out["baud"] = baud
        return out
    fam = sensor_family(kind) or "adsb"
    inp = validate_input(fam, {**raw, "kind": LIST_KIND_TO_INPUT[kind], "name": raw.get("place_name") or ""})
    return {
        "id": sid, "name": _clean_text(raw.get("name")), "kind": kind,
        "host": inp["host"], "port": inp["port"], "url": inp["url"] if kind == "json" else "",
        "position": inp["position"], "place_name": inp["name"] if inp["position"] == "egen" else "",
        "lat": inp["lat"], "lon": inp["lon"], "alt_m": inp["alt_m"],
    }


def validate_sensors(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ReceiverError("Sensorlistan saknas.")
    if len(items) > MAX_SENSORS:
        raise ReceiverError(f"Högst {MAX_SENSORS} sensorer.")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    udp: dict[tuple[str, int], int] = {}
    for i, raw in enumerate(items):
        try:
            d = validate_sensor(raw, i)
        except ReceiverError as exc:
            nm = _clean_text((raw or {}).get("name")) if isinstance(raw, dict) else ""
            raise ReceiverError(f"Sensor {i + 1}{' (' + nm + ')' if nm else ''}: {exc}") from exc
        base, n = d["id"], 2
        while d["id"] in seen:
            d["id"] = f"{base}-{n}"
            n += 1
        seen.add(d["id"])
        if d["kind"] == "nmea-udp":
            k = (d["host"], d["port"])
            if k in udp:
                raise ReceiverError(f"Sensor {i + 1}: UDP-port {d['port']} används redan av sensor {udp[k] + 1} – välj en annan port.")
            udp[k] = i
        out.append(d)
    return out


def validate_position(raw: dict[str, Any]) -> dict[str, Any]:
    """Sensorplats. 'hem' (default, alias 'pejlplats') follows the pejlplats; 'egen' needs lat/lon."""
    pos = str(raw.get("position") or "hem").strip().lower()
    pos = {"pejlplats": "hem", "sensorplats": "egen"}.get(pos, pos)
    if pos not in ("hem", "egen"):
        raise ReceiverError("Position ska vara 'hem' (samma som pejlplatsen) eller 'egen' (egen sensorplats).")
    name = "".join(c for c in str(raw.get("name") or "") if c.isprintable() and c not in '"\\{}[]#:').strip()[:40]

    def num(key: str, lo: float, hi: float, label: str) -> float | None:
        v = raw.get(key)
        if v is None or str(v).strip() == "":
            return None
        try:
            f = float(str(v).replace(",", "."))
        except ValueError as exc:
            raise ReceiverError(f"{label} måste vara ett tal.") from exc
        if not (lo <= f <= hi) or f != f:
            raise ReceiverError(f"{label} ska vara mellan {lo:g} och {hi:g}.")
        return round(f, 5)

    lat = num("lat", -90, 90, "Latitud")
    lon = num("lon", -180, 180, "Longitud")
    alt = num("alt_m", -500, 9000, "Antennhöjd")
    if pos == "egen" and (lat is None or lon is None):
        raise ReceiverError("Egen sensorplats kräver latitud och longitud (decimalgrader).")
    if pos == "hem":
        return {"position": "hem", "name": "", "lat": None, "lon": None, "alt_m": alt}
    return {"position": "egen", "name": name, "lat": lat, "lon": lon, "alt_m": alt}


SENSOR_DEFAULT_NAME = {"adsb": "ADS-B-sensor", "ais": "AIS-sensor"}


def receiver_position(settings: Any, cfg: dict[str, Any], family: str = "") -> dict[str, Any]:
    """Effective antenna position: own one, else the current home (follows home changes)."""
    if cfg.get("position") == "egen" and cfg.get("lat") is not None and cfg.get("lon") is not None:
        return {"follows_home": False, "name": cfg.get("name") or SENSOR_DEFAULT_NAME.get(family, "Sensor"), "lat": float(cfg["lat"]), "lon": float(cfg["lon"]), "alt_m": cfg.get("alt_m")}
    h = settings.home
    return {"follows_home": True, "name": h.name, "lat": float(h.lat), "lon": float(h.lon), "alt_m": cfg.get("alt_m")}


def _is_ipv6(host: str) -> bool:
    try:
        socket.inet_pton(socket.AF_INET6, host)
        return True
    except OSError:
        return False


class Input:
    """One receiver connection (thread). Keeps targets in memory; never writes to disk."""

    def __init__(self, family: str, cfg: dict[str, Any], ref: tuple[float, float] | None = None, sensor_id: str = ""):
        self.family = family
        self.sensor_id = sensor_id
        self.cfg = dict(cfg)
        self.kind = cfg["kind"]
        self.ref = ref
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.connected = False
        self.error: str | None = None
        self.n_messages = 0
        self.n_bad = 0
        self.last_msg: float | None = None
        self.started = time.monotonic()
        # stores
        self.modes = Tracker(ref=ref)
        self.sbs = SbsTracker()
        self.json_ac: list[dict[str, Any]] = []
        self.json_t = 0.0
        self.vessels: dict[str, tuple[float, dict[str, Any]]] = {}
        self.static: dict[str, dict[str, Any]] = {}
        self._decoder = None
        self.gnss = None
        self.on_gnss_event = None
        if self.kind == "gnss":
            from storningsverket.receivers.gnss import GnssState

            self.gnss = GnssState(on_event=self._gnss_event)

    # ---- lifecycle
    def start(self) -> None:
        if self.kind == "av":
            return
        self.thread = threading.Thread(target=self._run, name=f"stv-recv-{self.sensor_id or self.family}-{self.kind}", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def _gnss_event(self, ev: dict[str, Any]) -> None:
        cb = self.on_gnss_event
        if cb is not None:
            cb(self, ev)

    @property
    def target(self) -> str:
        if self.kind == "json":
            return self.cfg.get("url") or DEFAULT_JSON_URL
        if self.kind in ("ais-http", "ais-ws"):
            return self.cfg.get("url") or ""
        if self.kind == "gnss" and self.cfg.get("device"):
            return f"{self.cfg['device']} @ {int(self.cfg.get('baud') or 115200)} baud"
        if self.kind == "udp":
            return f"udp://{self.cfg['host']}:{self.cfg['port']} (lyssnar)"
        return f"{self.cfg['host']}:{self.cfg['port']}"

    def _run(self) -> None:
        backoff = 2.0
        while not self.stop_event.is_set():
            try:
                self.run_once(None)
                backoff = 2.0
            except Exception as exc:  # noqa: BLE001
                self.error = _err(exc)
            self.connected = False
            if self.stop_event.wait(backoff):
                return
            backoff = min(30.0, backoff * 2)  # v0.5.0: keep retrying, at most every 30 s

    def run_once(self, seconds: float | None) -> None:
        """Connect and read until stopped (or for ``seconds`` - used by the connection test)."""
        deadline = None if seconds is None else time.monotonic() + seconds
        if self.kind == "json":
            self._poll_json(deadline)
        elif self.kind == "ais-http":
            self._poll_ais_http(deadline)
        elif self.kind == "ais-ws":
            self._read_ais_ws(deadline)
        elif self.kind == "gnss":
            self._read_gnss(deadline)
        elif self.kind == "udp":
            self._read_udp(deadline)
        else:
            self._read_tcp(deadline)

    def _done(self, deadline: float | None) -> bool:
        return self.stop_event.is_set() or (deadline is not None and time.monotonic() >= deadline)

    # ---- readers
    def _read_tcp(self, deadline: float | None) -> None:
        sock = socket.create_connection((self.cfg["host"], int(self.cfg["port"])), timeout=5)
        try:
            sock.settimeout(1.0)
            self.connected, self.error = True, None
            beast = BeastParser() if self.kind == "beast" else None
            buf = b""
            idle = time.monotonic()
            while not self._done(deadline):
                try:
                    chunk = sock.recv(16384)
                except socket.timeout:
                    _idle_check(idle)
                    continue
                if not chunk:
                    raise ConnectionError("anslutningen stängdes av mottagaren")
                idle = time.monotonic()
                if beast is not None:
                    for msg in beast.feed(chunk):
                        if self.modes.feed(msg):
                            self._count()
                    continue
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self._line(line.decode("ascii", "ignore"))
                if len(buf) > 65536:
                    buf = b""
        finally:
            self.connected = False
            try:
                sock.close()
            except OSError:
                pass

    def _read_udp(self, deadline: float | None) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.cfg["host"], int(self.cfg["port"])))
            sock.settimeout(1.0)
            self.connected, self.error = True, None
            while not self._done(deadline):
                try:
                    data, _ = sock.recvfrom(65536)
                except socket.timeout:
                    continue
                for line in data.decode("ascii", "ignore").splitlines():
                    self._line(line)
        finally:
            self.connected = False
            sock.close()

    def _poll_json(self, deadline: float | None) -> None:
        from storningsverket.adsb.client import fetch_readsb

        while not self._done(deadline):
            payload = fetch_readsb(self.cfg.get("url") or DEFAULT_JSON_URL, timeout=5.0)
            ac = payload.get("aircraft") or payload.get("ac") or []
            with self.lock:
                self.json_ac = [a for a in ac if isinstance(a, dict) and a.get("hex")]
                self.json_t = time.monotonic()
            self.connected, self.error = True, None
            self.n_messages += 1
            self.last_msg = time.monotonic()
            if self.stop_event.wait(5.0 if deadline is None else 0.5):
                return
            if deadline is not None:
                return

    def _store_vessels(self, recs: list[dict[str, Any]]) -> None:
        now = time.monotonic()
        with self.lock:
            for rec in recs:
                rec["source"] = self.source_tag
                self.vessels[rec["mmsi"]] = (now, rec)

    def _poll_ais_http(self, deadline: float | None) -> None:
        import httpx

        from storningsverket.ais.generic import records_from_payload

        url = self.cfg.get("url") or ""
        if not url:
            raise ValueError("ingen URL angiven")
        interval = max(5.0, float(self.cfg.get("poll_s") or 10.0))
        with httpx.Client(timeout=10.0, follow_redirects=True, headers={"User-Agent": "Storningsverket/Pejl m/26"}) as http:
            while not self._done(deadline):
                r = http.get(url)
                r.raise_for_status()
                recs = records_from_payload(r.json(), self.source_tag)
                self._store_vessels(recs)
                self.connected, self.error = True, None
                self.n_messages += 1
                self.last_msg = time.monotonic()
                if deadline is not None:
                    return
                if self.stop_event.wait(interval):
                    return

    def _read_ais_ws(self, deadline: float | None) -> None:
        import json as _json

        from websockets.sync.client import connect as ws_connect

        from storningsverket.ais.generic import records_from_payload

        url = self.cfg.get("url") or ""
        if not url:
            raise ValueError("ingen URL angiven")
        # ping_interval=None: many small AIS relays do not answer WebSocket pings.
        with ws_connect(url, open_timeout=8, close_timeout=2, max_size=4 * 1024 * 1024, ping_interval=None) as ws:
            self.connected, self.error = True, None
            idle = time.monotonic()
            while not self._done(deadline):
                try:
                    msg = ws.recv(timeout=1.0)
                except TimeoutError:
                    _idle_check(idle)
                    continue
                idle = time.monotonic()
                if isinstance(msg, bytes):
                    msg = msg.decode("utf-8", "ignore")
                text = msg.strip()
                if not text:
                    continue
                if text.startswith("!") or text.startswith("\\"):
                    for ln in text.splitlines():
                        self._line(ln)
                    continue
                try:
                    payload = _json.loads(text)
                except ValueError:
                    self.n_bad += 1
                    continue
                recs = records_from_payload(payload, self.source_tag)
                if recs:
                    self._store_vessels(recs)
                    self._count()

    def _read_gnss(self, deadline: float | None) -> None:
        from storningsverket.receivers.gnss import UbxParser, open_serial

        assert self.gnss is not None
        ubx = UbxParser()
        tail: list[bytes] = [b""]
        dev = (self.cfg.get("device") or "").strip()
        if dev:
            port = open_serial(dev, int(self.cfg.get("baud") or 115200))
            read = lambda: port.read(4096)  # noqa: E731
            close = port.close
        else:
            sock = socket.create_connection((self.cfg["host"], int(self.cfg["port"])), timeout=5)
            sock.settimeout(1.0)

            def read() -> bytes:
                try:
                    chunk = sock.recv(16384)
                except socket.timeout:
                    return b""
                if not chunk:
                    raise ConnectionError("anslutningen stängdes av GNSS-mottagaren")
                return chunk

            close = sock.close
        try:
            self.connected, self.error = True, None
            idle = time.monotonic()
            while not self._done(deadline):
                chunk = read()
                if not chunk:
                    _idle_check(idle)
                    continue
                idle = time.monotonic()
                m0 = self.gnss.n_msgs
                with self.lock:
                    self.gnss.feed_bytes(chunk, ubx, tail)
                if self.gnss.n_msgs > m0:
                    self.n_messages += self.gnss.n_msgs - m0
                    self.last_msg = time.monotonic()
                self.n_bad = ubx.n_bad
        finally:
            self.connected = False
            try:
                close()
            except OSError:
                pass

    def _count(self) -> None:
        self.n_messages += 1
        self.last_msg = time.monotonic()

    def _line(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if self.kind == "sbs":
            if self.sbs.feed_line(text):
                self._count()
            return
        # AIS NMEA
        from storningsverket.ais.decode import AisStreamDecoder
        from storningsverket.ais.sources import message_to_record

        if self._decoder is None:
            self._decoder = AisStreamDecoder()
        i = text.find("!")
        if i < 0:
            return
        if not _nmea_checksum_ok(text[i:]):
            self.n_bad += 1  # own receiver: a broken checksum means a broken line, drop it
            return
        msg = self._decoder.push_line(text[i:])
        if not msg:
            return
        self._count()
        with self.lock:
            if msg.msg_type in (5, 24) and (msg.name or msg.ship_type or msg.callsign):
                old = self.static.get(msg.mmsi, {})
                self.static[msg.mmsi] = {
                    k: getattr(msg, k, None) or old.get(k) for k in ("name", "ship_type", "callsign", "imo", "destination")
                }
                return
            rec = message_to_record(msg, self.source_tag)
            if rec:
                self.vessels[rec["mmsi"]] = (time.monotonic(), rec)

    # ---- output
    @property
    def source_tag(self) -> str:
        """Source string on every target: egen:<typ>@<sensor id> (typ as in v0.3.1: beast/sbs/json/nmea-tcp/nmea-udp)."""
        typ = {"tcp": "nmea-tcp", "udp": "nmea-udp"}.get(self.kind, self.kind)
        return f"egen:{typ}@{self.sensor_id}" if self.sensor_id else f"egen:{typ}"

    def aircraft(self, max_age_s: float = 60.0) -> list[dict[str, Any]]:
        src = self.source_tag
        if self.kind == "beast":
            rows = self.modes.snapshot(max_age_s=max_age_s)
        elif self.kind == "sbs":
            rows = self.sbs.snapshot(max_age_s=max_age_s)
        elif self.kind == "json":
            with self.lock:
                fresh = time.monotonic() - self.json_t <= max_age_s
                rows = [dict(a) for a in self.json_ac if a.get("lat") is not None and (a.get("seen_pos") or 0) <= max_age_s] if fresh else []
        else:
            rows = []
        for r in rows:
            r["_src"] = src
        return rows

    def vessel_rows(self, max_age_s: float = 900.0) -> list[dict[str, Any]]:
        now = time.monotonic()
        out = []
        with self.lock:
            for mmsi, (seen, rec) in list(self.vessels.items()):
                if now - seen > max_age_s:
                    del self.vessels[mmsi]
                    continue
                r = dict(rec)
                for k, v in (self.static.get(mmsi) or {}).items():
                    r[k] = r.get(k) or v
                out.append(r)
        return out

    def n_targets(self) -> int:
        if self.kind == "gnss":
            return 1 if (self.gnss and self.gnss.fix) else 0
        return len(self.aircraft()) if self.family == "adsb" else len(self.vessel_rows())

    def status(self) -> dict[str, Any]:
        age = None if self.last_msg is None else round(time.monotonic() - self.last_msg, 1)
        return {
            "kind": self.kind,
            "label": LABEL.get(self.kind, "AV"),
            "target": self.target if self.kind != "av" else "",
            "enabled": self.kind != "av",
            "connected": self.connected,
            "receiving": age is not None and age < 30,
            "messages": self.n_messages,
            "targets": self.n_targets() if self.kind != "av" else 0,
            "last_msg_age_s": age,
            "bad": self.n_bad + (self.modes.n_bad_crc if self.kind == "beast" else 0),
            "error": self.error,
            "gnss": self.gnss.snapshot() if self.gnss is not None else None,
        }


def _nmea_checksum_ok(sentence: str) -> bool:
    star = sentence.rfind("*")
    if star < 0:
        return True  # no checksum sent
    want = sentence[star + 1:star + 3]
    cs = 0
    for c in sentence[1:star]:
        cs ^= ord(c)
    try:
        return int(want, 16) == cs
    except ValueError:
        return False


def _err(exc: BaseException) -> str:
    if isinstance(exc, ConnectionRefusedError):
        return "anslutning nekad – kör mottagarprogrammet och är porten rätt?"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "ingen kontakt (tidsgräns)"
    if isinstance(exc, socket.gaierror):
        return "okänd värd"
    if isinstance(exc, OSError) and getattr(exc, "errno", None) in (98, 10048):
        return "porten används redan av ett annat program"
    return f"{type(exc).__name__}: {str(exc)[:140]}"


class Receivers:
    """All own sensors, one reader thread each (any number, run concurrently)."""

    def __init__(self, settings: Any):
        self.settings = settings
        self.lock = threading.Lock()
        self.inputs: dict[str, Input] = {}

    def _ref(self, cfg: dict[str, Any]) -> tuple[float, float]:
        p = receiver_position(self.settings, cfg)
        return (p["lat"], p["lon"])

    @staticmethod
    def _input_cfg(sc: dict[str, Any]) -> dict[str, Any]:
        """List entry -> the per-reader dict (short kind, 'name' = place name as before)."""
        return {"kind": LIST_KIND_TO_INPUT.get(sc["kind"], "av"), "host": sc.get("host") or "127.0.0.1", "port": int(sc.get("port") or 0),
                "url": sc.get("url") or "", "position": sc.get("position") or "hem", "name": sc.get("place_name") or "",
                "lat": sc.get("lat"), "lon": sc.get("lon"), "alt_m": sc.get("alt_m"),
                "device": sc.get("device") or "", "baud": int(sc.get("baud") or 115200)}

    def follow_home(self) -> None:
        """Home moved: sensors at 'samma som pejlplats' get the new reference without reconnecting."""
        for inp in list(self.inputs.values()):
            inp.ref = self._ref(inp.cfg)
            inp.modes.ref = inp.ref

    def apply(self) -> None:
        """(Re)start readers from settings.sensors. Unchanged sensors keep running; removed ones stop."""
        from dataclasses import asdict as _a

        want_all = {sc.id: _a(sc) for sc in self.settings.sensors if sc.kind != "av"}
        conn_keys = ("kind", "host", "port", "url", "device", "baud")
        with self.lock:
            for sid in list(self.inputs):
                if sid not in want_all:
                    self.inputs.pop(sid).stop()
            for sid, sc in want_all.items():
                want = self._input_cfg(sc)
                fam = sensor_family_of(sc["kind"])
                cur = self.inputs.get(sid)
                alive = cur is not None and cur.thread is not None and cur.thread.is_alive()
                if cur is not None and alive and cur.family == fam and all(cur.cfg.get(k) == want.get(k) for k in conn_keys):
                    cur.cfg = dict(want)  # only name/sensorplats changed: keep the connection
                    cur.ref = self._ref(want)
                    cur.modes.ref = cur.ref
                    continue
                if cur is not None:
                    cur.stop()
                new = Input(fam, want, self._ref(want), sensor_id=sid)
                if new.kind == "gnss":
                    new.on_gnss_event = self._store_gnss_event
                self.inputs[sid] = new
                new.start()

    def stop(self) -> None:
        for inp in list(self.inputs.values()):
            inp.stop()

    def _store_gnss_event(self, inp: Input, ev: dict[str, Any]) -> None:
        """Persist a GNSS fix-loss / jamming event with the sensor's known position (X9)."""
        from datetime import datetime, timezone

        from storningsverket.db import insert_gnss_event, session

        pos = receiver_position(self.settings, inp.cfg, "gnss")
        ts = datetime.fromtimestamp(ev.get("t") or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            with session(self.settings.db_path) as conn:
                insert_gnss_event(conn, {
                    "ts": ts, "sensor_id": inp.sensor_id, "kind": ev.get("kind"), "detail": ev.get("detail"),
                    "lat": pos["lat"], "lon": pos["lon"], "alt_m": pos.get("alt_m") if pos.get("alt_m") is not None else ev.get("alt_m"),
                    "mean_cno": ev.get("mean_cno"), "jam_ind": ev.get("jam_ind"),
                })
        except Exception as exc:  # noqa: BLE001 - never stop the reader
            inp.error = f"kunde inte spara GNSS-händelse: {type(exc).__name__}"

    def gnss(self) -> list[dict[str, Any]]:
        return [{"sensor_id": i.sensor_id, **(i.gnss.snapshot() if i.gnss else {})} for i in self.by_family("gnss")]

    def by_family(self, family: str) -> list[Input]:
        return [i for i in self.inputs.values() if i.family == family]

    def aircraft(self) -> list[dict[str, Any]]:
        """All ADS-B sensors. A target heard by several sensors is kept once (freshest position);
        its source lists every sensor, e.g. egen:beast@s1+egen:sbs@s2."""
        best: dict[str, dict[str, Any]] = {}
        tags: dict[str, list[str]] = {}
        for inp in self.by_family("adsb"):
            for r in inp.aircraft():
                hx = str(r.get("hex") or "").lower()
                if not hx:
                    continue
                tags.setdefault(hx, []).append(r["_src"])
                cur = best.get(hx)
                if cur is None or (r.get("seen_pos") or 0) < (cur.get("seen_pos") or 0):
                    if cur is not None:  # keep fields only the other sensor has (e.g. NIC from BEAST)
                        r = {**{k: v for k, v in cur.items() if v is not None}, **{k: v for k, v in r.items() if v is not None}}
                    best[hx] = r
                else:
                    for k, v in r.items():
                        if cur.get(k) is None and v is not None:
                            cur[k] = v
        for hx, r in best.items():
            r["_src"] = "+".join(dict.fromkeys(tags[hx]))
        return list(best.values())

    def vessels(self) -> list[dict[str, Any]]:
        best: dict[str, dict[str, Any]] = {}
        for inp in self.by_family("ais"):
            for r in inp.vessel_rows():
                m = str(r.get("mmsi"))
                cur = best.get(m)
                if cur is None:
                    best[m] = r
                else:
                    for k, v in r.items():
                        if cur.get(k) is None and v is not None:
                            cur[k] = v
                    if r.get("source") and r["source"] not in str(cur.get("source")):
                        cur["source"] = f"{cur.get('source')}+{r['source']}"
        return list(best.values())

    def errors(self, family: str) -> list[str]:
        return [f"{inp.sensor_id}: {inp.error}" for inp in self.by_family(family) if inp.error and not inp.vessel_rows() and not inp.aircraft()]

    def status(self) -> dict[str, Any]:
        """Per sensor (in list order) + a short summary for the status bar."""
        rows = sensors(self.settings, self)
        n_on = sum(1 for r in rows if r["enabled"])
        return {
            "sensors": rows,
            "n": len(rows), "n_on": n_on,
            "n_receiving": sum(1 for r in rows if r["receiving"]),
            "n_error": sum(1 for r in rows if r["enabled"] and not r["connected"] and not r["receiving"] and r["error"]),
        }


def sensor_family_of(kind: str) -> str:
    from storningsverket.config import sensor_family

    return sensor_family(kind)


def probe_input(family: str, cfg: dict[str, Any], *, seconds: float = 6.0, ref: tuple[float, float] | None = None,
               running: Input | None = None) -> dict[str, Any]:
    """Connect for a few seconds and report what arrived (Swedish text for the dialog)."""
    if cfg["kind"] == "av":
        return {"ok": False, "detail": "Välj först en typ av sensor."}
    if running is not None and running.kind == "udp" and cfg["kind"] == "udp" and (running.cfg.get("host"), running.cfg.get("port")) == (cfg["host"], cfg["port"]):
        # the running reader already owns the UDP port: measure it instead of binding again
        m0 = running.n_messages
        time.sleep(seconds)
        got = running.n_messages - m0
        st = running.status()
        return {"ok": got > 0, "messages": got, "targets": st["targets"],
                "detail": f"{got} NMEA-meddelanden på {seconds:.0f} s, {st['targets']} fartyg." if got else "Porten är öppen men inga AIS-meddelanden kom."}
    probe = Input(family, cfg, ref)
    try:
        probe.run_once(seconds)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "messages": probe.n_messages, "targets": 0, "detail": "Fel: " + _err(exc)}
    n = probe.n_targets()
    if probe.kind == "gnss" and probe.gnss is not None:
        g = probe.gnss.snapshot()
        if probe.n_messages == 0:
            return {"ok": False, "messages": 0, "targets": 0, "detail": "Ansluten, men inga NMEA/UBX-meddelanden på %.0f s. Rätt port/baud?" % seconds}
        fx = "fix" if g["fix"] else "ingen fix"
        cno = f", C/N0 {g['mean_cno']} dB-Hz" if g.get("mean_cno") is not None else ""
        jam = f", jamInd {g['jam_ind']}" if g.get("jam_ind") is not None else ""
        return {"ok": True, "messages": probe.n_messages, "targets": n, "detail": f"OK: {probe.n_messages} meddelanden, {fx}{cno}{jam}."}
    what = "flygplan med position" if family == "adsb" else "fartyg"
    if probe.n_messages == 0:
        return {"ok": False, "messages": 0, "targets": 0,
                "detail": "Ansluten, men inga meddelanden på %.0f s. Rätt port/format?" % seconds}
    unit = "hämtningar" if probe.kind == "json" else "meddelanden"
    return {"ok": True, "messages": probe.n_messages, "targets": n,
            "detail": f"OK: {probe.n_messages} {unit}, {n} {what}."}


def sensors(settings: Any, mgr: "Receivers | None" = None) -> list[dict[str, Any]]:
    """Every configured sensor (AV ones too, without a marker position flag) with its sensorplats and
    live status, in list order. The map draws those with ``enabled``."""
    from dataclasses import asdict as _asdict

    mgr = mgr if mgr is not None else get_manager()
    out = []
    for i, sc in enumerate(settings.sensors):
        cfg = _asdict(sc)
        icfg = Receivers._input_cfg(cfg)
        fam = sensor_family_of(sc.kind)
        pos = receiver_position(settings, icfg, fam or "adsb")
        inp = mgr.inputs.get(sc.id) if mgr is not None else None
        st = inp.status() if inp is not None and sc.kind != "av" else None
        default_name = f"{TERM_SENSOR} {i + 1}"
        out.append({
            "id": sc.id, "index": i + 1, "name": sc.name or default_name, "family": fam, "kind": sc.kind,
            "kind_label": KIND_LABEL.get(sc.kind, sc.kind.upper()), "enabled": sc.kind != "av",
            "place_name": pos["name"] if not pos["follows_home"] else "", "lat": pos["lat"], "lon": pos["lon"], "alt_m": pos.get("alt_m"),
            "follows_home": pos["follows_home"], "target": (st or {}).get("target") or "",
            "source_tag": inp.source_tag if inp is not None else "",
            "connected": bool(st and st["connected"]), "receiving": bool(st and st["receiving"]),
            "targets": (st or {}).get("targets", 0), "messages": (st or {}).get("messages", 0), "bad": (st or {}).get("bad", 0),
            "last_msg_age_s": (st or {}).get("last_msg_age_s"), "error": (st or {}).get("error"),
            "gnss": (st or {}).get("gnss"),
        })
    return out


TERM_SENSOR = "Sensor"


_MANAGER: Receivers | None = None


def get_manager() -> Receivers | None:
    return _MANAGER


def start_manager(settings: Any) -> Receivers:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = Receivers(settings)
    _MANAGER.settings = settings
    _MANAGER.apply()
    return _MANAGER


def stop_manager() -> None:
    global _MANAGER
    if _MANAGER is not None:
        _MANAGER.stop()
    _MANAGER = None
