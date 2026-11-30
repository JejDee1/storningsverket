"""FastAPI app: local dashboard + JSON API. Ingest runs in a background thread."""

from __future__ import annotations

import threading
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from storningsverket import __version__
from storningsverket.adsb.ingest import ingest_once
from storningsverket.alerts import build_alerts, recent_spoof_events  # noqa: F401 — re-exported
from storningsverket.api.gnss_cells import register_gnss_routes
from storningsverket.lookup import enrich_aircraft, enrich_vessel
from storningsverket.config import Settings, load_settings
from storningsverket.db import (
    connect,
    latest_ais_run,
    hex_trends,
    ingest_history,
    latest_hexes,
    list_notams,
    latest_observations,
    latest_run,
    latest_localizations,
    latest_vessels,
)
from storningsverket.geo import bearing_deg, haversine_m, h3_boundary_lonlat, ring_polygon, to_mgrs


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def _static_dir() -> Path:
    pkg = Path(__file__).resolve().parent.parent / "static"
    if pkg.is_dir():
        return pkg
    traversable = resources.files("storningsverket") / "static"
    return Path(str(traversable))


def _hex_feature(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": {
            "h3_cell": row["h3_cell"],
            "band": row["band"],
            "pct_bad": row["pct_bad"],
            "n_good": row["n_good"],
            "n_bad": row["n_bad"],
            "n_unknown": row["n_unknown"],
            "bucket_start": row["bucket_start"],
        },
        "geometry": {"type": "Polygon", "coordinates": [h3_boundary_lonlat(row["h3_cell"])]},
    }


def _aisstream_status(settings: Settings) -> dict[str, Any]:
    """Status without ever exposing the key."""
    from storningsverket.ais.aisstream import bbox, get_collector, resolve_key

    col = get_collector()
    if col is not None:
        return col.status()
    return {"configured": bool(resolve_key(settings)), "connected": False, "n_vessels": 0, "bbox": bbox(settings), "error": None}


def _ais_sources(settings: Settings, ais_run: dict[str, Any] | None) -> dict[str, Any]:
    """Per-source AIS state for the status bar and INSTÄLLNINGAR (never any key)."""
    import re as _re

    from storningsverket.ais.aisstream import resolve_key
    from storningsverket.ais.keyed import aishub_configured, barentswatch_configured
    from storningsverket.ais.kystverket import get_collector as kv_collector

    counts = {m.group(1): int(m.group(2)) for m in _re.finditer(r"([a-z]+):(\d+)", (ais_run or {}).get("source") or "")}
    errs = {}
    for part in ((ais_run or {}).get("error") or "").split("; "):
        name, _, msg = part.partition(": ")
        if msg:
            errs[name.strip()] = msg.strip()
    ais = settings.ais
    out: list[dict[str, Any]] = []

    def add(sid: str, label: str, area: str, *, enabled: bool, n: int | None, detail: str = "", state: str | None = None) -> None:
        if state is None:
            state = "off" if not enabled else ("ok" if (n or 0) > 0 else "bad")
        out.append({"id": sid, "label": label, "area": area, "state": state, "n": n, "detail": detail})

    add("digitraffic", "Digitraffic", "Östersjön, Bottniska viken, Finska viken", enabled=bool(ais.digitraffic),
        n=counts.get("digitraffic"), detail=errs.get("digitraffic", "") if ais.digitraffic else "avstängd i config.yaml")
    kv = kv_collector()
    if ais.kystverket:
        st = kv.status() if kv is not None else {}
        n = st.get("n_vessels", counts.get("kystverket"))
        if kv is not None and st.get("connected") and not n:
            add("kystverket", "Kystverket", "Norges kust till Barents hav, Skagerrak, Nordsjön vid Norge", enabled=True, n=0,
                detail="ansluten, tar emot …", state="warn")
        else:
            add("kystverket", "Kystverket", "Norges kust till Barents hav, Skagerrak, Nordsjön vid Norge", enabled=True, n=n,
                detail=(st.get("error") or errs.get("kystverket") or ""))
    else:
        add("kystverket", "Kystverket", "Norges kust", enabled=False, n=None, detail="avstängd i config.yaml")
    a_st = _aisstream_status(settings)
    if not resolve_key(settings):
        add("aisstream", "aisstream.io", "hela regionen: västkusten, Kattegatt, Danmark, Nordsjön, Norge", enabled=False, n=None,
            detail="ingen nyckel – lägg in en gratis nyckel under INSTÄLLNINGAR (O)", state="off")
    elif a_st.get("connecting") and not a_st.get("n_vessels"):
        add("aisstream", "aisstream.io", "hela regionen", enabled=True, n=0, state="warn",
            detail=f"ansluter (försök {a_st.get('attempts') or 1}) – aisstream svarar långsamt, upp till en minut"
            + (f"; senast: {a_st['error']}" if a_st.get("error") else ""))
    elif a_st.get("connected") and not a_st.get("n_vessels"):
        add("aisstream", "aisstream.io", "hela regionen", enabled=True, n=0, detail="ansluten, tar emot …", state="warn")
    else:
        add("aisstream", "aisstream.io", "hela regionen", enabled=True, n=a_st.get("n_vessels"),
            detail=a_st.get("error") or ("" if a_st.get("connected") else "ansluter …"))
    for sid, label, conf in (("barentswatch", "BarentsWatch", barentswatch_configured(settings)), ("aishub", "AISHub", aishub_configured(settings))):
        add(sid, label, "Norge" if sid == "barentswatch" else "delade stationer", enabled=conf, n=counts.get(sid) if conf else None,
            detail=errs.get(sid, "") if conf else "ingen nyckel", state=None if conf else "off")
    if counts.get("egen") is not None:
        e_err = errs.get("egen mottagare", "")
        add("egen", "Egen sensor", "egen antenn", enabled=True, n=counts.get("egen"),
            detail=e_err or ("" if counts.get("egen") else "inga fartyg hörda ännu"),
            state=None if (e_err or counts.get("egen")) else "warn")
    live = {x["id"] for x in out if x["state"] in ("ok", "warn")}
    hint = ""
    if not live & {"aisstream", "kystverket", "barentswatch", "aishub"}:
        hint = "Bara Östersjön: Kystverket (Norge) nås inte och ingen aisstream-nyckel finns. Lägg in en gratis nyckel under INSTÄLLNINGAR (O)."
    elif "aisstream" not in live and not (live & {"barentswatch", "aishub"}):
        hint = "Västkusten, Kattegatt, Danmark och Nordsjön kräver en gratis aisstream-nyckel (INSTÄLLNINGAR, O)."
    return {"sources": out, "hint": hint}


