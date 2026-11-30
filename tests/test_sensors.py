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
        r = c.post("/api/settings/receivers", json={"adsb": {"kind": "sbs", "host": "127.0.0.1", "port": 1}, "ais": {"kind": "av"}})
        assert r.status_code == 200
        sn = c.get("/api/sensors").json()["sensors"]
        assert len(sn) == 1 and sn[0]["family"] == "adsb" and sn[0]["follows_home"] and (sn[0]["lat"], sn[0]["lon"]) == (57.7, 12.4)
        # right-click "Ange sensorplats här": saved to config.yaml, no restart
        r = c.post("/api/settings/sensor-position", json={"family": "adsb", "lat": 57.8123, "lon": 12.6, "name": "Masten"})
        assert r.status_code == 200 and r.json()["ok"], r.text
        sn = r.json()["sensors"]
        assert sn[0]["name"] == "Masten" and not sn[0]["follows_home"] and sn[0]["lat"] == 57.8123
        d = yaml.safe_load(cfg.read_text())
        assert d["receivers"]["adsb"]["position"] == "egen" and d["receivers"]["adsb"]["lat"] == 57.8123
        assert get_manager().adsb.ref == (57.8123, 12.6)
        # without a name it gets a clear default
        r = c.post("/api/settings/sensor-position", json={"family": "adsb", "lat": 57.5, "lon": 12.5})
        assert r.json()["sensors"][0]["name"] in ("Masten", "ADS-B-sensor")
        # back to "samma som pejlplats"
        r = c.post("/api/settings/sensor-position", json={"family": "adsb", "follow": True})
        assert r.json()["sensors"][0]["follows_home"]
        assert yaml.safe_load(cfg.read_text())["receivers"]["adsb"]["position"] == "hem"
        # new sensor directly from the map (choose type)
        r = c.post("/api/settings/sensor-position", json={"family": "ais", "kind": "udp", "host": "127.0.0.1", "lat": 57.6, "lon": 12.3})
        assert r.status_code == 200
        fams = {x["family"]: x for x in r.json()["sensors"]}
        assert fams["ais"]["name"] == "AIS-sensor" and fams["ais"]["lat"] == 57.6
        # errors
        assert c.post("/api/settings/sensor-position", json={"family": "x", "lat": 1, "lon": 1}).status_code == 400
        assert c.post("/api/settings/sensor-position", json={"family": "adsb", "lat": 99, "lon": 1}).status_code == 400
        assert c.post("/api/settings/sensor-position", json={"family": "adsb", "lat": 57, "lon": 12}, headers={"Origin": "http://evil.example"}).status_code == 403
    finally:
        stop_manager()


def test_position_aliases(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    try:
        r = c.post("/api/settings/receivers", json={"adsb": {"kind": "sbs", "port": 1, "position": "sensorplats", "lat": 57.1, "lon": 12.1}, "ais": {"kind": "udp", "port": 1, "position": "pejlplats"}})
        assert r.status_code == 200, r.text
        p = r.json()["receiver_positions"]
        assert not p["adsb"]["follows_home"] and p["ais"]["follows_home"]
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
    for fam in ("adsb", "ais"):
        assert f'data-ctx-sensor="{fam}"' in html
    assert html.count('data-ract="center"') == 2 and "KARTANS MITT" in html
    assert 'data-act="sensors"' in html and 'data-act="owner-filter"' in html and 'id="st-owner"' in html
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
