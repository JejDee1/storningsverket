"""Background jammer localization (v0.5.0): runs localize/jam.py every few minutes.

Stores each source estimate in jam_estimates (with a track id across runs), a combined
probability surface in heatmaps (for the SANNOLIKHET layer and playback) and keeps the last
result in memory for /api/jammers. RÄKNA OM (Shift+K) forces a run now.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from storningsverket.localize import jam

_LOCK = threading.Lock()
_LAST: dict[str, Any] = {}
INTERVAL_S = 300
WINDOW_MIN = 45.0


def last() -> dict[str, Any]:
    return dict(_LAST)


def _history(conn: Any, now: float, minutes: float = 75.0) -> list[dict[str, Any]]:
    since = jam._iso(now - minutes * 60)
    rows = conn.execute("SELECT ts, track_id, lat, lon, area_50_km2 FROM jam_estimates WHERE ts >= ? ORDER BY ts", (since,)).fetchall()
    return [{"t": jam._ts(r["ts"]), "track_id": r["track_id"], "lat": r["lat"], "lon": r["lon"], "area_50_km2": r["area_50_km2"]} for r in rows]


def _recent_vessels(conn: Any, now: float, max_age_s: float = 1200.0) -> list[dict[str, Any]]:
    from storningsverket.lookup import enrich_vessel

    since = jam._iso(now - max_age_s)
    try:
        last = conn.execute("SELECT MAX(ts) AS ts FROM ais_observations WHERE ts >= ?", (since,)).fetchone()
        if not last or not last["ts"]:
            return []
        rows = conn.execute("SELECT mmsi, name, ship_type, lat, lon, sog, cog, heading FROM ais_observations WHERE ts = ?",
                            (last["ts"],)).fetchall()
    except Exception:  # noqa: BLE001
        return []
    return [enrich_vessel(dict(r)) for r in rows]


def run_once(settings: Any, *, now: float | None = None, store: bool = True, minutes: float | None = None) -> dict[str, Any]:
    from storningsverket.db import connect, insert_heatmap, session
    from storningsverket.geo import to_mgrs

    now = now or time.time()
    minutes = float(minutes or getattr(settings, "jam_window_minutes", WINDOW_MIN) or WINDOW_MIN)
    with _LOCK:
        conn = connect(settings.db_path)
        try:
            rows = jam.window_rows(conn, minutes=minutes, now=now)
            hist = _history(conn, now)
            vessels = _recent_vessels(conn, now)
        finally:
            conn.close()
        try:
            from storningsverket import prefs as _prefs

            smooth = bool(_prefs.load(settings).get("heat_smooth", True))
        except Exception:  # noqa: BLE001
            smooth = True
        res = jam.estimate(rows, now=now, minutes=minutes, smooth=smooth)
        res["smooth"] = smooth
        try:  # v0.5.0 (c): OSINT site list as a prior that the data can override
            from storningsverket.localize.sites import apply_prior, load as load_sites

            site_list = load_sites(settings)
            for e in res["estimates"]:
                apply_prior(e, site_list)
        except Exception:  # noqa: BLE001 - the prior is optional
            pass
        ests = jam.track([{**h} for h in hist], res["estimates"], now)
        for e in ests:
            th = [h for h in hist if h["track_id"] == e["track_id"]] + [{"t": now, "lat": e["lat"], "lon": e["lon"], "area_50_km2": e["area_50_km2"]}]
            e.update(jam.motion(th))
            e["track"] = [[round(h["lon"], 4), round(h["lat"], 4), jam._iso(h["t"])] for h in th[-24:]]
            e["mgrs"] = jam_mgrs = to_mgrs(e["lat"], e["lon"], 4)
            mv = f" · rörlig ≈ {e['speed_kn']:.0f} kn mot {e['course_deg']}° (trolig fartygsburen)" if e.get("moving") else ""
            if e.get("moving"):
                from storningsverket.localize.shipcorr import candidates

                e["ship_candidates"] = candidates(e, vessels)
                if e["ship_candidates"]:
                    c0 = e["ship_candidates"][0]
                    mv += f" · kandidatfartyg (ej bekräftat): {c0['name'] or c0['mmsi']}" + (
                        f" +{len(e['ship_candidates']) - 1}" if len(e["ship_candidates"]) > 1 else "")
            if e.get("site"):
                mv += f" · nära OSINT-plats {e['site']['name']} ({e['site']['dist_km']} km)"
            e["label"] = (f"STÖRKÄLLA {e['track_id']} ≈ {jam_mgrs} · {e['lat']:.2f} N {e['lon']:.2f} E · 50 %: {int(e['area_50_km2'] or 0)} km²"
                          f" · {e['quality'].upper()}{mv}")
        res["ts"] = jam._iso(now)
        res["estimates"] = ests
        if store and not ests:
            with session(settings.db_path) as c2:  # clear the map layer: no current source
                insert_heatmap(c2, {"method": "radio_horizon_transitions", "n_cells": 0, "cells": [], "peak": None,
                                    "n_sources": 0, "note": res.get("text")}, ts=res["ts"])
        if store and ests:
            cells = []
            for e in ests:
                cells += e["cells"]
            best = min(ests, key=lambda e: e.get("area_50_km2") or 1e12)
            hm = {"method": "radio_horizon_transitions", "n_cells": len(cells), "cells": cells,
                  "peak": {"lat": best["lat"], "lon": best["lon"], "p": 1.0},
                  "area_50_km2": best["area_50_km2"], "area_90_km2": best["area_90_km2"],
                  "n_sources": len(ests), "note": res["text"]}
            with session(settings.db_path) as c2:
                for e in ests:
                    c2.execute("INSERT INTO jam_estimates (ts, track_id, lat, lon, area_50_km2, area_90_km2, quality, r_power_km, n_aircraft, n_boundary, data) "
                               "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                               (res["ts"], e["track_id"], e["lat"], e["lon"], e["area_50_km2"], e["area_90_km2"], e["quality"],
                                e["r_power_km"], e["n_aircraft"], e["n_boundary"], json.dumps({k: v for k, v in e.items() if k != "cells"})))
                insert_heatmap(c2, hm, ts=res["ts"])
        slim = {**res, "estimates": [{k: v for k, v in e.items() if k != "cells"} for e in ests]}
        _LAST.clear()
        _LAST.update(slim)
        return slim


def runner(settings: Any, stop_event: threading.Event, *, first_delay: float = 90.0) -> None:
    if stop_event.wait(first_delay):
        return
    while True:
        try:
            run_once(settings)
        except Exception as exc:  # noqa: BLE001 - never kill the app
            _LAST.update({"state": "error", "text": f"fel vid lokalisering: {type(exc).__name__}"})
        if stop_event.wait(INTERVAL_S):
            return
