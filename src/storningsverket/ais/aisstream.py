"""aisstream.io: free AIS WebSocket over the monitored area.

aisstream.io is free (sign in with GitHub, create an API key). The key is
read, in this order, from the app's own key file (INSTÄLLNINGAR, keys.json),
``ais.aisstream_key`` in config.yaml, the environment variable
``AISSTREAM_API_KEY`` or the older ``STV_AISSTREAM_KEY``.
Without a key this module does nothing. The key is never logged, never
returned by the API and never written to the database.

Subscription: one bounding box over Skagerrak, Kattegat and the Swedish west
coast (default 55.3–59.7 °N, 9.6–13.2 °E; config ``ais.aisstream_bbox``).
Message types: position reports (class A and B) plus ShipStaticData for names
and ship types.

Two ways to use it:

* :class:`AisStreamCollector` – a background thread used by ``serve``. Keeps
  the newest position per MMSI and reconnects with back-off.
* :func:`fetch_aisstream_window` – listen for N seconds and return what came
  in (``stv ingest-ais --once`` and tests).

Docs: https://aisstream.io/documentation
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

AISSTREAM_URL = "wss://stream.aisstream.io/v0/stream"
WEST_COAST_BBOX = [[55.3, 9.6], [59.7, 13.2]]  # [[lat_min, lon_min], [lat_max, lon_max]]
POSITION_TYPES = ("PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport")
STATIC_TYPES = ("ShipStaticData", "StaticDataReport")


IDLE_S = 180.0


def resolve_key(settings: Any) -> str:
    """Saved in the app (keys.json) -> config.yaml -> AISSTREAM_API_KEY / STV_AISSTREAM_KEY."""
    try:
        from storningsverket.keystore import get

        return get(settings, "aisstream_key")
    except Exception:  # noqa: BLE001 - unreadable key file must not stop the env var path
        return (
            str(getattr(settings.ais, "aisstream_key", "") or "")
            or os.environ.get("AISSTREAM_API_KEY", "")
            or os.environ.get("STV_AISSTREAM_KEY", "")
        ).strip()


def bbox(settings: Any) -> list[list[float]]:
    cov = getattr(settings, "coverage", None)
    if cov is not None and cov.enabled and cov.ais_follow and cov.bbox:
        box = cov.bbox
    else:
        box = getattr(settings.ais, "aisstream_bbox", None) or WEST_COAST_BBOX
    (a, b), (c, d) = box
    return [[min(a, c), min(b, d)], [max(a, c), max(b, d)]]


def subscription(key: str, box: list[list[float]]) -> str:
    return json.dumps(
        {
            "APIKey": key,
            "BoundingBoxes": [box],
            "FilterMessageTypes": list(POSITION_TYPES) + list(STATIC_TYPES),
        }
    )


STATIC_FIELDS = ("name", "ship_type", "callsign", "imo", "destination")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _in_box(lat: float, lon: float, box: list[list[float]]) -> bool:
    return box[0][0] <= lat <= box[1][0] and box[0][1] <= lon <= box[1][1]


def parse_message(ev: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    """Return ("pos", record) or ("static", {mmsi, name, ship_type}) or None."""
    meta = ev.get("MetaData") or {}
    msg = ev.get("Message") or {}
    mtype = ev.get("MessageType") or next((k for k in msg), None)
    mmsi = str(meta.get("MMSI") or "")
    if mtype in STATIC_TYPES:
        body = msg.get(mtype) or {}
        mmsi = mmsi or str(body.get("UserID") or "")
        if not mmsi:
            return None
        name = (body.get("Name") or (body.get("ReportA") or {}).get("Name") or meta.get("ShipName") or "").strip() or None
        stype = body.get("Type")
        if stype is None:
            stype = (body.get("ReportB") or {}).get("ShipType")
        rb = body.get("ReportB") or {}
        imo = body.get("ImoNumber")
        return "static", {
            "mmsi": mmsi,
            "name": name,
            "ship_type": int(stype) if isinstance(stype, (int, float)) and stype else None,
            "callsign": (str(body.get("CallSign") or rb.get("CallSign") or "").strip()) or None,
            "imo": str(int(imo)) if isinstance(imo, (int, float)) and imo else None,
            "destination": (str(body.get("Destination") or "").strip()) or None,
        }
    if mtype not in POSITION_TYPES:
        return None
    body = msg.get(mtype) or {}
    lat = body.get("Latitude", meta.get("Latitude", meta.get("latitude")))
    lon = body.get("Longitude", meta.get("Longitude", meta.get("longitude")))
    mmsi = mmsi or str(body.get("UserID") or "")
    if lat is None or lon is None or not mmsi:
        return None
    lat, lon = float(lat), float(lon)
    if abs(lat) > 90 or abs(lon) > 180:  # 91/181 = "not available" in AIS
        return None
    heading = body.get("TrueHeading")
    sog = body.get("Sog")
    return "pos", {
        "ts": _now_iso(),
        "mmsi": mmsi,
        "source": "aisstream",
        "name": (meta.get("ShipName") or "").strip() or None,
        "ship_type": None,
        "lat": lat,
        "lon": lon,
        "sog": float(sog) if sog is not None and float(sog) < 102.3 else None,
        "cog": body.get("Cog"),
        "heading": heading if heading not in (511, None) else None,
        "nav_stat": body.get("NavigationalStatus"),
    }


class _Store:
    def __init__(self, box: list[list[float]]):
        self.box = box
        self.lock = threading.Lock()
        self.latest: dict[str, tuple[float, dict[str, Any]]] = {}
        self.static: dict[str, dict[str, Any]] = {}
        self.n_messages = 0

    def feed(self, text: str) -> None:
        try:
            ev = json.loads(text)
        except (TypeError, ValueError):
            return
        if not isinstance(ev, dict):
            return
        if ev.get("error"):
            raise RuntimeError("aisstream: " + str(ev.get("error"))[:200])
        parsed = parse_message(ev)
        if not parsed:
            return
        kind, rec = parsed
        with self.lock:
            self.n_messages += 1
            if kind == "static":
                old = self.static.get(rec["mmsi"], {})
                self.static[rec["mmsi"]] = {k: rec.get(k) or old.get(k) for k in STATIC_FIELDS}
                return
            if not _in_box(rec["lat"], rec["lon"], self.box):
                return
            self.latest[rec["mmsi"]] = (time.monotonic(), rec)

    def snapshot(self, max_age_s: float | None = None) -> list[dict[str, Any]]:
        now = time.monotonic()
        out = []
        with self.lock:
            for mmsi, (seen, rec) in self.latest.items():
                if max_age_s is not None and now - seen > max_age_s:
                    continue
                r = dict(rec)
                st = self.static.get(mmsi) or {}
                for k in STATIC_FIELDS:
                    r[k] = r.get(k) or st.get(k)
                out.append(r)
        return out


# aisstream.io answers the WebSocket upgrade slowly: 13–36 s measured on 2026-11-30 (TCP and
# TLS < 0.5 s). v0.3.1 gave up after 15 s and backed off up to 5 min, so on many machines it
# never got through and only Digitraffic (Baltic) was shown.
OPEN_TIMEOUT_S = 90


def _default_connect(url: str):
    from websockets.sync.client import connect

    return connect(url, open_timeout=OPEN_TIMEOUT_S, close_timeout=3, max_size=2**22, user_agent_header="storningsverket")


def fetch_aisstream_window(
    settings: Any,
    *,
    seconds: float = 20.0,
    connect: Callable[[str], Any] | None = None,
) -> list[dict[str, Any]]:
    """Listen ``seconds`` and return the newest position per MMSI in the box."""
    key = resolve_key(settings)
    if not key:
        return []
    box = bbox(settings)
    store = _Store(box)
    connect = connect or _default_connect
    deadline = time.monotonic() + max(1.0, float(seconds))
    ws = connect(AISSTREAM_URL)
    try:
        ws.send(subscription(key, box))
        while time.monotonic() < deadline:
            try:
                text = ws.recv(timeout=max(0.1, min(2.0, deadline - time.monotonic())))
            except TimeoutError:
                continue
            except Exception as exc:  # noqa: BLE001 — closed by server
                if store.latest:
                    break
                raise RuntimeError(f"aisstream connection closed: {type(exc).__name__}") from None
            if isinstance(text, bytes):
                text = text.decode("utf-8", "replace")
            store.feed(text)
    finally:
        try:
            ws.close()
        except Exception:  # noqa: BLE001
            pass
    return store.snapshot()


def redact(text: str, key: str | None) -> str:
    """Remove the API key from any text that may be shown or logged."""
    return text.replace(key, "***") if key and text else text


class AisStreamCollector:
    """Background WebSocket client. ``snapshot()`` gives vessels seen recently."""

    def __init__(self, settings: Any, *, connect: Callable[[str], Any] | None = None):
        self.settings = settings
        self.box = bbox(settings)
        self.store = _Store(self.box)
        self.connect = connect or _default_connect
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.connected = False
        self.last_error: str | None = None
        self.connects = 0
        self.connecting = False
        self.attempts = 0
        self.handshake_s: float | None = None

    @property
    def configured(self) -> bool:
        return bool(resolve_key(self.settings))

    def start(self) -> bool:
        if not self.configured or (self.thread and self.thread.is_alive()):
            return False
        self.thread = threading.Thread(target=self._run, name="stv-aisstream", daemon=True)
        self.thread.start()
        return True

    def stop(self) -> None:
        self.stop_event.set()

    def _run(self) -> None:
        backoff = 5.0
        while not self.stop_event.is_set():
            key = resolve_key(self.settings)
            if not key:
                return
            try:
                self.connecting = True
                self.attempts += 1
                t0 = time.monotonic()
                try:
                    ws = self.connect(AISSTREAM_URL)
                finally:
                    self.connecting = False
                self.handshake_s = round(time.monotonic() - t0, 1)
                self.connects += 1
                try:
                    ws.send(subscription(key, self.box))
                    self.connected = True
                    self.last_error = None
                    backoff = 5.0
                    idle_since = time.monotonic()
                    while not self.stop_event.is_set():
                        try:
                            text = ws.recv(timeout=2.0)
                        except TimeoutError:
                            # v0.5.0 watchdog: a half-open socket stays "connected" forever
                            if time.monotonic() - idle_since > IDLE_S:
                                raise TimeoutError("ingen data på 3 min, ansluter om") from None
                            continue
                        idle_since = time.monotonic()
                        if isinstance(text, bytes):
                            text = text.decode("utf-8", "replace")
                        self.store.feed(text)
                finally:
                    self.connected = False
                    try:
                        ws.close()
                    except Exception:  # noqa: BLE001
                        pass
            except Exception as exc:  # noqa: BLE001
                # never include the key, even if the server echoes it back in an error
                self.last_error = redact(f"{type(exc).__name__}: {str(exc)[:160]}", key)
            if self.stop_event.wait(backoff):
                return
            # aisstream.io often refuses a handshake for a while; keep retrying at most every minute
            backoff = min(60.0, backoff * 2)

    def snapshot(self, max_age_s: float = 900.0) -> list[dict[str, Any]]:
        return self.store.snapshot(max_age_s)

    def status(self) -> dict[str, Any]:
        err = self.last_error
        key = resolve_key(self.settings)
        if err and key and key in err:
            # belt and braces: an error string must never carry the key
            err = err.replace(key, "***")
        return {
            "configured": self.configured,
            "connected": self.connected,
            "n_vessels": len(self.store.snapshot(900.0)),
            "n_messages": self.store.n_messages,
            "bbox": self.box,
            "error": err,
            "connecting": self.connecting,
            "attempts": self.attempts,
            "handshake_s": self.handshake_s,
        }


_COLLECTOR: AisStreamCollector | None = None


def get_collector() -> AisStreamCollector | None:
    return _COLLECTOR


def start_collector(settings: Any, **kw: Any) -> AisStreamCollector | None:
    global _COLLECTOR
    if not resolve_key(settings):
        return None
    if _COLLECTOR is None:
        _COLLECTOR = AisStreamCollector(settings, **kw)
    _COLLECTOR.start()
    return _COLLECTOR


def restart_collector(settings: Any) -> AisStreamCollector | None:
    """New key / removed key: drop the old connection and start again (no app restart)."""
    stop_collector()
    return start_collector(settings)


def stop_collector() -> None:
    global _COLLECTOR
    if _COLLECTOR is not None:
        _COLLECTOR.stop()
    _COLLECTOR = None


