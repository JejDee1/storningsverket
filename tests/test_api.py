import json
from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.adsb.ingest import process_payload
from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, record_run, session, upsert_hex_stats

FIXTURE = Path(__file__).parent / "fixtures" / "adsb_sample.json"


def test_health_and_hex_endpoints(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.adsb.poll_seconds = 3600
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = process_payload(payload, settings, "fixture")
    from storningsverket.db import utcnow_iso

    now = utcnow_iso()  # v0.5.0: aircraft older than 120 s are hidden from the map
    for o in result["observations"]:
        o["ts"] = now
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
    # Prevent the startup thread from hitting the network during this test
    app.router.on_startup.clear()
    client = TestClient(app)
    assert client.get("/api/health").json()["ok"] is True
    cfg = client.get("/api/config").json()
    assert cfg["home"]["lat"] == settings.home.lat
    status = client.get("/api/status").json()
    assert status["feed"]["source"] == "fixture"
    hexes = client.get("/api/hexes").json()
    assert hexes["type"] == "FeatureCollection"
    ac = client.get("/api/aircraft").json()
    assert ac["features"]
    rings = client.get("/api/rings").json()
    assert len(rings["features"]) == 6  # 5/20/50/100/200/500 km
    alerts = client.get("/api/alerts").json()
    assert "alerts" in alerts
    home = client.get("/")
    assert home.status_code == 200
    assert "STÖRNINGSVERKET" in home.text
