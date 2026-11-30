"""Change the home position from the dashboard and persist it in the user's config.yaml.

Only the top-level ``home:`` block is rewritten (text edit), so comments and every
other setting in the file stay as they were. The running Settings object is
updated in place, so rings, BRG/RNG, alert ranges and the notification radius
use the new home immediately - no restart.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from storningsverket.config import DEFAULT_HOME_LAT, DEFAULT_HOME_LON, Home, Settings

DEFAULT_HOME = {"name": Home.name, "lat": DEFAULT_HOME_LAT, "lon": DEFAULT_HOME_LON}
MAX_NAME = 40
# Top-level "home:" (block or flow style) up to the next top-level key / end of file.
_HOME_BLOCK = re.compile(r"(?m)^home:[^\n]*\n(?:(?:[ \t]+[^\n]*|[ \t]*)\n)*")


class HomeError(ValueError):
    pass


def validate(name: Any, lat: Any, lon: Any) -> dict[str, Any]:
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError) as exc:
        raise HomeError("Latitud och longitud måste vara tal (decimalgrader, t.ex. 57.70 och 12.40).") from exc
    if not (-90.0 <= la <= 90.0) or not (-180.0 <= lo <= 180.0) or la != la or lo != lo:
        raise HomeError("Latitud ska vara mellan -90 och 90 och longitud mellan -180 och 180.")
    nm = re.sub(r"[\x00-\x1f\x7f\"\\{}\[\]#:]", "", str(name or "")).strip()[:MAX_NAME] or "Hem"
    return {"name": nm, "lat": round(la, 5), "lon": round(lo, 5)}


def config_write_path(settings: Settings) -> Path:
    """The file that is read at the next start: STV_CONFIG, else config.yaml in the working dir."""
    env = os.environ.get("STV_CONFIG")
    if env:
        return Path(env)
    p = settings.config_path
    if p is not None and p.name == "config.yaml":
        return p
    return Path.cwd() / "config.yaml"


def home_block(h: dict[str, Any]) -> str:
    return f"home:\n  name: \"{h['name']}\"\n  lat: {h['lat']}\n  lon: {h['lon']}\n"


def rewrite_home(text: str, h: dict[str, Any]) -> str:
    block = home_block(h)
    m = _HOME_BLOCK.search(text)
    if m:
        # keep blank lines / comments that followed the block
        tail = m.group(0)[len(m.group(0).rstrip("\n \t")):]
        return text[: m.start()] + block + ("\n" if tail.count("\n") > 1 else "") + text[m.end():]
    sep = "" if not text or text.endswith("\n") else "\n"
    return text + sep + "\n# Hemposition (satt från instrumentpanelen)\n" + block


def save_home(settings: Settings, h: dict[str, Any]) -> Path:
    path = config_write_path(settings)
    if path.is_file():
        text = path.read_text(encoding="utf-8")
    elif settings.config_path is not None and settings.config_path.is_file():
        text = settings.config_path.read_text(encoding="utf-8")  # e.g. seed from config.example.yaml
    else:
        text = ""
    new = rewrite_home(text, h)
    parsed = yaml.safe_load(new) or {}
    got = parsed.get("home") or {}
    if str(got.get("name")) != h["name"] or float(got.get("lat")) != h["lat"] or float(got.get("lon")) != h["lon"]:
        raise HomeError("Kunde inte skriva hemposition till config.yaml utan att ändra annat.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new, encoding="utf-8")
    os.replace(tmp, path)
    settings.config_path = path
    return path


def apply_home(settings: Settings, h: dict[str, Any]) -> None:
    old = (settings.home.lat, settings.home.lon)
    settings.home.name, settings.home.lat, settings.home.lon = h["name"], h["lat"], h["lon"]
    # The single-query ADS-B/AIS area (used when coverage is off) followed the old home: move it too.
    if (round(settings.region.lat, 4), round(settings.region.lon, 4)) == (round(old[0], 4), round(old[1], 4)):
        settings.region.lat, settings.region.lon = h["lat"], h["lon"]
    try:  # own receivers at "samma som hem" follow the new home
        from storningsverket.receivers.manager import get_manager

        mgr = get_manager()
        if mgr is not None:
            mgr.follow_home()
    except Exception:  # noqa: BLE001
        pass


def set_home(settings: Settings, name: Any, lat: Any, lon: Any, *, persist: bool = True) -> dict[str, Any]:
    h = validate(name, lat, lon)
    path = save_home(settings, h) if persist else None
    apply_home(settings, h)
    return {"home": h, "config_path": str(path) if path else None, "default": dict(DEFAULT_HOME)}
