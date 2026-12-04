"""Local pass-through for Flygradio Live streams (approved by the owner 2026-12-04).

Why: flygradiolive.se's Icecast sends ``Access-Control-Allow-Origin`` twice ("*, *"), so Chromium /
Edge (the system browser STV opens) block fetch()/MSE from http://127.0.0.1, and a plain <audio>
on the 8 kbit/s MP3 waits ~35 s before the first sound. Serving the same bytes from 127.0.0.1 with
one valid CORS header lets the receiver feed them to Media Source Extensions and start in ~5 s.

Rules (kept deliberately small):
* binds 127.0.0.1 only, on its own free port (own browser connection pool: up to 6 radio
  windows never starve the main UI's 6 connections);
* forwards bytes live, chunk by chunk; nothing is recorded, cached or written to disk;
* only ``https://flygradiolive.se/live/<key>.mp3`` with key ``[a-z0-9_]{1,48}`` (not an open proxy);
* one upstream connection per open radio window (per HTTP request), at most MAX_STREAMS at once;
  the upstream is closed as soon as the window closes (the browser aborts the request).
"""
from __future__ import annotations

import asyncio
import re
import socket
import threading
from typing import Any

UPSTREAM = "https://flygradiolive.se/live/{key}.mp3"
KEY_RE = re.compile(r"^[a-z0-9_]{1,48}$")
MAX_STREAMS = 6
ORIGIN_RE = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d{1,5})?$")
UA = "Storningsverket/0.4 (+lokal mottagare; https://flygradiolive.se/)"


def _cors(origin: str | None) -> dict[str, str]:
    h = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Vary": "Origin"}
    if origin and ORIGIN_RE.match(origin):
        h["Access-Control-Allow-Origin"] = origin  # exactly one value
    return h


def build_app(state: dict[str, Any]):
    import httpx
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, StreamingResponse
    from starlette.routing import Route

    lock = asyncio.Lock()

    async def live(request: Request):
        key = request.path_params["key"]
        origin = request.headers.get("origin")
        hdr = _cors(origin)
        if not KEY_RE.match(key):
            return JSONResponse({"ok": False, "error": "okänd station"}, status_code=404, headers=hdr)
        async with lock:
            if state["active"] >= MAX_STREAMS:
                return JSONResponse({"ok": False, "error": f"högst {MAX_STREAMS} samtidiga strömmar"}, status_code=429, headers=hdr)
            state["active"] += 1
        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=30.0), follow_redirects=False)
        resp = None
        last_exc: Exception | None = None
        for attempt in range(2):  # one retry: a slow DNS/TLS handshake must not look like a dead stream
            try:
                req = client.build_request("GET", UPSTREAM.format(key=key), headers={
                    "User-Agent": UA, "Referer": "https://flygradiolive.se/", "Accept": "audio/mpeg,*/*", "Icy-MetaData": "0"})
                resp = await client.send(req, stream=True)
                break
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                await asyncio.sleep(0.5 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                break
        if resp is None:
            await client.aclose()
            async with lock:
                state["active"] -= 1
            name = type(last_exc).__name__ if last_exc else "okänt"
            return JSONResponse({"ok": False, "error": f"Flygradio Live svarar inte ({name})"}, status_code=502, headers=hdr)
        if resp.status_code != 200:
            code = resp.status_code
            await resp.aclose(); await client.aclose()
            async with lock:
                state["active"] -= 1
            return JSONResponse({"ok": False, "error": f"Flygradio Live: HTTP {code}", "upstream": code},
                                status_code=404 if code == 404 else 502, headers=hdr)
        state["opened"] += 1

        async def gen():
            try:
                async for chunk in resp.aiter_raw():
                    yield chunk  # live, never stored
            finally:
                await resp.aclose()
                await client.aclose()
                async with lock:
                    state["active"] -= 1
                    state["closed"] += 1

        return StreamingResponse(gen(), media_type="audio/mpeg", headers=hdr)

    async def status(request: Request):
        return JSONResponse({"active": state["active"], "opened": state["opened"], "closed": state["closed"], "max": MAX_STREAMS},
                            headers=_cors(request.headers.get("origin")))

    return Starlette(routes=[Route("/live/{key}.mp3", live), Route("/status", status)])


class RadioRelay:
    """Runs the pass-through on 127.0.0.1:<free port> in a daemon thread (started on first use)."""

    def __init__(self) -> None:
        self.port = 0
        self.state: dict[str, Any] = {"active": 0, "opened": 0, "closed": 0}
        self._server = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def ensure(self) -> int:
        with self._lock:
            if self._thread and self._thread.is_alive() and self.port:
                return self.port
            import uvicorn

            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 0))  # loopback only
            self.port = sock.getsockname()[1]
            cfg = uvicorn.Config(build_app(self.state), log_level="warning", lifespan="off", access_log=False)
            self._server = uvicorn.Server(cfg)
            self._server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
            ready = threading.Event()

            def run() -> None:
                ready.set()
                self._server.run(sockets=[sock])  # type: ignore[union-attr]

            self._thread = threading.Thread(target=run, name="stv-radio-relay", daemon=True)
            self._thread.start()
            ready.wait(2)
            for _ in range(50):
                if getattr(self._server, "started", False):
                    break
                threading.Event().wait(0.05)
            return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._thread = None
        self.port = 0


RELAY = RadioRelay()
