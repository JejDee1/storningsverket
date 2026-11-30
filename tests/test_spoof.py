"""Spoofing detection: separate from NIC-based jamming flags."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import SpoofConfig, load_settings
from storningsverket.db import insert_observations, record_run, session
from storningsverket.spoof.detect import check_pair, detect_clusters, detect_loop, detect_spoofing
from storningsverket.spoof.run import run_spoof_detection

CFG = SpoofConfig()


def _row(icao, ts, lat, lon, *, nic=8, gs=None, alt=35000, flight=None):
    return {
        "ts": ts, "icao": icao, "flight": flight, "lat": lat, "lon": lon, "alt_baro": alt,
        "gs": gs, "track": None, "nic": nic, "nac_p": 9, "excluded_reason": None,
    }


def test_position_jump_is_flagged_even_with_good_nic():
    a = _row("abc123", "2026-11-30T12:00:00Z", 57.70, 12.40, gs=450)
    b = _row("abc123", "2026-11-30T12:01:00Z", 58.40, 12.40, gs=450)  # ~78 km in 60 s
    ev = check_pair(a, b, CFG)
    assert ev and ev["kind"] == "jump"
    assert ev["priority"] == "P2"
    assert "NIC OK" in ev["detail"]


def test_normal_cruise_is_not_flagged():
    a = _row("abc123", "2026-11-30T12:00:00Z", 57.70, 12.40, gs=450)
    b = _row("abc123", "2026-11-30T12:01:00Z", 57.825, 12.40, gs=450)  # ~13.9 km/min ≈ 450 kt
    assert check_pair(a, b, CFG) is None


def test_impossible_speed_over_longer_interval():
    a = _row("def456", "2026-11-30T12:00:00Z", 57.0, 12.0, gs=300)
    b = _row("def456", "2026-11-30T12:10:00Z", 59.0, 12.0, gs=300)  # 222 km / 10 min ≈ 720 kt: fast but below the limit
    c = _row("def456", "2026-11-30T12:12:00Z", 59.9, 12.0, gs=300)  # 100 km / 2 min ≈ 3000 kt
    assert check_pair(a, b, CFG) is None or check_pair(a, b, CFG)["kind"] != "jump"
    ev = check_pair(b, c, CFG)
    assert ev and ev["kind"] in {"jump", "speed"}


def test_reported_gs_mismatch_with_good_nic():
    a = _row("aaa111", "2026-11-30T12:00:00Z", 57.70, 12.40, gs=120, nic=8)
    b = _row("aaa111", "2026-11-30T12:01:00Z", 57.83, 12.40, gs=120, nic=8)  # ≈ 470 kt implied
    ev = check_pair(a, b, CFG)
    assert ev and ev["kind"] == "nic_ok_inconsistent"
    # with low NIC the same geometry is a jamming case, not this spoofing class
    b_low = dict(b, nic=3)
    assert check_pair(a, b_low, CFG) is None


def test_loop_detection():
    import math

    rows = []
    for i in range(20):
        ang = 2 * math.pi * i / 8  # 2.5 laps
        rows.append(_row("c0ffee", f"2026-11-30T12:{i:02d}:00Z", 57.7 + 0.03 * math.cos(ang), 12.4 + 0.055 * math.sin(ang), gs=None))
    ev = detect_loop(rows, CFG)
    assert ev and ev["kind"] == "loop" and ev["priority"] == "P3"
    straight = [_row("c0ffee", f"2026-11-30T12:{i:02d}:00Z", 57.0 + 0.1 * i, 12.4) for i in range(10)]
    assert detect_loop(straight, CFG) is None


def test_cluster_of_aircraft_on_same_spot():
    ts = "2026-11-30T12:00:00Z"
    snap = [_row(f"a{i:05d}", ts, 57.70 + 0.001 * i, 12.40, alt=5000 + 4000 * i) for i in range(5)]
    events = detect_clusters(snap, CFG)
    assert len(events) == 5
    assert all(e["priority"] == "P1" and e["kind"] == "cluster" for e in events)
    same_alt = [dict(r, alt_baro=35000) for r in snap]
    assert detect_clusters(same_alt, CFG) == []


def test_detect_spoofing_dedups_and_respects_disabled():
    a = _row("abc123", "2026-11-30T12:00:00Z", 57.70, 12.40)
    b = _row("abc123", "2026-11-30T12:01:00Z", 58.40, 12.40)
    events = detect_spoofing([a, b, b], CFG)
    assert [e["kind"] for e in events] == ["jump"]
    assert detect_spoofing([a, b], SpoofConfig(enabled=False)) == []


def _obs(row, degraded=0):
    return {
        **row, "source": "test", "msg_type": "adsb_icao", "nac_p": 9, "sil": 3, "rc": None,
        "gps_ok_before": None, "degraded": degraded, "low_nic": 0, "low_nacp": 0,
        "integrity_unknown": 0, "excluded_reason": None, "h3_cell": None,
    }


def test_spoofing_stored_and_exposed_as_separate_alert_class(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    with session(settings.db_path) as conn:
        insert_observations(conn, [_obs(_row("abc123", "2026-11-30T12:00:00Z", 57.70, 12.40, flight="SAS1"))])
        insert_observations(conn, [_obs(_row("abc123", "2026-11-30T12:01:00Z", 58.40, 12.40, flight="SAS1"))])
        record_run(conn, source="test", n_aircraft=1, n_degraded=0, n_excluded=0, ok=True)
        res = run_spoof_detection(conn, settings, snapshot_ts="2026-11-30T12:01:00Z", icaos=["abc123"])
        assert res["n_new"] == 1
        again = run_spoof_detection(conn, settings, snapshot_ts="2026-11-30T12:01:00Z", icaos=["abc123"])
        assert again["n_new"] == 0
    app = create_app(settings)
    app.router.on_startup.clear()
    client = TestClient(app)
    sp = client.get("/api/spoofing").json()
    kinds = {f["geometry"]["type"] for f in sp["features"]}
    assert kinds == {"Point", "LineString"}
    assert sp["summary"]["by_kind"] == {"jump": 1}
    alerts = client.get("/api/alerts").json()["alerts"]
    spoof = [a for a in alerts if a["kind"] == "spoof"]
    assert spoof and spoof[0]["alert_class"] == "spoofing"
    assert all(a["alert_class"] == "störning" for a in alerts if a["kind"] != "spoof")
    st = client.get("/api/status").json()
    assert st["counts"]["spoof"] == 1
    html = client.get("/").text
    assert "Lager: spoofing" in html and 'id="st-spf"' in html


def test_ongoing_cluster_is_stored_once_per_window(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    with session(settings.db_path) as conn:
        for k in range(5):
            ts = f"2026-11-30T12:0{k}:00Z"
            rows = [_obs(_row(f"c{j}", ts, 57.70 + 0.001 * j, 12.40, alt=6000 + 6000 * j)) for j in range(4)]
            insert_observations(conn, rows)
            run_spoof_detection(conn, settings, snapshot_ts=ts, icaos=[f"c{j}" for j in range(4)])
        n = conn.execute("SELECT COUNT(*) FROM spoof_events WHERE kind = 'cluster'").fetchone()[0]
    assert n == 4  # one per aircraft, not one per aircraft per snapshot
