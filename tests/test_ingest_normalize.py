import json
from pathlib import Path

from storningsverket.adsb.ingest import process_payload
from storningsverket.config import load_settings

FIXTURE = Path(__file__).parent / "fixtures" / "adsb_sample.json"


def test_process_live_fixture(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = process_payload(payload, settings, "adsb.lol")
    assert result["n_aircraft"] == len(payload.get("ac") or [])
    assert result["n_aircraft"] > 0
    # All stored rows have an icao when present in source
    with_pos = [r for r in result["observations"] if r["lat"] is not None]
    assert with_pos
    assert all(r["icao"] for r in with_pos)
    assert "hexes" in result


def test_hover_fields_and_stale_tile_rows(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    payload = {"now": 1764500000000, "ac": [
        {"hex": "4ac9e1", "type": "adsb_icao", "flight": "SAS123 ", "r": "SE-ROM", "t": "A20N", "desc": "AIRBUS A-320neo",
         "ownOp": "SAS", "squawk": "2041", "category": "A3", "lat": 57.7, "lon": 12.4, "alt_baro": 30000, "nic": 8, "nac_p": 9, "seen_pos": 1},
        {"hex": "4ac9e2", "type": "adsb_icao", "lat": 65.0, "lon": 25.0, "alt_baro": 30000, "nic": 0, "nac_p": 0, "_stale": True},
    ]}
    res = process_payload(payload, settings, "adsb.fi")
    by = {r["icao"]: r for r in res["observations"]}
    a = by["4ac9e1"]
    assert (a["reg"], a["ac_desc"], a["operator"], a["squawk"], a["category"]) == ("SE-ROM", "AIRBUS A-320neo", "SAS", "2041", "A3")
    s = by["4ac9e2"]
    assert s["excluded_reason"] == "stale_tile" and not s["degraded"]
