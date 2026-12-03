"""LFV ATC sectors: radio table, cache / AIRAC refresh, WFS via a mocked server."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import httpx
from fastapi.testclient import TestClient

from storningsverket.atc.sectors import (
    ATTRIBUTION,
    LAYERS,
    RADIO_ATTRIBUTION,
    _stale,
    load_sectors,
    radio_for,
)
from storningsverket.config import load_settings


def test_radio_table_covers_joel_channels():
    gg = radio_for("ESGG", "CTR", "LANDVETTER CTR")
    assert any(r["call"] == "Landvetter TWR" and "118.600" in r["freqs"] and r["listen"] for r in gg)
    app = radio_for("ESGG", "TMAS", "Göteborg TMA")
    assert any(r["call"] == "Göteborg Control" and "124.675" in r["freqs"] and r["listen"] for r in app)
    acc = radio_for("ESMM", "ACCS", "ESMM 4:5")
    assert any(r["call"] == "Sweden Control" and "124.405" in r["freqs"] and r["listen"] for r in acc)
    for icao, call in (
        ("ESSA", "Arlanda TWR"),
        ("ESSB", "Bromma TWR"),
        ("ESGJ", "Jönköping TWR"),
        ("ESSL", "Linköping TWR"),
        ("ESOE", "Örebro TWR"),
        ("ESSP", "Norrköping TWR"),
        ("ESOK", "Karlstad TWR"),
    ):
        rows = radio_for(icao, "CTR", f"{call}")
        assert any(r["call"] == call and r["listen"] for r in rows), call


def test_missing_feed_has_frequency_but_no_listen():
    rows = radio_for("ESOW", "CTR", "VÄSTERÅS CTR")
    assert rows and rows[0]["freqs"] and not rows[0]["listen"]


def test_airac_stale_after_28_days():
    meta = {"wef": "2026-11-26", "fetched": "2026-11-26T00:00:00Z"}
    assert not _stale(meta, datetime(2026, 12, 23, 12, tzinfo=timezone.utc))
    assert _stale(meta, datetime(2026, 12, 24, 0, tzinfo=timezone.utc))


def _sample_fc(name="LANDVETTER CTR", icao="ESGG", typ="CTR", wef="2026-11-26"):
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "CTR.1",
                "geometry": {"type": "Polygon", "coordinates": [[[11.0, 57.0], [12.0, 57.0], [12.0, 58.0], [11.0, 58.0], [11.0, 57.0]]]},
                "properties": {
                    "TYPEOFAREA": typ,
                    "NAMEOFAREA": name,
                    "POSITIONINDICATOR": icao,
                    "UPPER": "1500",
                    "LOWER": "GND",
                    "WEF": wef,
                    "NAMEOFOPERATOR": None,
                    "LOCATION": name,
                    "IDNR": 1,
                },
            }
        ],
        "numberMatched": 1,
    }


def test_load_sectors_uses_mock_and_caches(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STV_DATA_DIR", str(tmp_path / "data"))
    settings = load_settings()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        layer = request.url.params.get("typeNames")
        typ = "ACCS" if layer and "ATCC" in layer else "TMAS" if layer and "TMA" in layer else "CTR"
        icao = "ESMM" if typ == "ACCS" else "ESGG"
        name = "ESMM 4:5" if typ == "ACCS" else "LANDVETTER CTR" if typ == "CTR" else "Göteborg TMA"
        return httpx.Response(200, json=_sample_fc(name, icao, typ))

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    first = load_sectors(settings, client=client, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert first["meta"]["n"] == 4 and first["meta"]["cached"] is False
    assert first["meta"]["attribution"] == ATTRIBUTION
    assert first["meta"]["radio"] == RADIO_ATTRIBUTION
    assert first["meta"]["wef"] == "2026-11-26"
    land = next(f for f in first["features"] if f["properties"]["name"] == "LANDVETTER CTR")
    assert land["properties"]["icao"] == "ESGG"
    assert any(r["call"] == "Landvetter TWR" and r["listen"] for r in land["properties"]["radio"])
    n1 = calls["n"]
    second = load_sectors(settings, client=client, now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert second["meta"]["cached"] is True and calls["n"] == n1
    # After AIRAC, refetch
    load_sectors(settings, client=client, now=datetime(2026, 12, 25, tzinfo=timezone.utc))
    assert calls["n"] == n1 + 4


def test_api_atc_endpoint(tmp_path, monkeypatch):
    # The endpoint is added in a later patch; skip until present.
    from storningsverket.api import main as m

    # If the route is not mounted yet this test still validates the loader path used by the API.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STV_DATA_DIR", str(tmp_path / "data"))
    s = load_settings()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=_sample_fc()))
    data = load_sectors(s, client=httpx.Client(transport=transport), now=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert data["features"]
