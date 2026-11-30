"""Timeline playback of stored snapshots."""

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, insert_spoof_events, session, upsert_hex_stats


def _row(ts, icao, lat, lon, degraded=0, cell=None):
    return {
        "ts": ts, "icao": icao, "source": "t", "msg_type": "adsb_icao", "flight": icao.upper(),
        "lat": lat, "lon": lon, "alt_baro": 30000, "nic": 3 if degraded else 8, "nac_p": 9, "sil": 3,
        "rc": None, "gps_ok_before": None, "degraded": degraded, "low_nic": degraded, "low_nacp": 0,
        "integrity_unknown": 0, "excluded_reason": None, "h3_cell": cell,
    }


def _client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    with session(s.db_path) as conn:
        insert_observations(conn, [_row("2026-11-30T10:00:00Z", "a1", 57.7, 12.4), _row("2026-11-30T10:00:00Z", "a2", 57.8, 12.5)])
        insert_observations(conn, [_row("2026-11-30T10:01:00Z", "a1", 57.75, 12.4, degraded=1)])
        insert_observations(conn, [_row("2026-11-30T10:02:00Z", "a1", 57.80, 12.4)])
        upsert_hex_stats(conn, [{
            "h3_cell": "85088a6bfffffff", "bucket_start": "2026-11-30T10:00:00Z", "bucket_seconds": 900,
            "resolution": 5, "n_good": 0, "n_bad": 5, "n_unknown": 0, "pct_bad": 80.0, "band": "red",
        }])
        insert_spoof_events(conn, [{
            "ts": "2026-11-30T10:02:00Z", "icao": "a1", "flight": "A1", "kind": "jump", "priority": "P2",
            "lat": 57.8, "lon": 12.4, "prev_lat": 57.75, "prev_lon": 12.4, "nic": 8, "value": 5.0, "detail": "x",
        }])
    app = create_app(s)
    app.router.on_startup.clear()
    return TestClient(app)


def test_range_lists_snapshots(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    r = c.get("/api/playback/range?hours=24").json()
    assert r["frames"] == ["2026-11-30T10:00:00Z", "2026-11-30T10:01:00Z", "2026-11-30T10:02:00Z"]
    assert r["start"] == "2026-11-30T10:00:00Z" and r["n_frames"] == 3


def test_frame_returns_state_at_time(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    f0 = c.get("/api/playback/frame?ts=2026-11-30T10:00:30Z").json()
    assert f0["ts"] == "2026-11-30T10:00:00Z"
    assert f0["counts"]["aircraft"] == 2 and f0["counts"]["degraded"] == 0
    assert f0["counts"]["spoof"] == 0  # spoof event lies in the future of this frame
    assert f0["hexes"]["features"][0]["properties"]["band"] == "red"
    f1 = c.get("/api/playback/frame?ts=2026-11-30T10:01:00Z").json()
    assert f1["counts"]["degraded"] == 1
    f2 = c.get("/api/playback/frame?ts=2026-11-30T10:02:00Z").json()
    assert f2["counts"]["spoof"] == 1
    assert any(a["kind"] == "spoof" for a in f2["alerts"])
    before = c.get("/api/playback/frame?ts=2026-11-29T00:00:00Z").json()
    assert before["ts"] is None and before["counts"]["aircraft"] == 0


def test_playback_keys_documented(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    html = c.get("/").text
    assert 'id="playback-bar"' in html and "Uppspelning" in html
    for key in ("Mellanslag", "1× / 10× / 60×", "Home / End"):
        assert key in html
    js = c.get("/static/app.js").text
    assert "/api/playback/frame" in js and "playbackTick" in js
