"""ANGE PEJLPLATS (home): change home from the dashboard, persisted in config.yaml, applied without restart."""

import yaml
from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.homeconf import HomeError, rewrite_home, validate

CONFIG = """# Min konfiguration
data_dir: data
port: 8000

# Hemposition
home:
  name: Fotskal
  lat: 57.70
  lon: 12.40

zoom_presets_km: [5, 20, 50, 100, 200]   # egen kommentar
region:
  lat: 57.70
  lon: 12.40
  radius_nm: 250
notifications:
  radius_km: 100
"""


def _client(tmp_path, monkeypatch, text=CONFIG):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    monkeypatch.setenv("STV_CONFIG", str(cfg))
    s = load_settings()
    app = create_app(s)
    app.router.on_startup.clear()
    return TestClient(app), s, cfg


def test_rewrite_keeps_comments_and_other_settings():
    out = rewrite_home(CONFIG, {"name": "Göteborg", "lat": 57.7089, "lon": 11.9746})
    assert "# Min konfiguration" in out and "# egen kommentar" in out and "# Hemposition" in out
    d = yaml.safe_load(out)
    assert d["home"] == {"name": "Göteborg", "lat": 57.7089, "lon": 11.9746}
    assert d["zoom_presets_km"] == [5, 20, 50, 100, 200] and d["notifications"]["radius_km"] == 100
    assert out.count("home:") == 1


def test_rewrite_flow_style_and_missing_block():
    out = rewrite_home("port: 1\nhome: {name: X, lat: 1, lon: 2}\nais: {enabled: false}\n", {"name": "Y", "lat": 3.0, "lon": 4.0})
    d = yaml.safe_load(out)
    assert d["home"]["name"] == "Y" and d["ais"] == {"enabled": False} and d["port"] == 1
    out2 = rewrite_home("port: 1\n", {"name": "Z", "lat": 5.0, "lon": 6.0})
    assert yaml.safe_load(out2)["home"]["lat"] == 5.0


def test_validate_rejects_bad_values_and_cleans_name():
    for lat, lon in [(91, 0), (0, 181), ("x", 1), (None, 2)]:
        try:
            validate("a", lat, lon)
        except HomeError:
            continue
        raise AssertionError((lat, lon))
    assert validate('Ön: "test" #1', "58,1".replace(",", "."), 12)["name"] == "Ön test 1"
    assert validate("", 1, 2)["name"] == "Hem"


def test_post_home_persists_and_applies_without_restart(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    r = c.post("/api/home", json={"name": "Visby", "lat": 57.64, "lon": 18.29})
    assert r.status_code == 200 and r.json()["ok"]
    assert r.json()["config"]["home"] == {"name": "Visby", "lat": 57.64, "lon": 18.29}
    # applied in the running app
    assert c.get("/api/config").json()["home"]["name"] == "Visby"
    rings = c.get("/api/rings").json()
    assert rings["features"]
    # written to disk, comments kept, region followed old home
    text = cfg.read_text(encoding="utf-8")
    assert "# egen kommentar" in text
    assert yaml.safe_load(text)["home"]["lat"] == 57.64
    assert (s.region.lat, s.region.lon) == (57.64, 18.29)
    # survives a restart
    assert load_settings().home.name == "Visby"


def test_reset_to_fotskal_and_get(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    c.post("/api/home", json={"name": "Visby", "lat": 57.64, "lon": 18.29})
    r = c.post("/api/home", json={"reset": True}).json()
    assert r["home"] == {"name": "Fotskal", "lat": 57.7, "lon": 12.4}
    g = c.get("/api/home").json()
    assert g["home"]["name"] == "Fotskal" and g["config_path"] == str(cfg)
    assert g["default"]["lat"] == 57.7


def test_bad_input_and_foreign_origin_rejected(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    before = cfg.read_text(encoding="utf-8")
    assert c.post("/api/home", json={"name": "x", "lat": 200, "lon": 0}).status_code == 400
    r = c.post("/api/home", json={"name": "x", "lat": 1, "lon": 1}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert cfg.read_text(encoding="utf-8") == before and s.home.name == "Fotskal"


def test_alert_ranges_use_new_home(tmp_path, monkeypatch):
    from storningsverket.alerts import build_alerts

    c, s, cfg = _client(tmp_path, monkeypatch)
    ac = [{"icao": "a", "ts": "t", "lat": 57.64, "lon": 18.29, "degraded": 1}]
    far = build_alerts([], ac, s)[0]["range_km"]
    c.post("/api/home", json={"name": "Visby", "lat": 57.64, "lon": 18.29})
    assert build_alerts([], ac, s)[0]["range_km"] < 1 < far


def test_ui_has_set_home_button_key_dialog_and_context_menu():
    from pathlib import Path

    static = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    js = (static / "app.js").read_text(encoding="utf-8")
    alt = (static / "alt-view.js").read_text(encoding="utf-8")
    assert 'data-act="home-set"' in html and 'data-act="home-reset"' in html
    assert 'id="home-dlg"' in html and 'id="home-lat"' in html and 'id="home-lon"' in html and 'id="home-name"' in html
    assert "ANGE PEJLPLATS HÄR" in html and "<td>Shift+H</td>" in html
    assert 'if (k === "h" && e.shiftKey) return "home-set"' in js
    assert 'map.on("contextmenu"' in js and "touchstart" in js  # right-click + long-press in C2
    assert 'altMap.on("contextmenu"' in alt  # RUTNÄT / DELAD
    assert 'fetch("/api/home", { method: "POST"' in js
