"""Cross-source validation between adsb.fi and adsb.lol."""

from fastapi.testclient import TestClient

from storningsverket.adsb.crosscheck import compare_snapshots, due, run_crosscheck, secondary_for
from storningsverket.adsb.ingest import process_payload
from storningsverket.alerts import build_alerts
from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import connect, insert_observations, record_run, session
from storningsverket.infer.confidence import score_confidence

NOW_MS = 1764504000000  # 2025-11-30T12:00:00Z


def _payload(ac, now=NOW_MS):
    return {"now": now, "ac": ac}


def _ac(hex_, lat, lon, nic=8, gs=400):
    return {"hex": hex_, "type": "adsb_icao", "lat": lat, "lon": lon, "nic": nic, "nac_p": 9, "gs": gs, "alt_baro": 30000}


def test_secondary_pairs():
    s = load_settings()
    assert secondary_for("adsb.fi", s) == "adsb.lol"
    assert secondary_for("adsb.lol", s) == "adsb.fi"


def test_compare_detects_nic_and_position_disagreement():
    s = load_settings()
    a = process_payload(_payload([_ac("a1", 57.7, 12.4, nic=3), _ac("a2", 57.8, 12.5), _ac("a3", 57.9, 12.6)]), s, "adsb.fi")
    b = process_payload(_payload([_ac("a1", 57.7, 12.4, nic=8), _ac("a2", 57.8, 12.5), _ac("a3", 58.9, 12.6)]), s, "adsb.lol")
    cmp = compare_snapshots(a["observations"], b["observations"], dt_s=5)
    assert cmp["n_common"] == 3
    assert cmp["per_icao"]["a2"]["ok"] is True
    assert "NIC" in cmp["per_icao"]["a1"]["reason"]
    assert "position" in cmp["per_icao"]["a3"]["reason"]
    assert cmp["n_deg_checked"] == 1 and cmp["n_deg_confirmed"] == 0


def test_time_offset_allows_motion():
    s = load_settings()
    a = process_payload(_payload([_ac("a2", 57.80, 12.5, gs=480)]), s, "adsb.fi")
    b = process_payload(_payload([_ac("a2", 57.92, 12.5, gs=480)]), s, "adsb.lol")  # ~13 km later
    assert compare_snapshots(a["observations"], b["observations"], dt_s=0)["n_disagree"] == 1
    assert compare_snapshots(a["observations"], b["observations"], dt_s=60)["n_disagree"] == 0


def test_run_marks_rows_respects_budget_and_suppresses_alert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    s.crosscheck.max_per_day = 288  # one per 300 s
    res = process_payload(_payload([_ac("a1", 57.7, 12.4, nic=3), _ac("a2", 57.8, 12.5, nic=3)]), s, "adsb.fi")
    calls = []

    def fake_fetch(settings, name):
        calls.append(name)
        return _payload([_ac("a1", 57.7, 12.4, nic=8), _ac("a2", 57.8, 12.5, nic=2)])

    with session(s.db_path) as conn:
        insert_observations(conn, res["observations"])
        record_run(conn, source="adsb.fi", n_aircraft=2, n_degraded=2, n_excluded=0, ok=True)
        out = run_crosscheck(conn, s, res, fetch=fake_fetch)
        assert out["ok"] and out["secondary"] == "adsb.lol"
        assert out["n_deg_checked"] == 2 and out["n_deg_confirmed"] == 1
        # not due again right away → no second call
        assert run_crosscheck(conn, s, res, fetch=fake_fetch) is None
        assert calls == ["adsb.lol"]
        assert not due(conn, s, "2025-11-30T12:04:00Z")
        assert due(conn, s, "2025-11-30T12:05:00Z")
    conn = connect(s.db_path)
    rows = {r["icao"]: dict(r) for r in conn.execute("SELECT * FROM observations")}
    conn.close()
    assert rows["a1"]["xsrc"] == 0 and rows["a2"]["xsrc"] == 1
    alerts = build_alerts([], list(rows.values()), s)
    assert [a["icao"] for a in alerts] == ["a2"]  # disputed a1 suppressed
    app = create_app(s)
    app.router.on_startup.clear()
    c = TestClient(app)
    xs = c.get("/api/crosscheck").json()
    assert xs["runs"][0]["n_common"] == 2 and xs["runs_today"] == 1
    conf = c.get("/api/confidence").json()
    assert conf["terms"]["cross_source"] == 0.5
    assert conf["cross_source_factor"] == 0.75


def test_confidence_factor_downweights_disagreement():
    base = dict(n_degraded=20, n_red_hex=4, n_notam_hits=1, hours_since_alert=1.0)
    plain = score_confidence(**base)["confidence"]
    agree = score_confidence(**base, cross_source={"ratio": 1.0, "n_checked": 5, "n_confirmed": 5})["confidence"]
    dispute = score_confidence(**base, cross_source={"ratio": 0.0, "n_checked": 5, "n_confirmed": 0})["confidence"]
    assert agree == plain
    assert dispute == round(plain * 0.5, 3) or abs(dispute - plain * 0.5) < 0.002
