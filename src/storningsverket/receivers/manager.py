"""Background readers for optional own receivers, with status and connection tests.

ADS-B (readsb / dump1090 / dump1090-fa):
  * ``beast`` - binary BEAST over TCP (normally port 30005). Full ADS-B incl. NIC/NACp.
  * ``sbs``   - SBS-1/BaseStation CSV over TCP (port 30003). No NIC/NACp in this format.
  * ``json``  - aircraft.json over HTTP or a file path (polled every 5 s).
AIS (AIS-catcher, rtl-ais, any NMEA 0183 AIVDM/AIVDO source):
  * ``tcp``   - connect to a TCP server that sends NMEA lines.
  * ``udp``   - listen for NMEA datagrams (AIS-catcher/rtl-ais default 10110).

Nothing here is required: with kind ``av`` (off) no thread runs.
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
}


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

    def __init__(self, family: str, cfg: dict[str, Any], ref: tuple[float, float] | None = None):
        self.family = family
        self.cfg = dict(cfg)
        self.kind = cfg["kind"]
        self.ref = ref
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.connected = False
        self.error: str | None = None
        self.n_messages = 0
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

    # ---- lifecycle
    def start(self) -> None:
        if self.kind == "av":
            return
        self.thread = threading.Thread(target=self._run, name=f"stv-recv-{self.family}-{self.kind}", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    @property
    def target(self) -> str:
        if self.kind == "json":
            return self.cfg.get("url") or DEFAULT_JSON_URL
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
            backoff = min(60.0, backoff * 2)

    def run_once(self, seconds: float | None) -> None:
        """Connect and read until stopped (or for ``seconds`` - used by the connection test)."""
        deadline = None if seconds is None else time.monotonic() + seconds
        if self.kind == "json":
            self._poll_json(deadline)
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
            while not self._done(deadline):
                try:
                    chunk = sock.recv(16384)
                except socket.timeout:
                    continue
                if not chunk:
                    raise ConnectionError("anslutningen stängdes av mottagaren")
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
            rec = message_to_record(msg, "egen:" + ("nmea-udp" if self.kind == "udp" else "nmea-tcp"))
            if rec:
                self.vessels[rec["mmsi"]] = (time.monotonic(), rec)

    # ---- output
    def aircraft(self, max_age_s: float = 60.0) -> list[dict[str, Any]]:
        src = "egen:" + self.kind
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
            "error": self.error,
        }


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
    def __init__(self, settings: Any):
        self.settings = settings
        self.lock = threading.Lock()
        self.adsb = Input("adsb", {"kind": "av", "host": "127.0.0.1", "port": 0, "url": ""})
        self.ais = Input("ais", {"kind": "av", "host": "127.0.0.1", "port": 0, "url": ""})

    def _ref(self, cfg: dict[str, Any]) -> tuple[float, float]:
        p = receiver_position(self.settings, cfg)
        return (p["lat"], p["lon"])

    def follow_home(self) -> None:
        """Home moved: inputs at 'samma som hem' get the new reference without reconnecting."""
        for inp in (self.adsb, self.ais):
            inp.ref = self._ref(inp.cfg)
            inp.modes.ref = inp.ref

    def apply(self) -> None:
        """(Re)start readers from settings.receivers. Unchanged inputs keep running."""
        rc = self.settings.receivers
        with self.lock:
            for fam in ("adsb", "ais"):
                want = asdict(getattr(rc, fam))
                cur: Input = getattr(self, fam)
                if cur.cfg == want and (cur.kind == "av" or (cur.thread and cur.thread.is_alive())):
                    continue
                conn_keys = ("kind", "host", "port", "url")
                if all(cur.cfg.get(k) == want.get(k) for k in conn_keys) and (cur.kind == "av" or (cur.thread and cur.thread.is_alive())):
                    # only the sensor position changed: keep the connection, move the reference
                    cur.cfg = dict(want)
                    cur.ref = self._ref(want)
                    cur.modes.ref = cur.ref
                    continue
                cur.stop()
                new = Input(fam, want, self._ref(want))
                setattr(self, fam, new)
                new.start()

    def stop(self) -> None:
        self.adsb.stop()
        self.ais.stop()

    def aircraft(self) -> list[dict[str, Any]]:
        return self.adsb.aircraft()

    def vessels(self) -> list[dict[str, Any]]:
        return self.ais.vessel_rows()

    def status(self) -> dict[str, Any]:
        out = {"adsb": self.adsb.status(), "ais": self.ais.status()}
        for fam in ("adsb", "ais"):
            out[fam]["position"] = receiver_position(self.settings, getattr(self, fam).cfg, fam)
        return out


def probe_input(family: str, cfg: dict[str, Any], *, seconds: float = 6.0, ref: tuple[float, float] | None = None,
               running: Input | None = None) -> dict[str, Any]:
    """Connect for a few seconds and report what arrived (Swedish text for the dialog)."""
    if cfg["kind"] == "av":
        return {"ok": False, "detail": "Välj först en typ av sensor."}
    if running is not None and running.cfg == cfg and running.kind == "udp":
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
    what = "flygplan med position" if family == "adsb" else "fartyg"
    if probe.n_messages == 0:
        return {"ok": False, "messages": 0, "targets": 0,
                "detail": "Ansluten, men inga meddelanden på %.0f s. Rätt port/format?" % seconds}
    unit = "hämtningar" if probe.kind == "json" else "meddelanden"
    return {"ok": True, "messages": probe.n_messages, "targets": n,
            "detail": f"OK: {probe.n_messages} {unit}, {n} {what}."}


def sensors(settings: Any) -> list[dict[str, Any]]:
    """Enabled sensors (own receivers) with their sensor position, for the map markers."""
    from dataclasses import asdict as _asdict

    mgr = get_manager()
    out = []
    for fam in ("adsb", "ais"):
        cfg = _asdict(getattr(settings.receivers, fam))
        if cfg.get("kind", "av") == "av":
            continue
        pos = receiver_position(settings, cfg, fam)
        st = getattr(mgr, fam).status() if mgr is not None and getattr(mgr, fam).kind == cfg["kind"] else None
        out.append({
            "id": fam, "family": fam, "kind": cfg["kind"], "kind_label": LABEL.get(cfg["kind"], cfg["kind"].upper()),
            "name": pos["name"] if not pos["follows_home"] else "", "lat": pos["lat"], "lon": pos["lon"], "alt_m": pos.get("alt_m"),
            "follows_home": pos["follows_home"], "target": (st or {}).get("target") or "",
            "connected": bool(st and st["connected"]), "receiving": bool(st and st["receiving"]),
            "targets": (st or {}).get("targets", 0), "messages": (st or {}).get("messages", 0), "error": (st or {}).get("error"),
        })
    return out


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
