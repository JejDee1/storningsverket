"""Fetch ADS-B JSON from free network APIs or a local readsb file/URL.

Source order (default):
  1. Local readsb aircraft.json, if configured
  2. adsb.fi open data (opendata.adsb.fi, 1 req/s, no key) — primary
  3. adsb.lol and airplanes.live as fallbacks
  4. Optional OpenSky anonymous states as a complement (no NIC/NACp)

Flightradar24 is not used. adsb.lol is capped well below the reported 500 req/day.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from storningsverket.config import Settings

# Public, keyless, no FR24.
SOURCE_SPECS: dict[str, dict[str, Any]] = {
    "adsb.fi": {
        "url": "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{radius}",
        "min_interval": 1.0,
        "daily_limit": None,
        "docs": "https://github.com/adsbfi/opendata",
    },
    "adsb.lol": {
        "url": "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}",
        "min_interval": 3.0,
        "daily_limit": 450,  # stay under the reported 500/day
        "docs": "https://api.adsb.lol",
    },
    "airplanes.live": {
        "url": "https://api.airplanes.live/v2/point/{lat}/{lon}/{radius}",
        "min_interval": 1.0,
        "daily_limit": None,
        "docs": "https://github.com/airplanes-live/api-archive",
    },
}

DEFAULT_SOURCES = ["adsb.fi", "adsb.lol", "airplanes.live"]
OPENSKY_URL = "https://opensky-network.org/api/states/all"
# Anonymous OpenSky access is sparse; stay conservative.
OPENSKY_MIN_INTERVAL = 10.0

# Kept for older imports.
SOURCE_URLS = {name: spec["url"] for name, spec in SOURCE_SPECS.items()}
MIN_INTERVAL_SECONDS = 1.0


class AdsbFetchError(RuntimeError):
    def __init__(self, message: str, *, tried: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.tried = tried or []


@dataclass
class RateBudget:
    """In-process per-source spacing and optional daily caps."""

    last_mono: dict[str, float] = field(default_factory=dict)
    daily_counts: dict[str, int] = field(default_factory=dict)
    daily_stamp: str = ""

    def _roll(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.daily_stamp:
            self.daily_stamp = today
            self.daily_counts = {}

    def blocked(self, name: str, spec: dict[str, Any]) -> str | None:
        self._roll()
        limit = spec.get("daily_limit")
        if limit is not None and self.daily_counts.get(name, 0) >= int(limit):
            return f"daily limit {limit} reached"
        last = self.last_mono.get(name)
        interval = float(spec.get("min_interval") or 0)
        if last is not None and interval > 0:
            wait = interval - (time.monotonic() - last)
            if wait > 0:
                return f"min interval {interval:.1f}s ({wait:.1f}s left)"
        return None

    def wait_if_needed(self, name: str, spec: dict[str, Any]) -> None:
        """Sleep only for the source we are about to call (never for a skipped one)."""
        self._roll()
        last = self.last_mono.get(name)
        interval = float(spec.get("min_interval") or 0)
        if last is None or interval <= 0:
            return
        wait = interval - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)

    def record(self, name: str) -> None:
        self._roll()
        self.last_mono[name] = time.monotonic()
        self.daily_counts[name] = self.daily_counts.get(name, 0) + 1


_BUDGET = RateBudget()


def rate_budget() -> RateBudget:
    return _BUDGET


def source_url(name: str, lat: float, lon: float, radius_nm: float) -> str:
    spec = SOURCE_SPECS[name]
    radius = min(float(radius_nm), 250.0)
    radius_s = str(int(radius) if radius == int(radius) else radius)
    return spec["url"].format(lat=lat, lon=lon, radius=radius_s)


def _looks_like_path(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ("", "file") or value.startswith("\\\\") or (
        len(value) >= 2 and value[1] == ":"
    )


def fetch_readsb(url_or_path: str, timeout: float = 15.0) -> dict[str, Any]:
    if _looks_like_path(url_or_path) and not url_or_path.startswith("http"):
        path = Path(url_or_path[7:] if url_or_path.startswith("file://") else url_or_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.setdefault("_meta", {})
        payload["_meta"]["source"] = "readsb"
        return payload
    with httpx.Client(timeout=timeout) as client:
        response = client.get(url_or_path)
        response.raise_for_status()
        payload = response.json()
        payload.setdefault("_meta", {})
        payload["_meta"]["source"] = "readsb"
        return payload


def _payload_ok(status: int, body: dict[str, Any]) -> bool:
    if status != 200:
        return False
    if body.get("ac") or body.get("aircraft"):
        return True
    if "error" in body:
        return False
    # empty but valid snapshot
    return "now" in body or "ctime" in body or "time" in body


def fetch_v2_point(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
    budget: RateBudget | None = None,
) -> dict[str, Any]:
    """Try configured sources in order. Returns the first successful payload."""
    tried: list[dict[str, Any]] = []
    headers = {"User-Agent": settings.adsb.user_agent, "Accept": "application/json"}
    lat = settings.region.lat
    lon = settings.region.lon
    radius = min(float(settings.region.radius_nm), 250.0)
    budget = budget or _BUDGET
    own = client is None
    http = client or httpx.Client(timeout=20.0, headers=headers, follow_redirects=True)
    try:
        for name in settings.adsb.sources:
            if name.lower() in {"fr24", "flightradar24"}:
                tried.append({"source": name, "error": "Flightradar24 används inte"})
                continue
            spec = SOURCE_SPECS.get(name)
            if not spec:
                tried.append({"source": name, "error": "unknown source"})
                continue
            blocked = budget.blocked(name, spec)
            if blocked and "daily limit" in blocked:
                tried.append({"source": name, "error": blocked, "skipped": True})
                continue
            url = source_url(name, lat, lon, radius)
            try:
                budget.wait_if_needed(name, spec)
                started = time.monotonic()
                response = http.get(url, headers=headers)
                budget.record(name)
                try:
                    body = response.json()
                except Exception:
                    body = {"error": response.text[:300]}
                entry = {
                    "source": name,
                    "url": url,
                    "status": response.status_code,
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                }
                if not _payload_ok(response.status_code, body if isinstance(body, dict) else {}):
                    if not isinstance(body, dict):
                        body = {"error": str(body)[:300]}
                    entry["error"] = body.get("error") or f"HTTP {response.status_code}"
                    tried.append(entry)
                    continue
                body.setdefault("_meta", {})
                body["_meta"].update(entry)
                body["_meta"]["tried"] = tried
                return body
            except httpx.HTTPError as exc:
                budget.record(name)
                tried.append({"source": name, "url": url, "error": str(exc)})
        raise AdsbFetchError(
            "All configured ADS-B sources failed: "
            + "; ".join(f"{t.get('source')}: {t.get('error') or t.get('status')}" for t in tried),
            tried=tried,
        )
    finally:
        if own:
            http.close()


def _nm_to_deg_lat(nm: float) -> float:
    return nm / 60.0


def _nm_to_deg_lon(nm: float, lat: float) -> float:
    return nm / (60.0 * max(0.2, math.cos(math.radians(lat))))


def bbox_from_region(lat: float, lon: float, radius_nm: float) -> dict[str, float]:
    dlat = _nm_to_deg_lat(radius_nm)
    dlon = _nm_to_deg_lon(radius_nm, lat)
    return {
        "lamin": lat - dlat,
        "lamax": lat + dlat,
        "lomin": lon - dlon,
        "lomax": lon + dlon,
    }


def opensky_states_to_ac(states: list[Any], *, now_ms: int) -> list[dict[str, Any]]:
    """Map OpenSky anonymous state vectors to v2-like objects. No NIC/NACp is present."""
    out: list[dict[str, Any]] = []
    for row in states or []:
        if not row or len(row) < 8:
            continue
        icao, callsign, _country, _tpos, _last, lon, lat, baro_m = row[:8]
        if lat is None or lon is None or not icao:
            continue
        on_ground = bool(row[8]) if len(row) > 8 and row[8] is not None else False
        alt_ft: float | str | None
        if on_ground:
            alt_ft = "ground"
        elif baro_m is not None:
            alt_ft = round(float(baro_m) * 3.28084)
        else:
            alt_ft = None
        out.append(
            {
                "hex": str(icao).lower(),
                "type": "adsb_icao",
                "flight": (str(callsign).strip() if callsign else None),
                "lat": float(lat),
                "lon": float(lon),
                "alt_baro": alt_ft,
                "gs": (float(row[9]) * 1.94384) if len(row) > 9 and row[9] is not None else None,  # m/s → kt
                "track": float(row[10]) if len(row) > 10 and row[10] is not None else None,
                "squawk": str(row[14]) if len(row) > 14 and row[14] else None,
                "mlat": [],
                "tisb": [],
                # OpenSky public states have no integrity fields.
                "nic": None,
                "nac_p": None,
                "_opensky": True,
            }
        )
    return out


def fetch_opensky(settings: Settings, *, client: httpx.Client | None = None, budget: RateBudget | None = None) -> dict[str, Any]:
    budget = budget or _BUDGET
    spec = {"min_interval": OPENSKY_MIN_INTERVAL, "daily_limit": 2000}
    if budget.blocked("opensky", spec) and "daily" in (budget.blocked("opensky", spec) or ""):
        raise AdsbFetchError("OpenSky daily budget exhausted")
    box = bbox_from_region(settings.region.lat, settings.region.lon, min(settings.region.radius_nm, 250.0))
    headers = {"User-Agent": settings.adsb.user_agent, "Accept": "application/json"}
    own = client is None
    http = client or httpx.Client(timeout=20.0, headers=headers, follow_redirects=True)
    try:
        budget.wait_if_needed("opensky", spec)
        response = http.get(OPENSKY_URL, params=box, headers=headers)
        budget.record("opensky")
        response.raise_for_status()
        raw = response.json()
        now = raw.get("time") or time.time()
        now_ms = int(float(now) * 1000)
        ac = opensky_states_to_ac(raw.get("states") or [], now_ms=now_ms)
        return {
            "ac": ac,
            "now": now_ms,
            "msg": "No error",
            "total": len(ac),
            "_meta": {"source": "opensky", "status": response.status_code, "url": OPENSKY_URL},
        }
    finally:
        if own:
            http.close()


def merge_opensky(primary: dict[str, Any], complement: dict[str, Any]) -> dict[str, Any]:
    """Add OpenSky aircraft that are missing from the primary snapshot. Do not overwrite NIC."""
    existing = primary.get("ac") or primary.get("aircraft") or []
    have = {str(a.get("hex") or "").lower() for a in existing}
    added = []
    for row in complement.get("ac") or []:
        hex_id = str(row.get("hex") or "").lower()
        if hex_id and hex_id not in have:
            added.append(row)
            have.add(hex_id)
    if not added:
        primary.setdefault("_meta", {})
        primary["_meta"]["opensky_added"] = 0
        return primary
    merged = dict(primary)
    merged["ac"] = list(existing) + added
    merged["total"] = len(merged["ac"])
    merged.setdefault("_meta", {})
    merged["_meta"]["opensky_added"] = len(added)
    return merged
