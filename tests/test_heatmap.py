"""Jammer probability heatmap from localization cost surfaces."""

import time

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, session
from storningsverket.geo import haversine_m
from storningsverket.localize.heatmap import compute_heatmap, heatmap_geojson
from storningsverket.localize.horizon import schaefer_crossings
from storningsverket.localize.synthetic import make_scenario


def test_heatmap_mass_sums_to_one_and_covers_true_position():
    jam_lat, jam_lon = 57.50, 13.00
    rows = make_scenario(jam_lat=jam_lat, jam_lon=jam_lon, fill_horizon=False, n_tracks=16)
    t0 = time.monotonic()
    hm = compute_heatmap(rows, center_lat=57.7, center_lon=12.4, step_km=10.0)
    elapsed = time.monotonic() - t0
    assert hm is not None
    assert elapsed < 20.0
    total = sum(c["p"] for c in hm["cells"])
    assert 0.98 <= total <= 1.0001
    assert hm["area_50_km2"] <= hm["area_90_km2"]
    # true jammer lies inside the 90 % region (cells are 10 km squares)
    near = min(hm["cells"], key=lambda c: haversine_m(jam_lat, jam_lon, c["lat"], c["lon"]))
    assert haversine_m(jam_lat, jam_lon, near["lat"], near["lon"]) < 10_000
    assert near["hpd"] in (50, 90)
    assert haversine_m(jam_lat, jam_lon, hm["peak"]["lat"], hm["peak"]["lon"]) < 60_000


def test_horizon_only_heatmap_and_none_without_evidence():
    rows = make_scenario(jam_lat=57.5, jam_lon=13.0, fill_horizon=True, n_tracks=8)
    hm = compute_heatmap([], center_lat=57.7, center_lon=12.4, horizon_samples=schaefer_crossings(rows), step_km=20.0)
    assert hm and hm["method"] == "radio_horizon"
    healthy = [dict(r, nic=8) for r in rows]
    assert compute_heatmap(healthy, center_lat=57.7, center_lon=12.4) is None
    fc = heatmap_geojson(hm)
    assert fc["features"][0]["geometry"]["type"] == "Polygon"
    assert fc["meta"]["n_cells"] == len(fc["features"])


def test_localize_endpoint_stores_heatmap(tmp_path, monkeypatch):
    # v0.5.0: POST /api/localize forces the automatic transition-boundary estimator now
    import os
    import sys

    sys.path.insert(0, os.path.dirname(__file__))
    from jam_synth import scenario

    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    with session(settings.db_path) as conn:
        insert_observations(conn, scenario(57.5, 13.0))
    app = create_app(settings)
    app.router.on_startup.clear()
    c = TestClient(app)
    assert c.get("/api/heatmap").json()["features"] == []
    res = c.post("/api/localize").json()
    assert res["state"] == "ok" and res["estimates"]
    fc = c.get("/api/heatmap").json()
    assert fc["features"] and fc["meta"]["ts"] == res["ts"]
    html = c.get("/").text
    assert "Sannolikhetskarta" in html


def test_badly_fitting_horizon_is_left_out():
    jam_lat, jam_lon = 57.50, 13.00
    rows = make_scenario(jam_lat=jam_lat, jam_lon=jam_lon, fill_horizon=False, n_tracks=16)
    far = [dict(r, lat=r["lat"] + 3.0) for r in rows[:5]]  # samples that no horizon circle explains
    hm = compute_heatmap(rows, center_lat=57.7, center_lon=12.4, horizon_samples=far, horizon_max_rms_km=1.0)
    assert hm["method"] == "nls_liu_inspired" and hm["horizon_note"]