def cross_source_term(aircraft: list[dict[str, Any]]) -> dict[str, Any]:
    from storningsverket.adsb.crosscheck import cross_source_term as _t

    return _t(aircraft)


def _xs_agreement(aircraft: list[dict[str, Any]]) -> dict[str, Any]:
    checked = [a for a in aircraft if a.get("xsrc") is not None]
    ok = sum(1 for a in checked if int(a["xsrc"]) == 1)
    return {"n_checked": len(checked), "n_agree": ok}


def spoof_geojson(events: list[dict[str, Any]], settings: Settings) -> dict[str, Any]:
    from storningsverket.spoof.detect import SPOOF_LABELS

    home = settings.home
    feats: list[dict[str, Any]] = []
    for ev in events:
        if ev.get("lat") is None or ev.get("lon") is None:
            continue
        props = {k: ev.get(k) for k in ("ts", "icao", "flight", "kind", "priority", "nic", "value", "detail")}
        props["label"] = SPOOF_LABELS.get(ev["kind"], ev["kind"])
        props["alert_class"] = "spoofing"
        props["range_km"] = round(haversine_m(home.lat, home.lon, ev["lat"], ev["lon"]) / 1000.0, 1)
        props["bearing"] = round(bearing_deg(home.lat, home.lon, ev["lat"], ev["lon"]), 1)
        feats.append({"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": [ev["lon"], ev["lat"]]}})
        if ev.get("prev_lat") is not None and ev.get("prev_lon") is not None:
            feats.append(
                {
                    "type": "Feature",
                    "properties": {**props, "segment": True},
                    "geometry": {"type": "LineString", "coordinates": [[ev["prev_lon"], ev["prev_lat"]], [ev["lon"], ev["lat"]]]},
                }
            )
    return {"type": "FeatureCollection", "features": feats}


