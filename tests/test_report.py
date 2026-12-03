"""Open daily report: GeoJSON, CSV, Swedish summary, Bluesky text <= 300 chars."""

import csv
import io
import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_heatmap, insert_observations, insert_spoof_events, session, upsert_hex_stats
from storningsverket.geo import cell_to_h3
from storningsverket.report import (
    BLUESKY_LIMIT,
    bluesky_text,
    collect_day,
    ensure_yesterday,
    list_reports,
    write_daily_report,
)

DAY = "2026-11-29"


def _seed(settings):
    cell = cell_to_h3(57.40, 11.90, 5)
    obs = []
    for i, (icao, deg) in enumerate([("a1", 1), ("a2", 1), ("a3", 0)]):
        obs.append({
            "ts": f"{DAY}T10:0{i}:00Z", "icao": icao, "source": "t", "msg_type": "adsb_icao", "flight": icao.upper(),
            "lat": 57.4, "lon": 11.9, "alt_baro": 30000, "nic": 2 if deg else 8, "nac_p": 9, "sil": 3, "rc": None,
            "gps_ok_before": None, "degraded": deg, "low_nic": deg, "low_nacp": 0, "integrity_unknown": 0,
            "excluded_reason": None, "h3_cell": cell,
        })
    with session(settings.db_path) as conn:
        insert_observations(conn, obs)
        upsert_hex_stats(conn, [
            {"h3_cell": cell, "bucket_start": f"{DAY}T10:00:00Z", "bucket_seconds": 900, "resolution": 5,
             "n_good": 1, "n_bad": 2, "n_unknown": 0, "pct_bad": 33.3, "band": "red"},
            {"h3_cell": cell, "bucket_start": f"{DAY}T10:15:00Z", "bucket_seconds": 900, "resolution": 5,
             "n_good": 5, "n_bad": 1, "n_unknown": 0, "pct_bad": 4.0, "band": "yellow"},
            {"h3_cell": cell, "bucket_start": "2026-11-30T01:00:00Z", "bucket_seconds": 900, "resolution": 5,
             "n_good": 0, "n_bad": 9, "n_unknown": 0, "pct_bad": 80.0, "band": "red"},  # next day, excluded
        ])
        insert_spoof_events(conn, [{
            "ts": f"{DAY}T11:00:00Z", "icao": "b1", "flight": "SAS9", "kind": "jump", "priority": "P2",
            "lat": 57.9, "lon": 11.5, "prev_lat": 57.5, "prev_lon": 11.5, "nic": 8, "value": 44.0, "detail": "Hopp 44 km",
        }])
        insert_heatmap(conn, {"method": "nls_liu_inspired", "area_50_km2": 900.0, "area_90_km2": 4200.0,
                              "peak": {"lat": 57.45, "lon": 11.95}}, ts=f"{DAY}T12:00:00Z")


def test_collect_and_write_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    _seed(s)
    with session(s.db_path) as conn:
        rep = collect_day(conn, s, DAY)
    assert rep["n_red_cells"] == 1 and rep["n_yellow_cells"] == 0
    assert rep["hexes"][0]["max_pct_bad"] == 33.3 and rep["hexes"][0]["n_red"] == 1 and rep["hexes"][0]["n_yellow"] == 1
    assert rep["n_degraded_aircraft"] == 2 and rep["n_spoof_events"] == 1
    meta = write_daily_report(s, DAY)
    out = s.resolved_data_dir / "reports" / DAY
    gj = json.loads((out / f"stv-{DAY}.geojson").read_text(encoding="utf-8"))
    types = sorted(f["properties"]["typ"] for f in gj["features"])
    assert types == ["spoofing", "störkälla_trolig", "störning"]
    rows = list(csv.DictReader(io.StringIO((out / f"stv-{DAY}.csv").read_text(encoding="utf-8"))))
    assert {r["typ"] for r in rows} == {"störning", "spoofing"}
    summary = (out / f"sammanfattning-{DAY}.txt").read_text(encoding="utf-8")
    assert "röda" in summary and "Spoofing-indikationer" in summary and "Trolig störkälla" in summary
    post = (out / f"bluesky-{DAY}.txt").read_text(encoding="utf-8")
    assert len(post) <= BLUESKY_LIMIT and meta["bluesky_chars"] == len(post)
    assert "#GNSS" in post and "Fotskäl" in post
    assert [x["day"] for x in list_reports(s)] == [DAY] and list_reports(s)[0]["level"] == "P1"
    assert (out / f"rapport-{DAY}.txt").is_file() and (out / f"rapport-{DAY}.pdf").is_file()
    assert (out / f"rapport-{DAY}.pdf").stat().st_size > 200
    assert "21:00" in (out / f"rapport-{DAY}.txt").read_text(encoding="utf-8") or "Fönster" in (out / f"rapport-{DAY}.txt").read_text(encoding="utf-8")


def test_bluesky_text_never_exceeds_limit():
    rep = {
        "day": DAY, "home": {"name": "X" * 400, "lat": 0, "lon": 0}, "n_snapshots": 5, "n_red_cells": 99,
        "n_yellow_cells": 99, "n_degraded_aircraft": 999,
        "hexes": [{"range_km": 12.0, "bearing": 90.0, "max_pct_bad": 50.0}], "n_spoof_events": 3, "n_spoof_aircraft": 2,
    }
    text = bluesky_text(rep)
    assert len(text) <= BLUESKY_LIMIT and text.endswith("…")
    empty = bluesky_text({"day": DAY, "home": {"name": "Fotskal"}, "n_snapshots": 0})
    assert "ingen data" in empty


def test_empty_day_and_auto_yesterday(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    meta = write_daily_report(s, "2026-01-01")
    assert "Ingen ADS-B-data" in meta["summary"]
    now = datetime(2026, 11, 30, 0, 30, tzinfo=timezone.utc)
    first = ensure_yesterday(s, now)
    assert first and first["day"] == DAY
    assert ensure_yesterday(s, now) is None


def test_report_api(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    _seed(s)
    app = create_app(s)
    app.router.on_startup.clear()
    c = TestClient(app)
    assert c.post("/api/reports/inte-ett-datum").status_code == 400
    assert c.get(f"/api/reports/{DAY}").status_code == 404
    meta = c.post(f"/api/reports/{DAY}").json()
    assert meta["n_red_cells"] == 1 and "dir" not in meta
    assert c.get("/api/reports").json()["reports"][0]["day"] == DAY
    assert c.get(f"/api/reports/{DAY}/stv-{DAY}.csv").text.startswith("typ,")
    assert c.get(f"/api/reports/{DAY}/..%2F..%2Fstv.sqlite").status_code == 404
