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
