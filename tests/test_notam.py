from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import list_notams, session, upsert_hex_stats, upsert_notams
from storningsverket.notam import correlate, parse_notam_text
from storningsverket.notam.parse import load_notam_file

FIXTURE = Path(__file__).parent / "fixtures" / "notam_sample.txt"


def test_parse_flags_gnss_and_coords():
    items = parse_notam_text(FIXTURE.read_text(encoding="utf-8"), source="fixture")
    assert len(items) == 2
    g = next(i for i in items if i["notam_id"].startswith("A0123"))
    assert g["gnss_related"] is True
    assert abs(g["lat"] - (57 + 42 / 60)) < 1e-6
    assert abs(g["lon"] - (12 + 24 / 60)) < 1e-6
    assert g["radius_nm"] == 25
    assert g["start"] == "2026-11-30T00:00:00Z"
    closed = next(i for i in items if i["notam_id"].startswith("A0124"))
    assert closed["gnss_related"] is False


def test_correlate_same_area(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from storningsverket.geo import cell_to_h3

    settings = load_settings()
    items = load_notam_file(FIXTURE)
    # A cell near Fotskäl / 57.7, 12.4 should match A0123
    cell = cell_to_h3(57.70, 12.40, 5)
    hexes = [
        {
            "h3_cell": cell,
            "band": "red",
            "bucket_start": "2026-11-30T12:00:00Z",
            "n_good": 5,
            "n_bad": 8,
            "pct_bad": 40.0,
        }
    ]
    hits = correlate(items, hexes)
    assert any(h["notam_id"].startswith("A0123") for h in hits)
    assert not any(h["notam_id"].startswith("A0124") for h in hits)

    settings.adsb.poll_seconds = 3600
    with session(settings.db_path) as conn:
        upsert_notams(conn, items)
        upsert_hex_stats(
            conn,
            [
                {
                    "h3_cell": cell,
                    "bucket_start": "2026-11-30T12:00:00Z",
                    "bucket_seconds": 900,
                    "resolution": 5,
                    "n_good": 5,
                    "n_bad": 8,
                    "n_unknown": 0,
                    "pct_bad": 40.0,
                    "band": "red",
                }
            ],
        )
    app = create_app(settings)
    app.router.on_startup.clear()
    client = TestClient(app)
    data = client.get("/api/notams").json()
    assert len(data["notams"]) == 2
    assert data["correlations"]
