"""v0.4.0 round 4 item 9: west-coast AIS end to end (key saved in the app, no env key - as on Windows).

aisstream (mock WebSocket) -> collector -> ingest -> DB -> /api/vessels, plus the map banner when the key
is missing or the connection fails. The key must never appear in any response.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storningsverket.ais import aisstream
from storningsverket.ais.ingest import ingest_ais_once
from storningsverket.api.main import create_app
from storningsverket.config import load_settings

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/storningsverket/static"
KEY = "fake-west-coast-key-0123456789"

# Bohuslän, Göteborg, Kattegat, Skagerrak
WEST = [(265000101, 58.35, 11.20, "BOHUS"), (265000102, 57.69, 11.85, "STENA DANICA"),
        (219000103, 56.90, 11.60, "KATTEGAT ONE"), (257000104, 58.10, 10.30, "SKAGERRAK")]


def _pos(mmsi, lat, lon, name):
    return json.dumps({
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": mmsi, "ShipName": name, "latitude": lat, "longitude": lon, "time_utc": "2026-12-04 12:00:00"},
        "Message": {"PositionReport": {"UserID": mmsi, "Latitude": lat, "Longitude": lon, "Sog": 11.0, "Cog": 200.0,
                                       "TrueHeading": 198, "NavigationalStatus": 0}},
    })


class FakeWS:
    def __init__(self, messages):
        self.messages = list(messages)
        self.sent: list[str] = []

    def send(self, text):
        self.sent.append(text)

    def recv(self, timeout=None):
        if self.messages:
            m = self.messages.pop(0)
            if isinstance(m, Exception):
                raise m
            return m
        time.sleep(0.05)
        raise TimeoutError

    def close(self):
        pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for e in ("AISSTREAM_API_KEY", "STV_AISSTREAM_KEY"):
        monkeypatch.delenv(e, raising=False)  # like the Windows build: no key in the environment
    s = load_settings()
    s.ais.digitraffic = False
    s.ais.kystverket = False
    app = create_app(s)
    app.router.on_startup.clear()
    yield s, TestClient(app)
    aisstream.stop_collector()


def _save_key(c):
    return c.post("/api/settings/keys", json={"source": "aisstream", "values": {"aisstream_key": KEY}},
                  headers={"Origin": "http://127.0.0.1"})


def test_missing_key_gives_clear_banner(env):
    s, c = env
    ais = c.get("/api/status").json()["ais"]
    assert ais["banner"]["level"] == "missing"
    assert "VÄSTKUSTEN" in ais["banner"]["text"] and "INSTÄLLNINGAR" in ais["banner"]["text"]
    as_row = next(x for x in ais["sources"] if x["id"] == "aisstream")
    assert as_row["state"] == "off" and "ingen nyckel" in as_row["detail"]


def test_west_coast_end_to_end_with_app_saved_key(env, monkeypatch):
    s, c = env
    ws = FakeWS([_pos(*v) for v in WEST])
    monkeypatch.setattr(aisstream, "_default_connect", lambda url: ws)
    r = _save_key(c)
    assert r.status_code == 200 and KEY not in r.text
    col = aisstream.get_collector()
    assert col is not None
    box = col.box
    for _m, lat, lon, _n in WEST:  # the subscription box covers Bohuslän/Kattegat/Skagerrak
        assert box[0][0] <= lat <= box[1][0] and box[0][1] <= lon <= box[1][1]
    for _ in range(100):
        if len(col.snapshot()) == len(WEST):
            break
        time.sleep(0.05)
    sub = json.loads(ws.sent[0])
    assert sub["APIKey"] == KEY and sub["BoundingBoxes"] == [box]
    res = ingest_ais_once(s)
    assert any(u.startswith("aisstream:") for u in res["used"]), res
    fc = c.get("/api/vessels").json()
    got = {f["properties"]["mmsi"]: f for f in fc["features"]}
    for mmsi, lat, lon, _n in WEST:
        f = got[str(mmsi)]
        assert f["properties"]["source"] == "aisstream"
        assert f["properties"]["rot"] == 198 and f["properties"]["moving"] is True
        assert f["geometry"]["coordinates"] == pytest.approx([lon, lat], abs=1e-4)
    st = c.get("/api/status")
    assert KEY not in st.text and KEY not in c.get("/api/settings").text
    assert st.json()["ais"]["banner"]["level"] == ""
    assert KEY.encode() not in s.db_path.read_bytes()


def test_rejected_key_banner_never_shows_key(env, monkeypatch):
    s, c = env
    monkeypatch.setattr(aisstream, "_default_connect", lambda url: FakeWS([json.dumps({"error": f"Api Key {KEY} Is Not Valid"})]))
    _save_key(c)
    col = aisstream.get_collector()
    col.attempts = max(col.attempts, 2)
    for _ in range(100):
        if col.last_error:
            break
        time.sleep(0.05)
    col.attempts = max(col.attempts, 2)
    txt = c.get("/api/status").text
    assert KEY not in txt and KEY not in str(col.last_error)
    aisstream.stop_collector()
    s.ais.aisstream_seconds = 0.3
    res = ingest_ais_once(s)  # the one-shot window path must redact too
    assert KEY not in json.dumps(res)
    b = json.loads(txt)["ais"]["banner"]
    assert b["level"] == "failed" and "avvisades" in b["text"]


def test_banner_in_ui():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="ais-banner"' in html and 'id="ais-banner-go"' in html and 'id="ais-banner-x"' in html
    assert "paintAisBanner(ais.banner" in app


def test_vessel_class_and_course():
    from storningsverket.lookup import VESSEL_CLASSES, vessel_class, vessel_course

    assert [vessel_class(t) for t in (70, 84, 60, 30, 52, 40, 37, 51, 90, None, 0)] == [
        "cargo", "tanker", "passenger", "fishing", "tug", "hsc", "leisure", "authority", "other", "unknown", "unknown"]
    assert vessel_class(None, "111265585") == "authority"  # SAR aircraft
    assert vessel_course(198, 200.0, 11.0) == (198.0, True)  # true heading first
    assert vessel_course(511, 200.0, 11.0) == (200.0, True)  # heading unavailable -> COG
    assert vessel_course(None, 360.0, 11.0) == (None, False)  # COG unavailable -> round
    assert vessel_course(90, 95.0, 0.2) == (90.0, False)  # stopped -> round
    assert vessel_course(90, 95.0, None)[1] is False
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for cls in VESSEL_CLASSES:
        assert f"{cls}: \"#" in js, cls  # every class has a colour


def test_ship_symbol_layer_in_ui():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    i = js.index('id: "vs-dot"')
    layer = js[i:i + 900]
    assert 'type: "symbol"' in layer and '"icon-rotate"' in layer and '"icon-rotation-alignment": "map"' in layer
    assert 'vsImage("s")' in layer and 'vsImage("l")' in layer  # per-zoom bitmaps, never scaled
    assert 'id: "vs-vec"' in js and "function vesselVectors" in js
    assert 'set("vs-vec", state.layers.vessels)' in js
    assert 'type: "circle",\n      source: "vessels"' not in js  # the old blue dot is gone


def test_ship_type_survives_snapshots_and_restart(env, monkeypatch):
    from storningsverket.ais import ingest

    s, c = env
    monkeypatch.setattr(ingest, "_STATIC_BY_DB", {})
    batches = [
        [{"mmsi": "265000201", "lat": 57.7, "lon": 11.8, "sog": 10.0, "cog": 90.0, "heading": 88, "ship_type": 70, "name": "CARGO A", "source": "aisstream"}],
        [{"mmsi": "265000201", "lat": 57.71, "lon": 11.82, "sog": 10.0, "cog": 90.0, "heading": 88, "source": "aisstream"}],
    ]
    for b in batches:
        monkeypatch.setattr(ingest, "fetch_aisstream_window", lambda settings, seconds=0, b=b: [dict(r) for r in b])
        monkeypatch.setenv("AISSTREAM_API_KEY", KEY)
        ingest.ingest_ais_once(s)
    p = c.get("/api/vessels").json()["features"][0]["properties"]
    assert p["ship_type"] == 70 and p["vclass"] == "cargo" and p["name"] == "CARGO A"
    ingest._STATIC_BY_DB.clear()  # app restart: seeded from the last stored snapshot
    ingest.ingest_ais_once(s)
    p = c.get("/api/vessels").json()["features"][0]["properties"]
    assert p["vclass"] == "cargo"
