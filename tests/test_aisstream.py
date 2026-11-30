"""aisstream.io west-coast AIS with a mocked WebSocket (no network, no real key)."""

import json
import time

import pytest

from storningsverket.ais import aisstream
from storningsverket.ais.aisstream import (
    AisStreamCollector,
    bbox,
    fetch_aisstream_window,
    parse_message,
    resolve_key,
    subscription,
)
from storningsverket.ais.ingest import ingest_ais_once
from storningsverket.config import load_settings

FAKE_KEY = "test-key-not-real"


def _pos(mmsi, lat, lon, name="", kind="PositionReport", sog=12.3):
    return json.dumps({
        "MessageType": kind,
        "MetaData": {"MMSI": mmsi, "ShipName": name, "latitude": lat, "longitude": lon, "time_utc": "2026-11-30 12:00:00"},
        "Message": {kind: {"UserID": mmsi, "Latitude": lat, "Longitude": lon, "Sog": sog, "Cog": 180.0, "TrueHeading": 511, "NavigationalStatus": 0}},
    })


def _static(mmsi, name, typ):
    return json.dumps({"MessageType": "ShipStaticData", "MetaData": {"MMSI": mmsi}, "Message": {"ShipStaticData": {"UserID": mmsi, "Name": name, "Type": typ}}})


class FakeWS:
    def __init__(self, messages):
        self.messages = list(messages)
        self.sent = []
        self.closed = False

    def send(self, text):
        self.sent.append(text)

    def recv(self, timeout=None):
        if self.messages:
            return self.messages.pop(0)
        time.sleep(min(timeout or 0.05, 0.05))
        raise TimeoutError

    def close(self):
        self.closed = True


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    monkeypatch.delenv("STV_AISSTREAM_KEY", raising=False)
    s = load_settings()
    s.ais.digitraffic = False
    s.ais.kystverket = False
    return s


def test_disabled_cleanly_without_key(settings):
    assert resolve_key(settings) == ""
    assert fetch_aisstream_window(settings, seconds=1, connect=lambda url: pytest.fail("must not connect")) == []
    assert aisstream.start_collector(settings) is None
    res = ingest_ais_once(settings)
    assert res["n_vessels"] == 0 and not any("aisstream" in u for u in res["used"])


def test_key_from_env_and_west_coast_bbox(settings, monkeypatch):
    monkeypatch.setenv("AISSTREAM_API_KEY", FAKE_KEY)
    assert resolve_key(settings) == FAKE_KEY
    box = bbox(settings)
    assert box[0][0] <= 57.0 <= box[1][0] and box[0][1] <= 11.0 <= box[1][1]  # Kattegat
    assert box[0][0] <= 58.3 <= box[1][0] and box[0][1] <= 10.0 <= box[1][1]  # Skagerrak
    sub = json.loads(subscription(FAKE_KEY, box))
    assert sub["BoundingBoxes"] == [box] and "PositionReport" in sub["FilterMessageTypes"]


def test_window_fetch_parses_positions_names_and_filters_box(settings, monkeypatch):
    monkeypatch.setenv("AISSTREAM_API_KEY", FAKE_KEY)
    settings.coverage.ais_follow = False  # west-coast box mode
    ws = FakeWS([
        _pos(265000001, 57.70, 11.85, "STENA DANICA"),
        _static(265000002, "TANKER X", 80),
        _pos(265000002, 57.60, 11.60, kind="StandardClassBPositionReport"),
        _pos(265000003, 54.00, 11.00),  # outside the box (south of Fehmarn)
        _pos(265000001, 57.71, 11.84, "STENA DANICA"),
        "not json",
    ])
    rows = fetch_aisstream_window(settings, seconds=0.5, connect=lambda url: ws)
    by = {r["mmsi"]: r for r in rows}
    assert set(by) == {"265000001", "265000002"}
    assert by["265000001"]["lat"] == 57.71 and by["265000001"]["heading"] is None
    assert by["265000002"]["name"] == "TANKER X" and by["265000002"]["ship_type"] == 80
    assert ws.closed and json.loads(ws.sent[0])["APIKey"] == FAKE_KEY


def test_ingest_uses_aisstream_and_never_stores_key(settings, monkeypatch):
    monkeypatch.setenv("AISSTREAM_API_KEY", FAKE_KEY)
    monkeypatch.setattr(aisstream, "_default_connect", lambda url: FakeWS([_pos(265000009, 57.9, 11.5, "FOO")]))
    settings.ais.aisstream_seconds = 0.3
    res = ingest_ais_once(settings)
    assert res["n_vessels"] == 1 and res["used"] == ["aisstream:1"]
    raw = settings.db_path.read_bytes()
    assert FAKE_KEY.encode() not in raw


def test_collector_runs_in_background_and_reports_status(settings, monkeypatch):
    monkeypatch.setenv("AISSTREAM_API_KEY", FAKE_KEY)
    col = AisStreamCollector(settings, connect=lambda url: FakeWS([_pos(265000010, 58.0, 11.0), _pos(265000011, 57.5, 12.0)]))
    assert col.start()
    for _ in range(50):
        if len(col.snapshot()) == 2:
            break
        time.sleep(0.05)
    st = col.status()
    col.stop()
    assert st["configured"] and st["n_vessels"] == 2
    assert FAKE_KEY not in json.dumps(st)


def test_parse_rejects_unavailable_positions():
    assert parse_message(json.loads(_pos(1, 91.0, 181.0))) is None
    assert parse_message({"MessageType": "Other"}) is None


def test_status_endpoint_hides_key(settings, monkeypatch):
    from fastapi.testclient import TestClient

    from storningsverket.api.main import create_app

    monkeypatch.setenv("AISSTREAM_API_KEY", FAKE_KEY)
    settings.ais.aisstream_key = resolve_key(settings)
    app = create_app(settings)
    app.router.on_startup.clear()
    c = TestClient(app)
    body = c.get("/api/status").text + c.get("/api/config").text
    assert FAKE_KEY not in body
    assert c.get("/api/status").json()["ais"]["aisstream"]["configured"] is True
