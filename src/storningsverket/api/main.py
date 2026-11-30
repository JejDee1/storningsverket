"""FastAPI app: local dashboard + JSON API. Ingest runs in a background thread."""

from __future__ import annotations

import threading
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from storningsverket.adsb.ingest import ingest_once
from storningsverket.api.gnss_cells import register_gnss_routes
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


def build_alerts(hexes: list[dict[str, Any]], aircraft: list[dict[str, Any]], settings: Settings) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    home = settings.home
    for hx in hexes:
        if hx["band"] == "red":
            priority = "P1"
        elif hx["band"] == "yellow":
            priority = "P2"
        else:
            continue
        boundary = h3_boundary_lonlat(hx["h3_cell"])
        if not boundary:
            continue
        # approximate cell centre
        lat = sum(p[1] for p in boundary[:-1]) / max(1, len(boundary) - 1)
        lon = sum(p[0] for p in boundary[:-1]) / max(1, len(boundary) - 1)
        alerts.append(
            {
                "id": f"hex-{hx['h3_cell']}-{hx['bucket_start']}",
                "priority": priority,
                "kind": "hex",
                "title": f"GNSS-degradering {hx['band'].upper()} i H3 {hx['h3_cell'][:8]}…",
                "detail": (
                    f"{hx['n_bad']} av {hx['n_good'] + hx['n_bad']} luftfartyg med låg integritet "
                    f"({hx['pct_bad']:.1f} % efter GPSJAM-formel)."
                ),
                "lat": lat,
                "lon": lon,
                "h3_cell": hx["h3_cell"],
                "pct_bad": hx["pct_bad"],
                "band": hx["band"],
                "range_km": round(haversine_m(home.lat, home.lon, lat, lon) / 1000.0, 1),
                "bearing": round(bearing_deg(home.lat, home.lon, lat, lon), 1),
                "mgrs": to_mgrs(lat, lon, 4),
            }
        )
    # Individual degraded aircraft as P3 unless already inside a P1/P2 hex we list
    for ac in aircraft:
        if not ac.get("degraded") or ac.get("lat") is None:
            continue
        alerts.append(
            {
                "id": f"ac-{ac['icao']}-{ac['ts']}",
                "priority": "P3",
                "kind": "aircraft",
                "title": f"{(ac.get('flight') or ac['icao']).strip()} NIC={ac.get('nic')} NACp={ac.get('nac_p')}",
                "detail": "Rapporterar låg navigationsintegritet/noggrannhet.",
                "lat": ac["lat"],
                "lon": ac["lon"],
                "icao": ac["icao"],
                "flight": ac.get("flight"),
                "nic": ac.get("nic"),
                "nac_p": ac.get("nac_p"),
                "range_km": round(haversine_m(home.lat, home.lon, ac["lat"], ac["lon"]) / 1000.0, 1),
                "bearing": round(bearing_deg(home.lat, home.lon, ac["lat"], ac["lon"]), 1),
                "mgrs": to_mgrs(ac["lat"], ac["lon"], 4),
            }
        )
    order = {"P1": 0, "P2": 1, "P3": 2}
    alerts.sort(key=lambda a: (order.get(a["priority"], 9), a.get("range_km") or 0))
    return alerts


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


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    app = FastAPI(title="Störningsverket", version="0.1.0")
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

        thread = threading.Thread(target=runner, name="stv-adsb-ingest", daemon=True)
        app.state.ingest_thread = thread
        thread.start()
        if settings.ais.enabled:
            def ais_runner() -> None:
                from storningsverket.ais.ingest import ingest_ais_once

                interval = max(30, int(settings.ais.poll_seconds))
                try:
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
            ais_thread = threading.Thread(target=ais_runner, name="stv-ais-ingest", daemon=True)
            app.state.ais_thread = ais_thread
            ais_thread.start()

    @app.on_event("shutdown")
    def _shutdown() -> None:
        stop_event.set()

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "storningsverket"}

    @app.get("/api/config")
    def api_config() -> dict[str, Any]:
        return settings.public_dict()

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        conn = connect(settings.db_path)
        try:
            run = latest_run(conn)
            hexes = latest_hexes(conn)
            aircraft = latest_observations(conn)
            ais_run = latest_ais_run(conn)
            vessels = latest_vessels(conn)
        finally:
            conn.close()
        degraded = sum(1 for a in aircraft if a.get("degraded"))
        alerts = build_alerts(hexes, aircraft, settings)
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
            },
            "counts": {
                "aircraft": len(aircraft),
                "vessels": len(vessels),
                "degraded": degraded,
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
            props = dict(ac)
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
            alerts = build_alerts(latest_hexes(conn), latest_observations(conn), settings)
        finally:
            conn.close()
        return {"alerts": alerts}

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
            props = dict(vs)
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
        )
        result["ew_label"] = ew.get("label")
        result["quiet"] = quiet
        return result

    register_gnss_routes(app, settings)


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

        with session(settings.db_path) as conn:
            rows = latest_observations(conn, limit=20000)
            result = localize_observations(rows, settings)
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
