"""Fetch ADS-B v2 JSON from free network APIs or a local readsb file/URL."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from ara_clone.config import Settings

SOURCE_URLS = {
    "airplanes.live": "https://api.airplanes.live/v2/point/{lat}/{lon}/{radius}",
    "adsb.lol": "https://api.adsb.lol/v2/point/{lat}/{lon}/{radius}",
}

# airplanes.live documents 1 request/second; keep a floor even when falling back.
MIN_INTERVAL_SECONDS = 1.0


class AdsbFetchError(RuntimeError):
    def __init__(self, message: str, *, tried: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.tried = tried or []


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


def fetch_v2_point(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Try configured sources in order. Returns the first successful v2 payload."""
    tried: list[dict[str, Any]] = []
    headers = {"User-Agent": settings.adsb.user_agent, "Accept": "application/json"}
    lat = settings.region.lat
    lon = settings.region.lon
    radius = min(float(settings.region.radius_nm), 250.0)
    own = client is None
    http = client or httpx.Client(timeout=20.0, headers=headers, follow_redirects=True)
    try:
        for name in settings.adsb.sources:
            template = SOURCE_URLS.get(name)
            if not template:
                tried.append({"source": name, "error": "unknown source"})
                continue
            url = template.format(lat=lat, lon=lon, radius=int(radius) if radius == int(radius) else radius)
            try:
                started = time.monotonic()
                response = http.get(url, headers=headers)
                body: dict[str, Any]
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
                if response.status_code != 200 or "error" in body and not (body.get("ac") or body.get("aircraft")):
                    entry["error"] = body.get("error") or f"HTTP {response.status_code}"
                    tried.append(entry)
                    continue
                body.setdefault("_meta", {})
                body["_meta"].update(entry)
                body["_meta"]["tried"] = tried
                return body
            except httpx.HTTPError as exc:
                tried.append({"source": name, "url": url, "error": str(exc)})
        raise AdsbFetchError(
            "All configured ADS-B sources failed: "
            + "; ".join(f"{t.get('source')}: {t.get('error') or t.get('status')}" for t in tried),
            tried=tried,
        )
    finally:
        if own:
            http.close()
