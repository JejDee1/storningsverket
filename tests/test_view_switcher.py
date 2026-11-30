"""Dashboard view-switcher markup and /api/gnss/cells endpoint."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.adsb.ingest import process_payload
from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, record_run, session, upsert_hex_stats

FIXTURE = Path(__file__).parent / "fixtures" / "adsb_sample.json"


def _app_with_fixture(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.adsb.poll_seconds = 3600
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = process_payload(payload, settings, "fixture")
    # Stamp a recent timestamp so the time window includes the rows.
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for row in result["observations"]:
        row["ts"] = now
    with session(settings.db_path) as conn:
        insert_observations(conn, result["observations"])
        upsert_hex_stats(conn, result["hexes"])
        record_run(
            conn,
            source="fixture",
            n_aircraft=result["n_aircraft"],
            n_degraded=result["n_degraded"],
            n_excluded=result["n_excluded"],
            ok=True,
        )
    app = create_app(settings)
    app.router.on_startup.clear()
    return TestClient(app), result


def test_index_has_view_switcher_and_shortcuts(tmp_path, monkeypatch):
    client, _ = _app_with_fixture(tmp_path, monkeypatch)
    html = client.get("/").text
    assert 'id="view-switch"' in html
    assert 'data-view="c2"' in html
    assert 'data-view="alt"' in html
    assert 'data-view="split"' in html
    assert "C2 / RUTNÄT / DELAD" in html
    assert "Lager: fartyg (AIS)" in html
    assert ">F</td>" in html or ">F<" in html
    js = client.get("/static/app.js").text
    assert "cycleView" in js
    alt = client.get("/static/alt-view.js").text
    assert "Rutnät" in alt or "rutnät" in alt
    assert "L.map" in alt or "leaflet" in alt.lower()


def test_gnss_cells_endpoint(tmp_path, monkeypatch):
    client, result = _app_with_fixture(tmp_path, monkeypatch)
    data = client.get("/api/gnss/cells?window_min=60").json()
    assert data["window_min"] == 60
    assert data["cell_deg"] == 0.5
    assert data["positions"] >= 1
    assert "cells" in data
    # Old window should be empty if we could travel back, but 60 min includes now.
    assert data["positions"] == len(
        [o for o in result["observations"] if o.get("lat") is not None and not o.get("excluded_reason")]
    )
    stale = client.get("/api/gnss/cells?window_min=0.01").json()
    # 0.01 min is 0.6s; timestamp is "now" so it should still be included or
    # nearly so. Just check the endpoint accepts the parameter.
    assert "cells" in stale



def test_help_button_and_modal_content(tmp_path, monkeypatch):
    client, _ = _app_with_fixture(tmp_path, monkeypatch)
    html = client.get("/").text
    assert 'id="help-btn"' in html
    assert 'aria-label="Hjälp"' in html
    assert 'aria-controls="help"' in html
    assert 'id="help-close"' in html
    assert "Så fungerar Störningsverket" in html
    assert "adsb.fi" in html
    assert "Digitraffic" in html
    assert "Kystverket" in html
    assert "sökområde" in html
    assert "Shift+E" in html
    for key in ("1–6", ">7</td>", ">C</td>", ">V</td>", ">F</td>", ">T</td>", ">E</td>", ">I</td>", ">H</td>"):
        assert key in html
    js = client.get("/static/app.js").text
    assert "setHelpOpen" in js
    assert "helpFocusables" in js
