"""Aircraft photo lookup via the public Planespotters.net photo API (only on click).

Planespotters photo API terms (https://www.planespotters.net/photo/api), followed here:
- server requests send a unique User-Agent with a contact URL;
- API JSON answers are cached at most 24 hours (hits and misses);
- image binaries are NEVER fetched, stored or re-hosted by STV: only the unchanged thumbnail URL,
  photo-page link and photographer are passed to the browser, which loads the thumbnail straight
  from Planespotters and shows "© photographer / Planespotters.net" with the thumbnail linking to
  the photo page;
- reasonable volume: one lookup per click, rate limited, offline/errors fail silently.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

API = "https://api.planespotters.net/pub/photos"
UA = "Storningsverket/0.4.0 (+https://github.com/JejDee1/storningsverket)"
TTL_S = 24 * 3600  # API terms: JSON may be cached for up to 24 hours
MIN_GAP_S = 1.0  # at most one lookup (hex + reg fallback) per second
MAX_PER_MIN = 20
_HEX = re.compile(r"^[0-9a-f]{6}$")
_REG = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,9}$")

_lock = threading.Lock()
_recent: list[float] = []


def _cache_path(settings: Any) -> Path:
    base = Path(getattr(settings, "resolved_data_dir", None) or getattr(settings, "data_dir", "data"))
    return base / "photo_cache.json"


def _load(settings: Any) -> dict[str, Any]:
    try:
        d = json.loads(_cache_path(settings).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(settings: Any, cache: dict[str, Any]) -> None:
    now = time.time()
    cache = {k: v for k, v in cache.items() if now - float(v.get("t", 0)) < TTL_S}
    p = _cache_path(settings)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def _allow() -> bool:
    now = time.monotonic()
    with _lock:
        while _recent and now - _recent[0] > 60:
            _recent.pop(0)
        if len(_recent) >= MAX_PER_MIN or (_recent and now - _recent[-1] < MIN_GAP_S):
            return False
        _recent.append(now)
        return True


def reset_rate_limit() -> None:
    with _lock:
        _recent.clear()


def _parse(data: Any) -> dict[str, Any] | None:
    photos = (data or {}).get("photos") if isinstance(data, dict) else None
    if not photos:
        return None
    ph = photos[0] or {}
    thumb = (ph.get("thumbnail") or {}).get("src") or ""
    large = (ph.get("thumbnail_large") or {}).get("src") or ""
    link = ph.get("link") or ""
    if not (thumb or large) or not str(link).startswith("https://"):
        return None
    return {"thumbnail": thumb, "thumbnail_large": large, "link": link,
            "photographer": str(ph.get("photographer") or "okänd fotograf")}


def lookup(settings: Any, hex_id: str = "", reg: str = "", *, http: httpx.Client | None = None) -> dict[str, Any]:
    """{"ok": True, "photo": {...}|None, "cached": bool} or {"ok": False, "error": ...}. Never raises."""
    hex_id = (hex_id or "").strip().lower()
    reg = (reg or "").strip().upper()
    if not _HEX.match(hex_id):
        hex_id = ""
    if not _REG.match(reg):
        reg = ""
    if not hex_id and not reg:
        return {"ok": False, "error": "ogiltig hex/registrering"}
    keys = ([("hex", hex_id)] if hex_id else []) + ([("reg", reg)] if reg else [])
    cache = _load(settings)
    now = time.time()
    hit = None
    for kind, val in keys:
        c = cache.get(f"{kind}:{val}")
        if c and now - float(c.get("t", 0)) < TTL_S:
            if c.get("photo"):
                return {"ok": True, "photo": c["photo"], "cached": True}
            hit = hit or "miss"
            continue
        hit = None
        break
    else:
        if hit == "miss":  # every key is a cached miss (negative cache)
            return {"ok": True, "photo": None, "cached": True}
    own = http is None
    client = http or httpx.Client(timeout=6.0, headers={"User-Agent": UA, "Accept": "application/json"}, follow_redirects=True)
    allowed = False
    try:
        for kind, val in keys:
            c = cache.get(f"{kind}:{val}")
            if c and now - float(c.get("t", 0)) < TTL_S:
                if c.get("photo"):
                    return {"ok": True, "photo": c["photo"], "cached": True}
                continue
            # one rate-limit slot per click; the reg fallback belongs to the same lookup
            if not allowed:
                if not _allow():
                    return {"ok": False, "error": "begränsat (för många uppslag)", "limited": True}
                allowed = True
            try:
                r = client.get(f"{API}/{kind}/{val}")
            except httpx.HTTPError as exc:
                return {"ok": False, "error": f"Planespotters svarar inte ({type(exc).__name__})"}
            if r.status_code == 404:
                photo = None
            elif r.status_code != 200:
                return {"ok": False, "error": f"Planespotters HTTP {r.status_code}"}
            else:
                try:
                    photo = _parse(r.json())
                except ValueError:
                    photo = None
            cache[f"{kind}:{val}"] = {"t": now, "photo": photo}
            _save(settings, cache)
            if photo:
                return {"ok": True, "photo": photo, "cached": False}
        return {"ok": True, "photo": None, "cached": False}
    finally:
        if own:
            client.close()
