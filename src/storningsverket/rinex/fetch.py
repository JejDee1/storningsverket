"""X4: fetch the latest hourly EUREF/IGS near-real-time observation files.

Source: BKG GNSS Data Center (igs.bkg.bund.de, EUREF NRT, free, no key).
Files are Compact RINEX 3 (``*_01H_30S_MO.crx.gz``); decompressed in pure
Python (rinex/crx.py). Only the S (SNR) observables are kept: 15-min means
per station / constellation / band are stored in ``<data_dir>/rinex/`` and the
LOESS + Z-score runs over the last 24 h of means.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from storningsverket.geo import haversine_m
from storningsverket.rinex.anomaly import window_means, zscore_anomalies
from storningsverket.rinex.crx import read_crx_gz
from storningsverket.rinex.parse import parse_snr
from storningsverket.rinex.stations import load_stations

BASE = "https://igs.bkg.bund.de/root_ftp/EUREF/nrt"
UA = {"User-Agent": "Storningsverket/Pejl m/26 (EUREF NRT SNR)"}
KEEP_HOURS = 24


def _dir(settings: Any) -> Path:
    p = Path(settings.resolved_data_dir) / "rinex"
    p.mkdir(parents=True, exist_ok=True)
    return p


# Whole Nordic/Baltic area (Sweden, Norway, Finland, Denmark, the Baltics, Polish coast,
# Kaliningrad, northern Germany, the whole Baltic Sea) — not only near the pejlplats.
AREA = (53.0, 71.5, 3.5, 33.0)


def area_stations(lat: float, lon: float) -> list[dict[str, Any]]:
    """Every NRT station in the area, sorted by country then id; distance is extra info."""
    st = [s for s in load_stations() if s.get("nrt") and AREA[0] <= s["lat"] <= AREA[1] and AREA[2] <= s["lon"] <= AREA[3]]
    for s in st:
        s["dist_km"] = round(haversine_m(lat, lon, s["lat"], s["lon"]) / 1000.0, 1)
    return sorted(st, key=lambda s: (s.get("country") or "", s["id"]))


def nearest_stations(lat: float, lon: float, *, n: int = 4, max_km: float = 700.0) -> list[dict[str, Any]]:
    st = sorted(area_stations(lat, lon), key=lambda s: s["dist_km"])
    return [s for s in st if s["dist_km"] <= max_km][:n]


def hour_dir(dt: datetime) -> str:
    return f"{BASE}/{dt.strftime('%j')}/{dt.strftime('%H')}/"


def _listing(http: httpx.Client, url: str) -> list[str]:
    r = http.get(url)
    r.raise_for_status()
    return re.findall(r'href="([A-Z0-9]{9}_[RSU]_\d{11}_01H_30S_MO\.crx\.gz)"', r.text)


def _load_means(path: Path) -> list[dict[str, Any]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def update(settings: Any, *, now: datetime | None = None, n: int | None = None, http: httpx.Client | None = None) -> dict[str, Any]:
    """Fetch the newest complete hour for every station in the area (``n`` = nearest only, for tests)."""
    now = now or datetime.now(timezone.utc)
    home = settings.home
    stations = nearest_stations(home.lat, home.lon, n=n, max_km=1e9) if n else area_stations(home.lat, home.lon)
    own = http is None
    http = http or httpx.Client(timeout=40.0, headers=UA, follow_redirects=True)
    fetched, errors = [], []
    try:
        listing: list[str] = []
        hour = None
        for back in (1, 2, 3):
            h = (now - timedelta(hours=back)).replace(minute=0, second=0, microsecond=0)
            try:
                listing = _listing(http, hour_dir(h))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{h:%H} UTC: {type(exc).__name__}")
                continue
            if listing:
                hour = h
                break
        if hour is None:
            return {"ok": False, "stations": stations, "errors": errors or ["ingen timfil ännu"]}
        tag = hour.strftime("%Y%j%H00")
        for s in stations:
            name = next((f for f in listing if f.startswith(s["nrt"]) and tag in f), None)
            if not name:
                errors.append(f"{s['id']}: saknas för {hour:%H} UTC")
                continue
            means_path = _dir(settings) / f"{s['id']}-means.json"
            means = _load_means(means_path)
            if any(m.get("file") == name for m in means):
                fetched.append({"id": s["id"], "file": name, "cached": True})
                continue
            time.sleep(0.3)  # polite: one file at a time
            try:
                r = http.get(hour_dir(hour) + name)
                r.raise_for_status()
                text = read_crx_gz(r.content)
                samples = parse_snr(text, station=s["id"])
                wm = window_means(samples)
                for m in wm:
                    m["file"] = name
                cutoff = (now - timedelta(hours=KEEP_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
                means = [m for m in means if m["ts"] >= cutoff] + wm
                means_path.write_text(json.dumps(means), encoding="utf-8")
                fetched.append({"id": s["id"], "file": name, "n_samples": len(samples), "n_windows": len(wm)})
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{s['id']}: {type(exc).__name__}: {str(exc)[:80]}")
    finally:
        if own:
            http.close()
    return {"ok": bool(fetched), "hour": hour.strftime("%Y-%m-%dT%H:00Z") if hour else None, "fetched": fetched, "errors": errors,
            "stations": stations, "t": time.time()}


def assessment(settings: Any, *, n: int | None = None) -> dict[str, Any]:
    """Latest 15-min SNR per station/band with LOESS + Z-score, from stored means (whole area)."""
    home = settings.home
    stations = nearest_stations(home.lat, home.lon, n=n, max_km=1e9) if n else area_stations(home.lat, home.lon)
    rows = []
    for s in stations:
        means = _load_means(_dir(settings) / f"{s['id']}-means.json")
        if not means:
            rows.append({**s, "status": "ingen data ännu", "bands": []})
            continue
        z = zscore_anomalies(means)
        last_ts = max(m["ts"] for m in z)
        latest = [m for m in z if m["ts"] == last_ts]
        anomalous = [m for m in latest if m.get("anomaly")]
        rows.append({
            **s, "ts": last_ts, "n_windows": len({m["ts"] for m in z}),
            "status": "AVVIKELSE" if anomalous else "normal",
            "bands": sorted(({"constellation": m["constellation"], "band": m["band"], "snr_mean": m["snr_mean"],
                              "z": m.get("z"), "anomaly": m.get("anomaly")} for m in latest),
                            key=lambda b: (b["constellation"], b["band"])),
        })
    n_anom = sum(1 for r in rows if r.get("status") == "AVVIKELSE")
    n_data = sum(1 for r in rows if r.get("bands"))
    regions: dict[str, dict[str, int]] = {}
    for r in rows:
        g = regions.setdefault(r.get("region") or r.get("country") or "?", {"n": 0, "data": 0, "anomaly": 0})
        g["n"] += 1
        g["data"] += 1 if r.get("bands") else 0
        g["anomaly"] += 1 if r.get("status") == "AVVIKELSE" else 0
    return {
        "regions": regions,
        "n_stations": len(rows),
        "n_with_data": n_data,
        "stations": rows,
        "n_anomaly": n_anom,
        "assessment": (
            f"{n_anom} av {n_data} referensstationer med data visar SNR-fall (Z ≤ −2,5) — stöder en störningsbedömning i området."
            if n_anom else (f"{n_data} av {len(rows)} referensstationer i Norden/Östersjön har data och visar normal SNR — inget oberoende stöd för störning på marknivå just nu."
             if n_data else f"Ingen data ännu från de {len(rows)} referensstationerna — hämtas varje timme.")
        ),
        "note": "Källa: EUREF/IGS NRT via BKG (fri, timfiler, en fil i taget). Alla stationer i Norden, Baltikum, Polens kust och Östersjön. 15-min medel-SNR per band/konstellation, LOESS-trend och Z-score över 24 h. Avstånd = från pejlplatsen.",
    }
