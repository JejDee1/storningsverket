import json

import httpx

from storningsverket.adsb.client import (
    RateBudget,
    bbox_from_region,
    merge_opensky,
    opensky_states_to_ac,
    source_url,
)
from storningsverket.adsb.client import fetch_v2_point, AdsbFetchError
from storningsverket.config import load_settings


def test_adsb_fi_v3_url():
    url = source_url("adsb.fi", 57.70, 12.40, 250)
    assert url == "https://opendata.adsb.fi/api/v3/lat/57.7/lon/12.4/dist/250"


def test_lol_and_airplanes_urls():
    assert source_url("adsb.lol", 57.7, 12.4, 50).startswith("https://api.adsb.lol/v2/point/")
    assert source_url("airplanes.live", 57.7, 12.4, 50).startswith("https://api.airplanes.live/v2/point/")


def test_daily_limit_skips_lol(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.adsb.sources = ["adsb.lol", "adsb.fi"]
    budget = RateBudget()
    budget.daily_stamp = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%d")
    budget.daily_counts["adsb.lol"] = 450

    called = []

    def handler(request: httpx.Request) -> httpx.Response:
        called.append(str(request.url))
        if "opendata.adsb.fi" in str(request.url):
            return httpx.Response(200, json={"ac": [{"hex": "abc123", "lat": 57.7, "lon": 12.4, "nic": 8}], "now": 1, "msg": "No error"})
        return httpx.Response(500, json={"error": "should not be called"})

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    payload = fetch_v2_point(settings, client=client, budget=budget)
    assert payload["_meta"]["source"] == "adsb.fi"
    assert all("adsb.lol" not in u for u in called)
    assert any(t.get("skipped") for t in payload["_meta"]["tried"])


def test_fr24_rejected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.adsb.sources = ["flightradar24"]
    try:
        fetch_v2_point(settings, client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))))
        raise AssertionError("should have failed")
    except AdsbFetchError as exc:
        assert "Flightradar24" in str(exc)


def test_opensky_merge_does_not_overwrite_nic():
    primary = {
        "ac": [{"hex": "4ac001", "lat": 57.7, "lon": 12.4, "nic": 9, "nac_p": 10}],
        "now": 1,
        "_meta": {},
    }
    complement = {
        "ac": [
            {"hex": "4ac001", "lat": 1.0, "lon": 2.0, "nic": None, "_opensky": True},
            {"hex": "4ac999", "lat": 58.0, "lon": 13.0, "nic": None, "_opensky": True},
        ]
    }
    merged = merge_opensky(primary, complement)
    by_hex = {a["hex"]: a for a in merged["ac"]}
    assert by_hex["4ac001"]["nic"] == 9
    assert by_hex["4ac001"]["lat"] == 57.7
    assert "4ac999" in by_hex
    assert merged["_meta"]["opensky_added"] == 1


def test_opensky_state_mapping_and_bbox():
    box = bbox_from_region(57.7, 12.4, 60)
    assert box["lamin"] < 57.7 < box["lamax"]
    # one state vector as documented by OpenSky
    states = [[
        "4acabc", "SAS123  ", "Sweden", 0, 0, 12.5, 57.8, 10000, False, 100, 90, 0, None, 10100, "1234", False, 0,
    ]]
    ac = opensky_states_to_ac(states, now_ms=0)
    assert ac[0]["hex"] == "4acabc"
    assert ac[0]["nic"] is None
    assert ac[0]["flight"] == "SAS123"
    assert abs(ac[0]["alt_baro"] - 32808) < 5


def test_default_source_order(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    assert settings.adsb.sources[:3] == ["adsb.fi", "adsb.lol", "airplanes.live"]
    assert settings.adsb.opensky is False
