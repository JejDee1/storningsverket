"""Small per-user UI preferences (data_dir/prefs.json). Everything is off by default."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    # INSTÄLLNINGAR → "Inbyggd flygradio (eget bruk)": LYSSNA plays the public Flygradio Live
    # stream in an STV window instead of opening flygradiolive.se in the browser.
    "radio_player": False,
}


def _path(settings: Any) -> Path:
    base = Path(getattr(settings, "resolved_data_dir", None) or getattr(settings, "data_dir", "data"))
    return base / "prefs.json"


def load(settings: Any) -> dict[str, Any]:
    out = dict(DEFAULTS)
    try:
        raw = json.loads(_path(settings).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            out.update({k: raw[k] for k in DEFAULTS if k in raw})
    except (OSError, ValueError):
        pass
    return out


def save(settings: Any, changes: dict[str, Any]) -> dict[str, Any]:
    cur = load(settings)
    for k, v in (changes or {}).items():
        if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])):
            cur[k] = v
    p = _path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    return cur
