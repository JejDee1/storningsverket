from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import session, upsert_hex_stats


def test_trends_endpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.adsb.poll_seconds = 3600
    now = datetime.now(timezone.utc)
    rows = []
    for i in range(4):
        ts = (now - timedelta(hours=3 - i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows.append(
            {
                "h3_cell": "testcell",
                "bucket_start": ts,
                "bucket_seconds": 900,
                "resolution": 5,
                "n_good": 20,
                "n_bad": 3 if i > 1 else 0,
                "n_unknown": 1,
                "pct_bad": 10.0 if i > 1 else 0.0,
                "band": "red" if i > 1 else "green",
            }
        )
    with session(settings.db_path) as conn:
        upsert_hex_stats(conn, rows)
    app = create_app(settings)
    app.router.on_startup.clear()
    client = TestClient(app)
    data = client.get("/api/trends?hours=24").json()
    assert data["hours"] == 24
    assert len(data["hex_series"]) == 4
    assert "pct_bad" in data["hex_series"][0]
