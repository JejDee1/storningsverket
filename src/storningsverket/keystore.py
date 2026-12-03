"""API keys for key-based AIS sources, entered in the dashboard (INSTÄLLNINGAR).

Stored locally in ``keys.json`` next to the user's config.yaml - on an installed
Windows app that is ``%LOCALAPPDATA%\\Storningsverket\\keys.json``. On Windows each
value is encrypted with DPAPI for the current Windows user (CryptProtectData), so
the file is useless on another account or machine; elsewhere the file is written
with mode 0600. Keys are never logged, never returned by the API (only whether one
is set and where it comes from) and never written to the database or config.yaml.

Lookup order per key: saved in the app -> config.yaml -> environment variable.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

# field id -> (label, environment variables, config attribute on settings.ais)
FIELDS: dict[str, tuple[str, tuple[str, ...], str | None]] = {
    "aisstream_key": ("aisstream.io API-nyckel", ("AISSTREAM_API_KEY", "STV_AISSTREAM_KEY"), "aisstream_key"),
    "barentswatch_client_id": ("BarentsWatch klient-id", ("BARENTSWATCH_CLIENT_ID",), "barentswatch_client_id"),
    "barentswatch_client_secret": ("BarentsWatch klienthemlighet", ("BARENTSWATCH_CLIENT_SECRET",), "barentswatch_client_secret"),
    "aishub_username": ("AISHub användarnamn", ("AISHUB_USERNAME",), "aishub_username"),
    "x_bearer_token": ("X API-bärartoken (valfritt, OSINT)", ("X_BEARER_TOKEN", "STV_X_BEARER_TOKEN"), None),
}
MAX_LEN = 400
_LOCK = threading.Lock()
_CACHE: dict[str, dict[str, str]] = {}


class KeyError_(ValueError):
    pass


def keys_path(settings: Any) -> Path:
    from storningsverket.homeconf import config_write_path

    env = os.environ.get("STV_KEYS_FILE")
    if env:
        return Path(env)
    return config_write_path(settings).parent / "keys.json"


# ---- DPAPI (Windows) ------------------------------------------------------
def _dpapi(data: bytes, protect: bool) -> bytes:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out))  # 0x1 = UI_FORBIDDEN
    if not ok:
        raise OSError("DPAPI misslyckades")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _encode(value: str) -> str:
    raw = value.encode("utf-8")
    if sys.platform == "win32":
        try:
            return "dpapi:" + base64.b64encode(_dpapi(raw, True)).decode("ascii")
        except Exception:  # noqa: BLE001 - fall back to plain (file is per-user anyway)
            pass
    return "plain:" + base64.b64encode(raw).decode("ascii")


def _decode(blob: str) -> str:
    kind, _, data = str(blob).partition(":")
    raw = base64.b64decode(data.encode("ascii"))
    if kind == "dpapi":
        return _dpapi(raw, False).decode("utf-8")  # pragma: no cover - Windows only
    if kind == "plain":
        return raw.decode("utf-8")
    return ""


def _load(path: Path) -> dict[str, str]:
    key = str(path)
    if key in _CACHE:
        return _CACHE[key]
    out: dict[str, str] = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for name, blob in (data.get("keys") or {}).items():
            if name in FIELDS:
                try:
                    val = _decode(blob)
                except Exception:  # noqa: BLE001 - unreadable entry (other user/machine): ignore
                    val = ""
                if val:
                    out[name] = val
    except (OSError, ValueError):
        pass
    _CACHE[key] = out
    return out


def _save(path: Path, values: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "note": "Nycklar för AIS-källor, satta i Störningsverket (INSTÄLLNINGAR). Dela inte filen.",
        "keys": {k: _encode(v) for k, v in values.items() if v},
    }
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(body, fh, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    _CACHE[str(path)] = dict(values)


def stored(settings: Any) -> dict[str, str]:
    with _LOCK:
        return dict(_load(keys_path(settings)))


def get(settings: Any, name: str) -> str:
    """Effective value: app-saved -> config.yaml -> environment."""
    label, envs, attr = FIELDS[name]
    val = stored(settings).get(name, "")
    if val:
        return val.strip()
    cfg = getattr(getattr(settings, "ais", None), attr, "") if attr else ""
    cfg = str(cfg or "")
    # settings.ais.aisstream_key may itself have been filled from the env var at load time
    if cfg and not any(cfg == os.environ.get(e, "") for e in envs):
        return cfg.strip()
    for e in envs:
        if os.environ.get(e):
            return os.environ[e].strip()
    return cfg.strip()


def origin(settings: Any, name: str) -> str:
    """'app' | 'config' | 'env' | '' - never the value."""
    label, envs, attr = FIELDS[name]
    if stored(settings).get(name):
        return "app"
    cfg = str(getattr(getattr(settings, "ais", None), attr, "") or "") if attr else ""
    if any(os.environ.get(e) for e in envs):
        if not cfg or any(cfg == os.environ.get(e, "") for e in envs):
            return "env"
    return "config" if cfg else ""


def set_key(settings: Any, name: str, value: str) -> None:
    if name not in FIELDS:
        raise KeyError_("Okänt nyckelfält.")
    v = str(value or "").strip()
    if not v or len(v) > MAX_LEN or any(ord(c) < 32 for c in v):
        raise KeyError_("Ogiltigt värde (tomt, för långt eller med styrtecken).")
    with _LOCK:
        path = keys_path(settings)
        vals = dict(_load(path))
        vals[name] = v
        _save(path, vals)


def remove_key(settings: Any, name: str) -> None:
    if name not in FIELDS:
        raise KeyError_("Okänt nyckelfält.")
    with _LOCK:
        path = keys_path(settings)
        vals = dict(_load(path))
        vals.pop(name, None)
        _save(path, vals)


def public_status(settings: Any) -> dict[str, Any]:
    """For the API: which keys are set and from where. Never the values."""
    return {n: {"label": FIELDS[n][0], "set": bool(get(settings, n)), "origin": origin(settings, n), "env": FIELDS[n][1][0]} for n in FIELDS}


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