def _receiver_status() -> dict[str, Any] | None:
    try:
        from storningsverket.receivers.manager import get_manager

        mgr = get_manager()
        return mgr.status() if mgr else None
    except Exception:  # noqa: BLE001
        return None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="Störningsverket", version=__version__)
    app.state.settings = settings
    app.state.ingest_lock = threading.Lock()
    app.state.last_ingest_error: str | None = None
    stop_event = threading.Event()
    app.state.stop_event = stop_event

    def _loop() -> None:
        from storningsverket.adsb.ingest import ingest_loop

        try:
            ingest_loop(settings, once=False)
        except Exception:
            if not stop_event.is_set():
                raise

    @app.on_event("startup")
    def _startup() -> None:
        # Seed one snapshot so the dashboard is not empty, then poll.
        def runner() -> None:
            try:
                ingest_once(settings)
            except Exception as exc:  # noqa: BLE001
                app.state.last_ingest_error = str(exc)
            interval = max(1, int(settings.adsb.poll_seconds))
            while not stop_event.wait(interval):
                try:
                    ingest_once(settings)
                    app.state.last_ingest_error = None
                except Exception as exc:  # noqa: BLE001
                    app.state.last_ingest_error = str(exc)

        if settings.reports.enabled and settings.reports.auto:
            def report_runner() -> None:
                from storningsverket.report import ensure_yesterday

                while True:
                    try:
                        ensure_yesterday(settings)
                    except Exception as exc:  # noqa: BLE001
                        app.state.last_report_error = str(exc)
                    if stop_event.wait(600):
                        return

            threading.Thread(target=report_runner, name="stv-daily-report", daemon=True).start()
        thread = threading.Thread(target=runner, name="stv-adsb-ingest", daemon=True)
        app.state.ingest_thread = thread
        thread.start()
        if settings.ais.enabled:
            def ais_runner() -> None:
                from storningsverket.ais.ingest import ingest_ais_once

                interval = max(30, int(settings.ais.poll_seconds))
                try:
                    ingest_ais_once(settings)
                    # the streaming sources (Kystverket, aisstream) fill up during the first
                    # minute; one early extra round puts them on the map sooner
                    if not stop_event.wait(25):
                        ingest_ais_once(settings)
                except Exception as exc:  # noqa: BLE001
                    app.state.last_ais_error = str(exc)
                while not stop_event.wait(interval):
                    try:
                        ingest_ais_once(settings)
                        app.state.last_ais_error = None
                    except Exception as exc:  # noqa: BLE001
                        app.state.last_ais_error = str(exc)

            app.state.last_ais_error = None
            from storningsverket.ais.aisstream import start_collector

            # Free west-coast AIS from aisstream.io (only when a key is configured).
            app.state.aisstream = start_collector(settings)
            # Keyless Norway (Kystverket): one long-lived TCP connection.
            from storningsverket.ais.kystverket import start_collector as start_kystverket

            app.state.kystverket = start_kystverket(settings)
            ais_thread = threading.Thread(target=ais_runner, name="stv-ais-ingest", daemon=True)
            app.state.ais_thread = ais_thread
            ais_thread.start()
        try:  # optional own receivers (no-op when none is configured)
            from storningsverket.receivers.manager import start_manager

            app.state.receivers = start_manager(settings)
        except Exception as exc:  # noqa: BLE001 - must never stop the app
            app.state.receivers_error = str(exc)

    @app.on_event("shutdown")
    def _shutdown() -> None:
        stop_event.set()
        from storningsverket.ais.aisstream import stop_collector

        stop_collector()
        from storningsverket.ais.kystverket import stop_collector as stop_kystverket

        stop_kystverket()
        from storningsverket.receivers.manager import stop_manager

        stop_manager()

    def _foreign(request: Request) -> JSONResponse | None:
        """Changing settings is only allowed from the dashboard itself (same host)."""
        from urllib.parse import urlparse

        origin = request.headers.get("origin")
        if origin:
            o = urlparse(origin)
            host = (request.headers.get("host") or "").split(":")[0]
            if o.hostname not in ("127.0.0.1", "localhost", "::1", host):
                return JSONResponse({"ok": False, "error": "Fel ursprung."}, status_code=403)
        return None

    @app.get("/api/settings")
    def api_settings() -> dict[str, Any]:
        from storningsverket.settingsconf import public_settings

        return public_settings(settings)

    @app.post("/api/settings/keys")
    def api_settings_keys(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        """Save or remove AIS keys. Values are never echoed back."""
        if (bad := _foreign(request)) is not None:
            return bad
        from storningsverket import keystore
        from storningsverket.ais.keyed import forget_tokens
        from storningsverket.settingsconf import SOURCES, public_settings

        source = str(body.get("source") or "")
        if source not in SOURCES:
            return JSONResponse({"ok": False, "error": "Okänd källa."}, status_code=400)
        try:
            if body.get("remove"):
                for f in SOURCES[source]:
                    keystore.remove_key(settings, f)
            else:
                vals = body.get("values") or {}
                if not all(str(vals.get(f) or "").strip() for f in SOURCES[source]):
                    return JSONResponse({"ok": False, "error": "Fyll i alla fält för källan."}, status_code=400)
                for f in SOURCES[source]:
                    keystore.set_key(settings, f, vals.get(f))
        except keystore.KeyError_ as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except OSError as exc:
            return JSONResponse({"ok": False, "error": f"Kunde inte skriva nyckelfilen: {exc.strerror or type(exc).__name__}"}, status_code=500)
        forget_tokens()
        if source == "aisstream" and settings.ais.enabled:
            from storningsverket.ais.aisstream import restart_collector

            app.state.aisstream = restart_collector(settings)
        return JSONResponse({"ok": True, **public_settings(settings)})

    @app.post("/api/settings/test-key")
    def api_settings_test_key(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        if (bad := _foreign(request)) is not None:
            return bad
        from storningsverket.settingsconf import test_source

        return JSONResponse(test_source(settings, str(body.get("source") or ""), body.get("values") or {}))

    @app.post("/api/settings/receivers")
    def api_settings_receivers(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        if (bad := _foreign(request)) is not None:
            return bad
        from storningsverket.receivers.manager import ReceiverError, start_manager
        from storningsverket.settingsconf import public_settings, save_receivers

        try:
            save_receivers(settings, body.get("adsb") or {}, body.get("ais") or {})
        except ReceiverError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except OSError as exc:
            return JSONResponse({"ok": False, "error": f"Kunde inte skriva config.yaml: {exc.strerror or type(exc).__name__}"}, status_code=500)
        app.state.receivers = start_manager(settings)
        return JSONResponse({"ok": True, **public_settings(settings)})

    @app.get("/api/sensors")
    def api_sensors() -> dict[str, Any]:
        from storningsverket.receivers.manager import sensors

        return {"sensors": sensors(settings)}

    @app.post("/api/settings/sensor-position")
    def api_sensor_position(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        """Set a sensor's sensorplats (right-click on the map, or 'kartans mitt'); no restart."""
        if (bad := _foreign(request)) is not None:
            return bad
        from storningsverket.receivers.manager import ReceiverError, sensors, start_manager
        from storningsverket.settingsconf import public_settings, set_sensor_position

        try:
            set_sensor_position(settings, str(body.get("family") or ""), body)
        except ReceiverError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except OSError as exc:
            return JSONResponse({"ok": False, "error": f"Kunde inte skriva config.yaml: {exc.strerror or type(exc).__name__}"}, status_code=500)
        app.state.receivers = start_manager(settings)
        return JSONResponse({"ok": True, "sensors": sensors(settings), **public_settings(settings)})

    @app.post("/api/settings/test-receiver")
    def api_settings_test_receiver(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        if (bad := _foreign(request)) is not None:
            return bad
        from storningsverket.receivers.manager import ReceiverError, get_manager, probe_input, validate_input

        fam = "ais" if body.get("family") == "ais" else "adsb"
        try:
            cfg = validate_input(fam, body.get("input") or {})
        except ReceiverError as exc:
            return JSONResponse({"ok": False, "detail": str(exc)}, status_code=400)
        mgr = get_manager()
        running = getattr(mgr, fam) if mgr else None
        secs = float(body.get("seconds") or 6.0)
        return JSONResponse(probe_input(fam, cfg, seconds=max(1.0, min(secs, 15.0)), ref=(settings.home.lat, settings.home.lon), running=running))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "storningsverket"}

    @app.get("/api/config")
    def api_config() -> dict[str, Any]:
        return settings.public_dict()

    @app.get("/api/home")
    def api_home() -> dict[str, Any]:
        from storningsverket.homeconf import DEFAULT_HOME, config_write_path

        h = settings.home
        return {
            "home": {"name": h.name, "lat": h.lat, "lon": h.lon},
            "default": dict(DEFAULT_HOME),
            "config_path": str(config_write_path(settings)),
        }

    @app.post("/api/home")
    def api_set_home(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
        """Set (or reset) home; written to the user's config.yaml and applied at once."""

        from storningsverket.homeconf import DEFAULT_HOME, HomeError, set_home

        if (bad := _foreign(request)) is not None:
            return bad
        try:
            if body.get("reset"):
                res = set_home(settings, DEFAULT_HOME["name"], DEFAULT_HOME["lat"], DEFAULT_HOME["lon"])
            else:
                res = set_home(settings, body.get("name"), body.get("lat"), body.get("lon"))
        except HomeError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        except OSError as exc:
            return JSONResponse({"ok": False, "error": f"Kunde inte skriva config.yaml: {exc.strerror or exc}"}, status_code=500)
        return JSONResponse({"ok": True, **res, "config": settings.public_dict()})

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            run = latest_run(conn)
            hexes = latest_hexes(conn)
            aircraft = latest_observations(conn)
            ais_run = latest_ais_run(conn)
            vessels = latest_vessels(conn)
            spoof = recent_spoof_events(conn, settings)
        finally:
            conn.close()
        degraded = sum(1 for a in aircraft if a.get("degraded"))
        alerts = build_alerts(hexes, aircraft, settings, spoof)
        p1 = sum(1 for a in alerts if a["priority"] == "P1")
        return {
            "feed": {
                "ok": bool(run and run.get("ok")) and not app.state.last_ingest_error,
                "source": (run or {}).get("source"),
                "last_update": (run or {}).get("ts"),
                "n_aircraft": (run or {}).get("n_aircraft", 0),
                "n_degraded": (run or {}).get("n_degraded", 0),
                "n_excluded": (run or {}).get("n_excluded", 0),
                "error": app.state.last_ingest_error or (run or {}).get("error"),
                "poll_seconds": settings.adsb.poll_seconds,
            },
            "ais": {
                "ok": bool(ais_run and ais_run.get("ok")) and not getattr(app.state, "last_ais_error", None),
                "source": (ais_run or {}).get("source"),
                "last_update": (ais_run or {}).get("ts"),
                "n_vessels": (ais_run or {}).get("n_vessels", 0),
                "error": getattr(app.state, "last_ais_error", None) or (ais_run or {}).get("error"),
                "aisstream": _aisstream_status(settings),
                **_ais_sources(settings, ais_run),
            },
            "receivers": _receiver_status(),
            "crosscheck": cross_source_term(aircraft) | {"agreement": _xs_agreement(aircraft)},
            "counts": {
                "aircraft": len(aircraft),
                "vessels": len(vessels),
                "degraded": degraded,
                "spoof": len({e["icao"] for e in spoof}),
                "spoof_events": len(spoof),
                "hexes": len(hexes),
                "alerts": len(alerts),
                "p1": p1,
                "p2": sum(1 for a in alerts if a["priority"] == "P2"),
                "p3": sum(1 for a in alerts if a["priority"] == "P3"),
            },
        }

    @app.get("/api/hexes")
    def api_hexes() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            rows = latest_hexes(conn)
        finally:
            conn.close()
        return {"type": "FeatureCollection", "features": [_hex_feature(r) for r in rows]}

    @app.get("/api/aircraft")
    def api_aircraft() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            rows = latest_observations(conn)
        finally:
            conn.close()
        home = settings.home
        features = []
        for ac in rows:
            if ac.get("lat") is None or ac.get("lon") is None:
                continue
            props = enrich_aircraft(dict(ac))
            props["mgrs"] = to_mgrs(ac["lat"], ac["lon"], 4)
            props["range_km"] = round(haversine_m(home.lat, home.lon, ac["lat"], ac["lon"]) / 1000.0, 1)
            props["bearing"] = round(bearing_deg(home.lat, home.lon, ac["lat"], ac["lon"]), 1)
            features.append(
                {
                    "type": "Feature",
                    "properties": props,
                    "geometry": {"type": "Point", "coordinates": [ac["lon"], ac["lat"]]},
                }
            )
        return {"type": "FeatureCollection", "features": features}

    @app.get("/api/alerts")
    def api_alerts() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            alerts = build_alerts(
                latest_hexes(conn), latest_observations(conn), settings, recent_spoof_events(conn, settings)
            )
        finally:
            conn.close()
        return {"alerts": alerts}

    @app.get("/api/crosscheck")
    def api_crosscheck(limit: int = Query(default=24, ge=1, le=500)) -> dict[str, Any]:
        """Recent cross-source validation runs (adsb.fi vs adsb.lol)."""
        from storningsverket.adsb.crosscheck import cross_source_term

        conn = connect(settings.db_path)
        try:
            runs = [dict(r) for r in conn.execute("SELECT * FROM crosscheck_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]
            aircraft = latest_observations(conn)
            today = conn.execute(
                "SELECT COUNT(*) FROM crosscheck_runs WHERE substr(ts,1,10) = substr(?,1,10)", (runs[0]["ts"] if runs else "",)
            ).fetchone()[0]
        finally:
            conn.close()
        return {
            "enabled": bool(settings.crosscheck.enabled),
            "max_per_day": settings.crosscheck.max_per_day,
            "runs_today": today,
            "latest_snapshot": cross_source_term(aircraft),
            "runs": runs,
        }

    @app.get("/api/baseline")
    def api_baseline(key: str = Query(default=""), kind: str = Query(default="icao")) -> dict[str, Any]:
        """Learned NIC baseline: totals, or one ICAO hex / type designator."""
        import json as _json

        from storningsverket.adsb.baseline import baseline_stats

        f = settings.flagging
        conn = connect(settings.db_path)
        try:
            out: dict[str, Any] = {
                "enabled": bool(f.baseline),
                "fixed_threshold": f.nic_threshold,
                "stats": baseline_stats(conn, min_icao=f.baseline_min_icao, min_type=f.baseline_min_type),
            }
            if key:
                k = key.lower() if kind == "icao" else key.upper()
                row = conn.execute("SELECT * FROM nic_baseline WHERE kind = ? AND key = ?", (kind, k)).fetchone()
                if row:
                    d = dict(row)
                    d["hist"] = _json.loads(d["hist"])
                    minimum = f.baseline_min_icao if kind == "icao" else f.baseline_min_type
                    d["mature"] = d["n"] >= minimum
                    out["entry"] = d
                else:
                    out["entry"] = None
        finally:
            conn.close()
        return out

    @app.get("/api/spoofing")
    def api_spoofing(minutes: float = Query(default=0.0, ge=0.0, le=1440.0)) -> dict[str, Any]:
        """Spoofing events as GeoJSON: points at the reported position, plus jump lines."""
        from storningsverket.spoof.detect import SPOOF_LABELS, summarize

        conn = connect(settings.db_path)
        try:
            events = recent_spoof_events(conn, settings, minutes=minutes or None)
        finally:
            conn.close()
        return spoof_geojson(events, settings) | {"summary": summarize(events), "labels": SPOOF_LABELS}

    @app.get("/api/rings")
    def api_rings(radius_km: float = Query(default=50.0, ge=0.5, le=500.0)) -> dict[str, Any]:
        home = settings.home
        presets = []
        for km in settings.zoom_presets_km:
            presets.append(
                {
                    "type": "Feature",
                    "properties": {"radius_km": km, "kind": "preset"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [ring_polygon(home.lat, home.lon, km * 1000.0)],
                    },
                }
            )
        return {
            "home": {"name": home.name, "lat": home.lat, "lon": home.lon, "mgrs": to_mgrs(home.lat, home.lon, 4)},
            "active_km": radius_km,
            "type": "FeatureCollection",
            "features": presets,
        }

    @app.post("/api/ingest")
    def api_ingest() -> JSONResponse:
        if not app.state.ingest_lock.acquire(blocking=False):
            return JSONResponse({"ok": False, "error": "ingest already running"}, status_code=409)
        try:
            result = ingest_once(settings)
            app.state.last_ingest_error = None
            return JSONResponse(
                {
                    "ok": True,
                    "source": result["source"],
                    "n_aircraft": result["n_aircraft"],
                    "n_degraded": result["n_degraded"],
                    "n_excluded": result["n_excluded"],
                    "n_hexes": len(result["hexes"]),
                    "tried": (result.get("meta") or {}).get("tried"),
                }
            )
        except Exception as exc:  # noqa: BLE001
            app.state.last_ingest_error = str(exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=502)
        finally:
            app.state.ingest_lock.release()


    @app.get("/api/vessels")
    def api_vessels() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            rows = latest_vessels(conn)
        finally:
            conn.close()
        home = settings.home
        features = []
        for vs in rows:
            if vs.get("lat") is None or vs.get("lon") is None:
                continue
            props = enrich_vessel(dict(vs))
            props["mgrs"] = to_mgrs(vs["lat"], vs["lon"], 4)
            props["range_km"] = round(haversine_m(home.lat, home.lon, vs["lat"], vs["lon"]) / 1000.0, 1)
            props["bearing"] = round(bearing_deg(home.lat, home.lon, vs["lat"], vs["lon"]), 1)
            features.append(
                {
                    "type": "Feature",
                    "properties": props,
                    "geometry": {"type": "Point", "coordinates": [vs["lon"], vs["lat"]]},
                }
            )
        return {"type": "FeatureCollection", "features": features}

    @app.post("/api/ingest-ais")
    def api_ingest_ais() -> JSONResponse:
        from storningsverket.ais.ingest import ingest_ais_once

        try:
            result = ingest_ais_once(settings)
            app.state.last_ais_error = None
            return JSONResponse({"ok": result["ok"], **{k: result[k] for k in result if k != "ok"}})
        except Exception as exc:  # noqa: BLE001
            app.state.last_ais_error = str(exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=502)


    @app.get("/api/bands")
    def api_bands() -> dict[str, Any]:
        from storningsverket.infer.from_db import counts_from_rows

        conn = connect(settings.db_path)
        try:
            aircraft = latest_observations(conn)
            vessels = latest_vessels(conn)
        finally:
            conn.close()
        result = counts_from_rows(aircraft, vessels)
        result["n_aircraft"] = len(aircraft)
        result["n_vessels"] = len(vessels)
        return result


    @app.get("/api/trends")
    def api_trends(hours: float = Query(default=24.0, ge=1.0, le=168.0)) -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            series = hex_trends(conn, hours=hours)
            runs = ingest_history(conn, limit=96)
        finally:
            conn.close()
        return {"hours": hours, "hex_series": series, "ingest_runs": runs}


    @app.get("/api/notams")
    def api_notams() -> dict[str, Any]:
        from storningsverket.notam.correlate import correlate

        conn = connect(settings.db_path)
        try:
            notams = list_notams(conn)
            hexes = latest_hexes(conn)
        finally:
            conn.close()
        return {"notams": notams, "correlations": correlate(notams, hexes)}


    @app.get("/api/ew")
    def api_ew() -> dict[str, Any]:
        from storningsverket.infer.ew import classify_ew

        conn = connect(settings.db_path)
        try:
            aircraft = latest_observations(conn)
        finally:
            conn.close()
        return classify_ew(aircraft)


    @app.get("/api/quiet")
    def api_quiet() -> dict[str, Any]:
        from storningsverket.infer.quiet import load_hex_history, quiet_status

        conn = connect(settings.db_path)
        try:
            history = load_hex_history(conn, hours=168.0)
        finally:
            conn.close()
        return quiet_status(history)


    @app.get("/api/export.geojson")
    def api_export_geojson() -> dict[str, Any]:
        from storningsverket.export import build_geojson

        conn = connect(settings.db_path)
        try:
            return build_geojson(
                hexes=latest_hexes(conn),
                aircraft=latest_observations(conn),
                vessels=latest_vessels(conn),
                localizations=latest_localizations(conn),
                notams=list_notams(conn),
                hex_feature=_hex_feature,
            )
        finally:
            conn.close()

    @app.get("/api/export.kml")
    def api_export_kml() -> Response:
        from storningsverket.export import build_geojson, geojson_to_kml

        conn = connect(settings.db_path)
        try:
            fc = build_geojson(
                hexes=latest_hexes(conn),
                aircraft=latest_observations(conn),
                vessels=latest_vessels(conn),
                localizations=latest_localizations(conn),
                notams=list_notams(conn),
                hex_feature=_hex_feature,
            )
        finally:
            conn.close()
        body = geojson_to_kml(fc, name="Storningsverket")
        return Response(content=body, media_type="application/vnd.google-earth.kml+xml")


    @app.get("/api/confidence")
    def api_confidence() -> dict[str, Any]:
        from storningsverket.adsb.crosscheck import cross_source_term
        from storningsverket.infer.confidence import score_confidence
        from storningsverket.infer.ew import classify_ew
        from storningsverket.infer.quiet import load_hex_history, quiet_status
        from storningsverket.notam.correlate import correlate

        conn = connect(settings.db_path)
        try:
            aircraft = latest_observations(conn)
            hexes = latest_hexes(conn)
            locs = latest_localizations(conn)
            notams = list_notams(conn)
            history = load_hex_history(conn, hours=168.0)
        finally:
            conn.close()
        horizon = next((x for x in locs if "horizon" in str(x.get("method") or "")), None)
        nls = next((x for x in locs if "nls" in str(x.get("method") or "")), None)
        quiet = quiet_status(history)
        ew = classify_ew(aircraft)
        hits = correlate(notams, hexes)
        result = score_confidence(
            n_degraded=sum(1 for a in aircraft if a.get("degraded")),
            n_red_hex=sum(1 for h in hexes if h.get("band") == "red"),
            n_yellow_hex=sum(1 for h in hexes if h.get("band") == "yellow"),
            horizon=horizon,
            nls=nls,
            n_notam_hits=len(hits),
            ew_confidence=float(ew.get("confidence") or 0.0),
            quiet_24h=bool(quiet.get("quiet_24h")),
            hours_since_alert=quiet.get("hours_since_alert"),
            cross_source=cross_source_term(aircraft),
        )
        result["ew_label"] = ew.get("label")
        result["quiet"] = quiet
        return result

    register_gnss_routes(app, settings)


    @app.get("/api/playback/range")
    def api_playback_range(hours: float = Query(default=24.0, ge=0.25, le=720.0)) -> dict[str, Any]:
        """Snapshot timestamps available for playback, newest window of ``hours``."""
        from storningsverket.db import latest_observation_ts, snapshot_times
        from storningsverket.spoof.run import iso_minus

        conn = connect(settings.db_path)
        try:
            end = latest_observation_ts(conn)
            frames = snapshot_times(conn, since=iso_minus(end, hours * 60.0)) if end else []
        finally:
            conn.close()
        return {
            "hours": hours,
            "start": frames[0] if frames else None,
            "end": frames[-1] if frames else None,
            "n_frames": len(frames),
            "frames": frames,
        }

    @app.get("/api/playback/frame")
    def api_playback_frame(ts: str = Query(..., min_length=10)) -> dict[str, Any]:
        """Everything the C2 map needs for one historical moment, from SQLite."""
        from storningsverket.db import hexes_at, observations_at, vessels_at

        conn = connect(settings.db_path)
        try:
            snap, aircraft = observations_at(conn, ts)
            hexes = hexes_at(conn, snap or ts)
            vessels = vessels_at(conn, snap or ts)
            spoof = recent_spoof_events(conn, settings, at_ts=snap or ts)
        finally:
            conn.close()
        alerts = build_alerts(hexes, aircraft, settings, spoof)

        def pts(rows: list[dict[str, Any]], enrich: Any) -> dict[str, Any]:
            return {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": enrich(dict(r)), "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}}
                    for r in rows
                    if r.get("lat") is not None and r.get("lon") is not None
                ],
            }

        return {
            "requested": ts,
            "ts": snap,
            "aircraft": pts(aircraft, enrich_aircraft),
            "vessels": pts(vessels, enrich_vessel),
            "hexes": {"type": "FeatureCollection", "features": [_hex_feature(r) for r in hexes]},
            "spoofing": spoof_geojson(spoof, settings),
            "alerts": alerts,
            "counts": {
                "aircraft": len(aircraft),
                "vessels": len(vessels),
                "degraded": sum(1 for a in aircraft if a.get("degraded")),
                "spoof": len({e["icao"] for e in spoof}),
                "alerts": len(alerts),
                "p1": sum(1 for a in alerts if a["priority"] == "P1"),
                "p2": sum(1 for a in alerts if a["priority"] == "P2"),
                "p3": sum(1 for a in alerts if a["priority"] == "P3"),
            },
        }

    @app.get("/api/reports")
    def api_reports() -> dict[str, Any]:
        from storningsverket.report import list_reports

        return {"reports": list_reports(settings)}

    @app.post("/api/reports/{day}")
    def api_report_write(day: str) -> JSONResponse:
        from storningsverket.report import write_daily_report

        try:
            meta = write_daily_report(settings, day)
        except ValueError:
            return JSONResponse({"error": "ogiltigt datum, använd ÅÅÅÅ-MM-DD"}, status_code=400)
        meta.pop("dir", None)
        return JSONResponse(meta)

    @app.get("/api/reports/{day}")
    def api_report_get(day: str) -> JSONResponse:
        import json as _json
        from datetime import date as _date

        from storningsverket.report import report_dir

        try:
            _date.fromisoformat(day)
        except ValueError:
            return JSONResponse({"error": "ogiltigt datum"}, status_code=400)
        path = report_dir(settings) / day / f"rapport-{day}.json"
        if not path.is_file():
            return JSONResponse({"error": "ingen rapport för dagen"}, status_code=404)
        return JSONResponse(_json.loads(path.read_text(encoding="utf-8")))

    @app.get("/api/reports/{day}/{name}")
    def api_report_file(day: str, name: str) -> Response:
        from datetime import date as _date

        from storningsverket.report import report_dir

        try:
            _date.fromisoformat(day)
        except ValueError:
            return JSONResponse({"error": "ogiltigt datum"}, status_code=400)
        allowed = {
            f"stv-{day}.geojson": "application/geo+json",
            f"stv-{day}.csv": "text/csv; charset=utf-8",
            f"sammanfattning-{day}.txt": "text/plain; charset=utf-8",
            f"bluesky-{day}.txt": "text/plain; charset=utf-8",
            f"rapport-{day}.json": "application/json",
        }
        if name not in allowed:
            return JSONResponse({"error": "okänd fil"}, status_code=404)
        path = report_dir(settings) / day / name
        if not path.is_file():
            return JSONResponse({"error": "saknas"}, status_code=404)
        return FileResponse(path, media_type=allowed[name], filename=name)

    @app.get("/api/heatmap")
    def api_heatmap(at: str = Query(default="")) -> dict[str, Any]:
        """Latest jammer probability heatmap as GeoJSON cells (props p, rel, hpd)."""
        from storningsverket.db import latest_heatmap
        from storningsverket.localize.heatmap import heatmap_geojson

        conn = connect(settings.db_path)
        try:
            hm = latest_heatmap(conn, at_ts=at or None)
        finally:
            conn.close()
        out = heatmap_geojson(hm)
        if hm:
            out["meta"]["ts"] = hm.get("ts")
        return out

    @app.get("/api/localizations")
    def api_localizations() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            rows = latest_localizations(conn)
        finally:
            conn.close()
        return {"localizations": rows}

    @app.post("/api/localize")
    def api_localize() -> JSONResponse:
        import json
        from storningsverket.db import insert_localization, latest_observations, session
        from storningsverket.localize import localize_observations

        from storningsverket.db import insert_heatmap

        with session(settings.db_path) as conn:
            rows = latest_observations(conn, limit=20000)
            result = localize_observations(rows, settings, heatmap=True)
            if result.get("heatmap"):
                insert_heatmap(conn, result["heatmap"], ts=rows[0]["ts"] if rows else None)
                result["heatmap"] = {k: v for k, v in result["heatmap"].items() if k != "cells"}
            for key in ("horizon", "nls"):
                block = result.get(key)
                if not block:
                    continue
                insert_localization(
                    conn,
                    method=str(block.get("method") or key),
                    lat=block.get("lat"),
                    lon=block.get("lon"),
                    rms_km=block.get("rms_km") or block.get("cost"),
                    n_samples=int(block.get("n_samples") or 0),
                    detail=json.dumps(block),
                )
        return JSONResponse(result)

    static_dir = _static_dir()

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    return app
