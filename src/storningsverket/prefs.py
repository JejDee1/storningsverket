"""Small per-user UI preferences (data_dir/prefs.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    # INSTÄLLNINGAR → "Inbyggd flygradio (eget bruk)": LYSSNA plays the public Flygradio Live
    # stream in STV's MOTTAGARE window. ON from v0.4.0 (also on upgrade, see load()).
    "radio_player": True,
    # INSTÄLLNINGAR → "Flygplansfoton (Planespotters)": photo in the aircraft målruta, looked up on click.
    "aircraft_photos": True,
    "track_minutes": 5,
    # v0.6.0 REGLAGE → UTJÄMNAD KARTA (Shift+U): smooth jammer likelihood surface (OFF = v0.5.0 bands)
    "heat_smooth": True,
}


def _path(settings: Any) -> Path:
    base = Path(getattr(settings, "resolved_data_dir", None) or getattr(settings, "data_dir", "data"))
    return base / "prefs.json"


# A saved radio_player only counts if the user chose it in this version (the old default was OFF,
# so an "off" from 0.3.x/early 0.4.0 must not keep the in-app player off after the upgrade).
RADIO_MARK = "radio_player_set_v040"


def load(settings: Any) -> dict[str, Any]:
    out = dict(DEFAULTS)
    try:
        raw = json.loads(_path(settings).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            out.update({k: raw[k] for k in DEFAULTS if k in raw and isinstance(raw[k], type(DEFAULTS[k]))})
            if not raw.get(RADIO_MARK):
                out["radio_player"] = DEFAULTS["radio_player"]
    except (OSError, ValueError):
        pass
    return out


def save(settings: Any, changes: dict[str, Any]) -> dict[str, Any]:
    cur = load(settings)
    for k, v in (changes or {}).items():
        if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])):
            cur[k] = v
    out = dict(cur)
    if "radio_player" in (changes or {}):
        cur[RADIO_MARK] = True
    else:
        try:
            if json.loads(_path(settings).read_text(encoding="utf-8")).get(RADIO_MARK):
                cur[RADIO_MARK] = True
        except (OSError, ValueError, AttributeError):
            pass
    p = _path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    return out
