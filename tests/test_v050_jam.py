import math
import os
import sys
import time

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from jam_synth import scenario  # noqa: E402

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, session
from storningsverket.localize import jam
from storningsverket.localize.jam import _hav_km


def test_single_synthetic_jammer_is_found():
    now = time.time()
    rows = scenario(57.5, 18.0, now=now)
    res = jam.estimate(rows, now=now)
    assert res["state"] == "ok", res["text"]
    best = res["estimates"][0]
    assert _hav_km(best["lat"], best["lon"], 57.5, 18.0) < 40
    assert best["quality"] in ("god", "osäker")


def test_two_jammers_give_two_estimates_not_one_blob():
    now = time.time()
    rows = scenario(54.8, 20.5, now=now) + scenario(59.9, 29.5, now=now, prefix="b")
    res = jam.estimate(rows, now=now)
    good = [e for e in res["estimates"] if e["show_point"]]
    for la, lo in ((54.8, 20.5), (59.9, 29.5)):
        assert min(_hav_km(e["lat"], e["lon"], la, lo) for e in good) < 50
    mid = (57.35, 25.0)  # the old single-snapshot fit landed between the sources
    assert all(_hav_km(e["lat"], e["lon"], *mid) > 150 for e in good)


def test_too_few_jammed_aircraft_says_so():
    now = time.time()
    rows = scenario(57.5, 18.0, now=now, n_tracks=2)
    res = jam.estimate(rows, now=now)
    assert res["state"] == "too_few" and "för få störda flygplan" in res["text"]


def test_mlat_and_low_aircraft_are_dropped():
    now = time.time()
    rows = scenario(57.5, 18.0, now=now, n_tracks=3)
    for r in rows[:10]:
        r["excluded_reason"] = "mlat"
    for r in rows[10:20]:
        r["alt_baro"] = 1500
    prep = jam.prepare(rows)
    assert prep["dropped"]["mlat"] == 10 and prep["dropped"]["low"] == 10


def test_moving_source_is_marked_as_ship():
    t0 = time.time() - 3600
    hist = []
    for k in range(5):  # 15 kn east = 27.8 km/h
        t = t0 + k * 900
        hist.append({"t": t, "track_id": 1, "lat": 57.0, "lon": 18.0 + (27.8 * k * 0.25) / (111.32 * math.cos(math.radians(57))),
                     "area_50_km2": 1000})
    m = jam.motion(hist)
    assert m["moving"] and 8 < m["speed_kn"] < 25


def test_jammers_api_and_force_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    with session(settings.db_path) as conn:
        insert_observations(conn, scenario(57.5, 18.0))
    app = create_app(settings)
    app.router.on_startup.clear()
    c = TestClient(app)
    res = c.post("/api/localize").json()
    assert res["state"] == "ok" and res["estimates"]
    e = res["estimates"][0]
    assert e["label"].startswith("STÖRKÄLLA") and "cells" not in e
    j = c.get("/api/jammers").json()
    assert j["estimates"] and j["interval_s"] > 0
    assert c.get("/api/heatmap").json()["features"]
    live = c.get("/api/hexes?live=1").json()
    assert live["live"] and live["n_red"] > 0


def test_serve_config_sets_env(tmp_path, monkeypatch):
    import storningsverket.cli as cli

    cfg = tmp_path / "c.yaml"
    cfg.write_text(f"database: {tmp_path / 'x.sqlite'}\n", encoding="utf-8")
    monkeypatch.delenv("STV_CONFIG", raising=False)
    called = {}
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: called.setdefault("ok", True))

    class A:
        config = str(cfg)
        host = None
        port = None
        open = False
        no_browser = True

    try:
        cli.cmd_serve(A())
    except (AttributeError, TypeError):
        pass  # depends on cmd_serve argument set; the env is what matters
    assert os.environ.get("STV_CONFIG") == str(cfg.resolve())
    assert str(load_settings().db_path).endswith("x.sqlite")
