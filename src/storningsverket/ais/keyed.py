"""Key-based AIS sources (free registration). Used only when the key exists.

* BarentsWatch AIS (Norwegian Coastal Administration data): OAuth2 client id +
  secret from https://www.barentswatch.no/minside/ (scope ``ais``), latest
  positions from ``live.ais.barentswatch.no/v1/latest/combined``. NLOD licence.
* AISHub: username from https://www.aishub.net (free for members who share their
  own receiver's data). At most one request per minute.

Keys come from keystore.get() (app -> config.yaml -> environment) and are never
logged or returned; error texts are built without them.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from storningsverket.keystore import get as get_key

BW_TOKEN_URL = "https://id.barentswatch.no/connect/token"
BW_LATEST_URL = "https://live.ais.barentswatch.no/v1/latest/combined"
AISHUB_URL = "https://data.aishub.net/ws.php"
AISHUB_CREDIT = "Data: AISHub contributors"
AISHUB_JOIN = "https://www.aishub.net/join-us"

_lock = threading.Lock()
_token: dict[str, Any] = {}
_aishub_last: dict[str, Any] = {"t": 0.0, "rows": []}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _area(settings: Any):
    from storningsverket.ais.sources import _in_radius

    return lambda lat, lon: _in_radius(lat, lon, settings)


def barentswatch_configured(settings: Any) -> bool:
    return bool(settings.ais.barentswatch and get_key(settings, "barentswatch_client_id") and get_key(settings, "barentswatch_client_secret"))


def aishub_configured(settings: Any) -> bool:
    return bool(settings.ais.aishub and get_key(settings, "aishub_username"))


def _bw_token(settings: Any, client: httpx.Client, *, force: bool = False) -> str:
    cid = get_key(settings, "barentswatch_client_id")
    sec = get_key(settings, "barentswatch_client_secret")
    sig = hash((cid, sec))
    with _lock:
        if not force and _token.get("sig") == sig and _token.get("exp", 0) > time.time() + 60:
            return _token["tok"]
    r = client.post(BW_TOKEN_URL, data={"client_id": cid, "client_secret": sec, "scope": "ais", "grant_type": "client_credentials"})
    if r.status_code in (400, 401):
        raise RuntimeError("BarentsWatch nekade inloggningen (fel klient-id/hemlighet eller saknar AIS-behörighet)")
    r.raise_for_status()
    body = r.json()
    tok = str(body.get("access_token") or "")
    if not tok:
        raise RuntimeError("BarentsWatch gav ingen åtkomsttoken")
    with _lock:
        _token.update(sig=sig, tok=tok, exp=time.time() + float(body.get("expires_in") or 3600))
    return tok


def forget_tokens() -> None:
    with _lock:
        _token.clear()
        _aishub_last.update(t=0.0, rows=[])


def fetch_barentswatch(settings: Any, client: httpx.Client | None = None) -> list[dict[str, Any]]:
    own = client is None
    client = client or httpx.Client(timeout=30.0, headers={"User-Agent": settings.adsb.user_agent})
    try:
        tok = _bw_token(settings, client)
        r = client.get(BW_LATEST_URL, headers={"Authorization": f"Bearer {tok}"})
        if r.status_code == 401:
            tok = _bw_token(settings, client, force=True)
            r = client.get(BW_LATEST_URL, headers={"Authorization": f"Bearer {tok}"})
        r.raise_for_status()
        inside = _area(settings)
        rows = []
        for it in r.json() or []:
            lat, lon, mmsi = it.get("latitude"), it.get("longitude"), it.get("mmsi")
            if lat is None or lon is None or not mmsi:
                continue
            if not inside(float(lat), float(lon)):
                continue
            hd = it.get("trueHeading")
            rows.append({
                "ts": _now_iso(), "mmsi": str(mmsi), "source": "barentswatch",
                "name": (it.get("name") or "").strip() or None, "ship_type": it.get("shipType") or None,
                "lat": float(lat), "lon": float(lon), "sog": it.get("speedOverGround"), "cog": it.get("courseOverGround"),
                "heading": hd if hd not in (511, None) else None, "nav_stat": it.get("navigationalStatus"),
                "callsign": (it.get("callSign") or "").strip() or None,
                "imo": str(it["imoNumber"]) if it.get("imoNumber") else None,
                "destination": (it.get("destination") or "").strip() or None,
            })
        return rows
    finally:
        if own:
            client.close()


def fetch_aishub(settings: Any, client: httpx.Client | None = None, *, min_interval: float = 61.0) -> list[dict[str, Any]]:
    with _lock:
        if time.monotonic() - _aishub_last["t"] < min_interval:
            return list(_aishub_last["rows"])
    cov = settings.coverage
    if cov.enabled and cov.bbox:
        (s_, w_), (n_, e_) = cov.bbox
    else:
        d = float(settings.ais.radius_nm) / 60.0
        s_, n_, w_, e_ = settings.home.lat - d, settings.home.lat + d, settings.home.lon - 2 * d, settings.home.lon + 2 * d
    params = {"username": get_key(settings, "aishub_username"), "format": 1, "output": "json", "compress": 0,
              "latmin": s_, "latmax": n_, "lonmin": w_, "lonmax": e_}
    own = client is None
    client = client or httpx.Client(timeout=30.0, headers={"User-Agent": settings.adsb.user_agent})
    try:
        try:
            r = client.get(AISHUB_URL, params=params)
        except httpx.HTTPError as exc:
            raise RuntimeError(f"AISHub: {type(exc).__name__}") from None  # the URL carries the username
        if r.status_code != 200:
            raise RuntimeError(f"AISHub svarade {r.status_code}")
        body = r.json()
        head = body[0] if isinstance(body, list) and body else {}
        if head.get("ERROR"):
            raw = str(head.get("ERROR_MESSAGE") or "fel")
            user = get_key(settings, "aishub_username")
            if user:
                raw = raw.replace(user, "•••")
            raise RuntimeError("AISHub: " + raw[:120])
        items = body[1] if isinstance(body, list) and len(body) > 1 else []
        inside = _area(settings)
        rows = []
        for it in items:
            lat, lon = it.get("LATITUDE"), it.get("LONGITUDE")
            if lat is None or lon is None or abs(float(lat)) > 90 or abs(float(lon)) > 180:
                continue
            if not inside(float(lat), float(lon)):
                continue
            hd, sog = it.get("HEADING"), it.get("SOG")
            rows.append({
                "ts": _now_iso(), "mmsi": str(it.get("MMSI")), "source": "aishub",
                "name": (str(it.get("NAME") or "")).strip() or None, "ship_type": it.get("TYPE") or None,
                "lat": float(lat), "lon": float(lon), "sog": sog if sog is not None and float(sog) < 102.3 else None,
                "cog": it.get("COG") if it.get("COG") is not None and float(it.get("COG")) < 360 else None,
                "heading": hd if hd not in (511, None) else None, "nav_stat": it.get("NAVSTAT"),
                "callsign": (str(it.get("CALLSIGN") or "")).strip() or None,
                "imo": str(it["IMO"]) if it.get("IMO") else None,
                "destination": (str(it.get("DEST") or "")).strip() or None,
            })
        with _lock:
            _aishub_last.update(t=time.monotonic(), rows=rows)
        return rows
    finally:
        if own:
            client.close()
