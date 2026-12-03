"""REGLAGE feed toggles (v0.4.0): pause / resume each data source at runtime.

State lives in ``<data_dir>/feeds.json`` so it survives restarts. A paused feed
is simply skipped by the ingest loops; nothing else changes (keys, config).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

FEEDS: tuple[tuple[str, str, str], ...] = (
    ("adsb", "ADS-B (nätkällor)", "Flygplan från adsb.fi / airplanes.live / adsb.lol / OpenSky"),
    ("digitraffic", "AIS DIGITRAFFIC", "Östersjön, Bottniska och Finska viken"),
    ("kystverket", "AIS KYSTVERKET", "Norges kust, Skagerrak"),
    ("aisstream", "AIS AISSTREAM", "Västkusten och södra Östersjön (till 31 dec 2026)"),
    ("aishub", "AIS AISHUB", "Ersättare för väst/syd efter aisstream"),
    ("barentswatch", "AIS BARENTSWATCH", "Reserv för Norge"),
    ("egna", "EGNA SENSORER", "Egna ADS-B-, AIS- och GNSS-mottagare"),
    ("osint", "OSINT", "Tips från öppna källor"),
    ("rinex", "GNSS-REFERENSSTATIONER", "EUREF/IGS-stationers SNR (BKG, fri)"),
    ("notam", "NOTAM", "NOTAM för ESAA, ENOR, EFIN, EKDK, EETT, EVRR, EYVL, EPWW och UMKK"),
)
FEED_IDS = tuple(f[0] for f in FEEDS)
_LOCK = threading.Lock()


def _path(settings: Any) -> Path:
    return Path(settings.resolved_data_dir) / "feeds.json"


def load(settings: Any) -> dict[str, bool]:
    try:
        raw = json.loads(_path(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    return {fid: bool(raw.get(fid, True)) for fid in FEED_IDS}


def is_on(settings: Any, feed_id: str) -> bool:
    if settings is None:
        return True
    try:
        return load(settings).get(feed_id, True)
    except Exception:  # noqa: BLE001 - a broken file must never stop ingest
        return True


def set_feed(settings: Any, feed_id: str, on: bool) -> dict[str, bool]:
    if feed_id not in FEED_IDS:
        raise KeyError(feed_id)
    with _LOCK:
        cur = load(settings)
        cur[feed_id] = bool(on)
        p = _path(settings)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, indent=1), encoding="utf-8")
        tmp.replace(p)
    return cur


def status(settings: Any) -> list[dict[str, Any]]:
    cur = load(settings)
    return [{"id": fid, "label": lbl, "detail": det, "on": cur[fid]} for fid, lbl, det in FEEDS]
