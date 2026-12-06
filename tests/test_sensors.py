"""v0.3.1: sensorer (own receivers) with their own sensorplats, on the map; owner colours/filter."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.lookup import owner_category
from storningsverket.receivers.manager import get_manager, stop_manager

STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
CONFIG = "data_dir: data\nhome:\n  name: Fotskal\n  lat: 57.70\n  lon: 12.40\n"


def _client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("STV_CONFIG", str(cfg))
    s = load_settings()
    app = create_app(s)
    app.router.on_startup.clear()
    return TestClient(app), s, cfg


def test_sensor_position_from_map_saved_and_listed(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    try:
        assert c.get("/api/sensors").json() == {"sensors": []}
        r = c.post("/api/settings/sensors", json={"sensors": [{"name": "Taket", "kind": "sbs", "host": "127.0.0.1", "port": 1}]})
        assert r.status_code == 200, r.text
        sn = c.get("/api/sensors").json()["sensors"]
        assert len(sn) == 1 and sn[0]["family"] == "adsb" and sn[0]["follows_home"] and (sn[0]["lat"], sn[0]["lon"]) == (57.7, 12.4)
        sid = sn[0]["id"]
        # map menu "Ange sensorplats här" -> that sensor: saved to config.yaml, no restart
        r = c.post("/api/settings/sensor-position", json={"id": sid, "lat": 57.8123, "lon": 12.6, "place_name": "Masten"})
        assert r.status_code == 200 and r.json()["ok"], r.text
        sn = r.json()["sensors"]
        assert sn[0]["name"] == "Taket" and sn[0]["place_name"] == "Masten" and not sn[0]["follows_home"] and sn[0]["lat"] == 57.8123
        d = yaml.safe_load(cfg.read_text())
        assert d["sensors"][0]["position"] == "egen" and d["sensors"][0]["lat"] == 57.8123 and "receivers" not in d
        assert get_manager().inputs[sid].ref == (57.8123, 12.6)
        # back to "samma som pejlplats"
        r = c.post("/api/settings/sensor-position", json={"id": sid, "follow": True})
        assert r.json()["sensors"][0]["follows_home"]
        assert yaml.safe_load(cfg.read_text())["sensors"][0]["position"] == "hem"
        # "Ny sensor här" straight from the map (type chosen)
        r = c.post("/api/settings/sensor-position", json={"new": True, "kind": "nmea-udp", "lat": 57.6, "lon": 12.3})
        assert r.status_code == 200, r.text
        new_id = r.json()["id"]
        x = {y["id"]: y for y in r.json()["sensors"]}[new_id]
        assert x["family"] == "ais" and x["lat"] == 57.6 and x["name"] == "Sensor 2"
        # old clients (family instead of id) still move the first sensor of that family
        r = c.post("/api/settings/sensor-position", json={"family": "adsb", "lat": 57.5, "lon": 12.5})
        assert r.status_code == 200 and r.json()["sensors"][0]["lat"] == 57.5
        # errors
        assert c.post("/api/settings/sensor-position", json={"id": "nope", "lat": 1, "lon": 1}).status_code == 400
        assert c.post("/api/settings/sensor-position", json={"id": sid, "lat": 99, "lon": 1}).status_code == 400
        assert c.post("/api/settings/sensor-position", json={"id": sid, "lat": 57, "lon": 12}, headers={"Origin": "http://evil.example"}).status_code == 403
    finally:
        stop_manager()


def test_position_aliases(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    try:
        r = c.post("/api/settings/sensors", json={"sensors": [
            {"kind": "sbs", "port": 1, "position": "sensorplats", "lat": 57.1, "lon": 12.1},
            {"kind": "udp", "port": 1, "position": "pejlplats"}]})
        assert r.status_code == 200, r.text
        p = r.json()["sensors"]
        assert not p[0]["follows_home"] and p[1]["follows_home"] and p[1]["kind"] == "nmea-udp"
    finally:
        stop_manager()


def test_owner_category():
    assert owner_category(1, "ABC123", "") == "mil"           # dbFlags bit 0 = military
    assert owner_category(None, "SVF612", "") == "mil"
    assert owner_category(None, "KBV501", "") == "gov"
    assert owner_category(None, "SAS123", "SAS") == "civ"
    assert owner_category(0, "", "Polisen") in ("gov", "civ")


def test_sensor_and_owner_ui_wiring():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    alt = (STATIC / "alt-view.js").read_text(encoding="utf-8")
    terms = (STATIC / "terms.js").read_text(encoding="utf-8")
    assert 'id="ctx-sensor-btn"' in html and 'id="ctx-sub"' in html and "NY ${TERMS.sensor} HÄR" in js
    assert html.count('data-ract="center"') == 1 and "KARTANS MITT" in html  # one template row, cloned per sensor
    assert 'id="sensors-btn"' in html and '"n": "sensors"' in js and 'data-act="owner-filter"' in html and 'id="st-owner"' in html
    assert '"j": "owner-filter"' in js and '"o": "settings"' in js
    assert "/api/settings/sensor-position" in js and "/api/sensors" in js and "sensor-pt" in js
    assert "renderSensors" in alt and "STV_ICONS" in alt and "ownerPass" in alt
    # centralised words (one-line change)
    for w in ('place: "PEJLPLATS"', 'sensor: "SENSOR"', 'sensorPlace: "SENSORPLATS"'):
        assert w in terms
    # script order: terms and icons before the app
    order = [m.group(1) for m in re.finditer(r'<script src="/static/([a-z-]+\.js)', html)]
    assert order.index("terms.js") < order.index("app.js") and order.index("acicons.js") < order.index("app.js")
    # old words gone from the UI
    for old in ("ANGE HEM", "SÄTT HEM", "SAMMA SOM HEM"):
        assert old not in html and old not in js and old not in alt
