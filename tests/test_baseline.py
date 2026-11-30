"""Learned NIC baseline per ICAO hex and per aircraft type."""

from fastapi.testclient import TestClient

from storningsverket.adsb.baseline import floor_from_hist, load_baselines, lookup, update_baselines
from storningsverket.adsb.flag import flag_observation
from storningsverket.adsb.ingest import process_payload
from storningsverket.api.main import create_app
from storningsverket.config import FlaggingConfig, load_settings
from storningsverket.db import connect, session


def _obs(icao, nic, typ="B738", cell=None):
    return {"icao": icao, "nic": nic, "ac_type": typ, "excluded_reason": None, "h3_cell": cell, "lat": 57.7, "lon": 12.4}


def test_floor_is_25th_percentile():
    hist = [0] * 12
    hist[6] = 30
    assert floor_from_hist(hist) == 6
    hist[8] = 100
    assert floor_from_hist(hist) == 8  # 30 of 130 at NIC 6 < 25 %
    assert floor_from_hist([0] * 12) is None


def test_fixed_threshold_is_fallback_without_baseline():
    cfg = FlaggingConfig()
    out = flag_observation({"icao": "abc", "lat": 1.0, "lon": 1.0, "nic": 6, "nac_p": 9}, cfg)
    assert out["degraded"] and out["nic_basis"] == "fixed"


def test_always_low_airframe_is_not_flagged_at_its_normal_nic():
    cfg = FlaggingConfig()
    base = ("icao", 6)
    normal = flag_observation({"icao": "abc", "lat": 1.0, "lon": 1.0, "nic": 6, "nac_p": 9}, cfg, base)
    assert not normal["degraded"] and normal["nic_basis"] == "icao" and normal["nic_floor"] == 6
    drop = flag_observation({"icao": "abc", "lat": 1.0, "lon": 1.0, "nic": 4, "nac_p": 9}, cfg, base)
    assert drop["degraded"]


def test_good_airframe_still_uses_fixed_threshold_as_cap():
    cfg = FlaggingConfig()
    out = flag_observation({"icao": "abc", "lat": 1.0, "lon": 1.0, "nic": 6, "nac_p": 9}, cfg, ("type", 8))
    assert out["degraded"]  # min(7, 8) = 7


def test_learning_skips_hot_cells_and_icao_beats_type(tmp_path):
    conn = connect(tmp_path / "b.sqlite")
    rows = [_obs("aaa111", 6) for _ in range(25)] + [_obs("bbb222", 8, typ="B738") for _ in range(60)]
    rows += [_obs("ccc333", 0, cell="hot") for _ in range(100)]
    update_baselines(conn, rows, skip_cells={"hot"}, ts="2026-11-30T12:00:00Z")
    conn.commit()
    b = load_baselines(conn, min_icao=20, min_type=50)
    assert b["icao"]["aaa111"] == 6
    assert "ccc333" not in b["icao"]
    assert lookup(b, {"icao": "aaa111", "ac_type": "B738"}) == ("icao", 6)
    # unknown icao but known type → type baseline
    assert lookup(b, {"icao": "zzz999", "ac_type": "b738"})[0] == "type"
    # immature icao baseline is ignored
    assert lookup(load_baselines(conn, min_icao=30, min_type=500), {"icao": "aaa111"}) is None


def test_process_payload_uses_baselines(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    payload = {"now": 1764504000000, "ac": [{"hex": "aaa111", "t": "B738", "lat": 57.7, "lon": 12.4, "nic": 6, "nac_p": 9, "type": "adsb_icao"}]}
    fixed = process_payload(payload, settings, "t")
    assert fixed["n_degraded"] == 1
    learned = process_payload(payload, settings, "t", {"icao": {"aaa111": 6}, "type": {}})
    assert learned["n_degraded"] == 0
    assert learned["observations"][0]["nic_basis"] == "icao"
    with session(settings.db_path) as conn:
        update_baselines(conn, [_obs("aaa111", 6) for _ in range(30)], ts="t")
    app = create_app(settings)
    app.router.on_startup.clear()
    data = TestClient(app).get("/api/baseline?key=AAA111").json()
    assert data["entry"]["floor"] == 6 and data["entry"]["mature"] is True
    assert data["stats"]["icao"]["mature"] == 1


def test_sparse_or_jammed_cells_do_not_teach_baseline(tmp_path, monkeypatch):
    """Regression: a lone NIC-0 aircraft in a sparse cell must stay flagged over time."""
    monkeypatch.chdir(tmp_path)
    from storningsverket.adsb.ingest import ingest_once
    import json as _json

    settings = load_settings()
    feed = tmp_path / "aircraft.json"
    settings.adsb.readsb_url = str(feed)
    settings.crosscheck.enabled = False
    settings.notifications.enabled = False
    for k in range(30):
        feed.write_text(_json.dumps({"now": 1764504000 + 60 * k, "ac": [
            {"hex": "jam001", "t": "B738", "lat": 57.0, "lon": 11.0, "nic": 0, "nac_p": 3, "type": "adsb_icao"},
        ]}))
        res = ingest_once(settings)
    assert res["n_degraded"] == 1
    conn = connect(settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM nic_baseline").fetchone()[0] == 0
