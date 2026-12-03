"""INSTÄLLNINGAR: AIS keys (saved locally, masked, never echoed/logged) and own receivers."""

from __future__ import annotations

import json
import socket

import httpx
import yaml
from fastapi.testclient import TestClient

from storningsverket import keystore
from storningsverket.ais.aisstream import resolve_key
from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.receivers.manager import get_manager, stop_manager
from storningsverket.settingsconf import rewrite_block, test_source as run_test_source

CONFIG = """# Min konfiguration
data_dir: data
home:
  name: Fotskal
  lat: 57.70
  lon: 12.40
ais:
  enabled: true   # egen kommentar
"""
SECRET = "sk-test-0123456789abcdef-HEMLIG"


def _client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("STV_CONFIG", str(cfg))
    s = load_settings()
    app = create_app(s)
    app.router.on_startup.clear()
    return TestClient(app), s, cfg


def test_save_mask_remove_key_and_env_fallback(tmp_path, monkeypatch, capsys):
    c, s, cfg = _client(tmp_path, monkeypatch)
    monkeypatch.setattr("storningsverket.ais.aisstream.restart_collector", lambda st: None)
    r = c.get("/api/settings").json()
    assert r["keys"]["aisstream_key"] == {"label": "aisstream.io API-nyckel", "set": False, "origin": "", "env": "AISSTREAM_API_KEY"}
    r = c.post("/api/settings/keys", json={"source": "aisstream", "values": {"aisstream_key": SECRET}})
    assert r.status_code == 200 and r.json()["keys"]["aisstream_key"]["origin"] == "app"
    assert SECRET not in r.text and SECRET not in c.get("/api/settings").text
    assert SECRET not in c.get("/api/config").text and SECRET not in c.get("/api/status").text
    kf = tmp_path / "keys.json"
    assert kf.is_file() and SECRET not in kf.read_text()  # base64 / DPAPI, not plain text
    assert (kf.stat().st_mode & 0o077) == 0
    assert SECRET not in cfg.read_text()
    keystore.clear_cache()
    assert resolve_key(s) == SECRET  # picked up by the aisstream client, no restart
    # environment still works and is reported as such after removal from the app
    monkeypatch.setenv("AISSTREAM_API_KEY", "env-key-xyz")
    assert resolve_key(s) == SECRET  # app key wins
    r = c.post("/api/settings/keys", json={"source": "aisstream", "remove": True}).json()
    assert r["keys"]["aisstream_key"]["origin"] == "env"
    assert resolve_key(s) == "env-key-xyz"
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_key_validation_and_foreign_origin(tmp_path, monkeypatch):
    c, s, _ = _client(tmp_path, monkeypatch)
    assert c.post("/api/settings/keys", json={"source": "x", "values": {}}).status_code == 400
    assert c.post("/api/settings/keys", json={"source": "barentswatch", "values": {"barentswatch_client_id": "a"}}).status_code == 400
    assert c.post("/api/settings/keys", json={"source": "aisstream", "values": {"aisstream_key": "a\nb"}}).status_code == 400
    r = c.post("/api/settings/keys", json={"source": "aisstream", "values": {"aisstream_key": SECRET}}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert c.post("/api/settings/receivers", json={"adsb": {"kind": "beast"}}, headers={"Origin": "http://evil.example"}).status_code == 403


class _FakeWs:
    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def send(self, text):
        self.sent.append(text)

    def recv(self, timeout=None):
        if not self.replies:
            raise TimeoutError
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def close(self):
        pass


def test_test_source_aisstream_ok_and_bad_key(tmp_path, monkeypatch):
    _, s, _ = _client(tmp_path, monkeypatch)
    msg = json.dumps({"MessageType": "PositionReport", "MetaData": {"MMSI": 1}, "Message": {}})
    ok = run_test_source(s, "aisstream", {"aisstream_key": SECRET}, connect=lambda url: _FakeWs([msg, msg, msg]))
    assert ok["ok"] and SECRET not in json.dumps(ok)
    bad = run_test_source(s, "aisstream", {"aisstream_key": SECRET}, connect=lambda url: _FakeWs([json.dumps({"error": f"Api Key {SECRET} is not valid"})]))
    assert not bad["ok"] and SECRET not in json.dumps(bad) and "•••" in bad["detail"]
    closed = run_test_source(s, "aisstream", {"aisstream_key": SECRET}, connect=lambda url: _FakeWs([ConnectionError("closed")]))
    assert not closed["ok"] and "ogiltig" in closed["detail"]
    assert not run_test_source(s, "aisstream", {})["ok"]  # nothing saved, nothing typed


def test_test_source_barentswatch_and_aishub_mocked(tmp_path, monkeypatch):
    _, s, _ = _client(tmp_path, monkeypatch)

    def handler(req: httpx.Request) -> httpx.Response:
        if "barentswatch" in req.url.host:
            body = req.content.decode()
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600}) if "client_secret=ok" in body else httpx.Response(400)
        if req.url.params.get("username") == "medlem":
            return httpx.Response(200, json=[{"ERROR": False}, [{"MMSI": 1}, {"MMSI": 2}]])
        return httpx.Response(200, json=[{"ERROR": True, "ERROR_MESSAGE": "Invalid username medlem2"}])

    cl = httpx.Client(transport=httpx.MockTransport(handler))
    assert run_test_source(s, "barentswatch", {"barentswatch_client_id": "id", "barentswatch_client_secret": "ok"}, client=cl)["ok"]
    assert not run_test_source(s, "barentswatch", {"barentswatch_client_id": "id", "barentswatch_client_secret": "nej"}, client=cl)["ok"]
    assert run_test_source(s, "aishub", {"aishub_username": "medlem"}, client=cl)["detail"].startswith("OK: AISHub svarar (2")
    bad = run_test_source(s, "aishub", {"aishub_username": "medlem2"}, client=cl)
    assert not bad["ok"] and "medlem2" not in bad["detail"]


def test_barentswatch_fetch_filters_area(tmp_path, monkeypatch):
    from storningsverket.ais import keyed

    _, s, _ = _client(tmp_path, monkeypatch)
    keystore.set_key(s, "barentswatch_client_id", "id")
    keystore.set_key(s, "barentswatch_client_secret", "ok")
    keyed.forget_tokens()
    assert keyed.barentswatch_configured(s)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert req.headers["Authorization"] == "Bearer tok"
        return httpx.Response(200, json=[
            {"mmsi": 257918900, "latitude": 59.0, "longitude": 10.5, "name": "INNE", "shipType": 51, "speedOverGround": 3, "trueHeading": 511},
            {"mmsi": 257000001, "latitude": 78.0, "longitude": 15.0, "name": "SVALBARD"},
        ])

    rows = keyed.fetch_barentswatch(s, httpx.Client(transport=httpx.MockTransport(handler)))
    assert [r["name"] for r in rows] == ["INNE"] and rows[0]["source"] == "barentswatch" and rows[0]["heading"] is None


def test_receivers_saved_to_config_with_position_and_applied(tmp_path, monkeypatch):
    """Old two-receiver API still works and lands in the sensors list (ids adsb/ais)."""
    c, s, cfg = _client(tmp_path, monkeypatch)
    try:
        body = {
            "adsb": {"kind": "beast", "host": "127.0.0.1", "port": 1, "position": "egen", "name": "Taket", "lat": "57,71", "lon": 12.45, "alt_m": 120},
            "ais": {"kind": "udp", "host": "127.0.0.1", "port": _free_udp()},
        }
        r = c.post("/api/settings/receivers", json=body)
        assert r.status_code == 200, r.text
        by = {x["id"]: x for x in r.json()["sensors"]}
        assert (by["adsb"]["follows_home"], by["adsb"]["place_name"], by["adsb"]["lat"], by["adsb"]["alt_m"]) == (False, "Taket", 57.71, 120.0)
        assert by["ais"]["follows_home"] and by["ais"]["lat"] == 57.7 and by["ais"]["kind"] == "nmea-udp"
        text = cfg.read_text()
        assert "# egen kommentar" in text and "# Min konfiguration" in text
        d = yaml.safe_load(text)
        assert [x["id"] for x in d["sensors"]] == ["adsb", "ais"] and d["sensors"][0]["position"] == "egen"
        assert d["sensors"][1]["position"] == "hem" and "lat" not in d["sensors"][1]
        mgr = get_manager()
        assert mgr.inputs["adsb"].kind == "beast" and mgr.inputs["adsb"].ref == (57.71, 12.45)
        assert mgr.inputs["ais"].kind == "udp" and mgr.inputs["ais"].ref == (57.7, 12.4)
        s2 = load_settings()
        assert s2.sensors[0].position == "egen" and s2.sensors[0].lat == 57.71 and s2.sensors[1].position == "hem"
        # home moves: the sensor at "samma som pejlplats" follows, the own-position one does not
        assert c.post("/api/home", json={"name": "Visby", "lat": 57.63, "lon": 18.29}).json()["ok"]
        assert mgr.inputs["ais"].ref == (57.63, 18.29) and mgr.inputs["adsb"].ref == (57.71, 12.45)
        st = c.get("/api/status").json()["receivers"]
        assert st["n"] == 2 and {x["id"]: x for x in st["sensors"]}["ais"]["lat"] == 57.63
        assert c.post("/api/settings/receivers", json={"adsb": {"kind": "beast", "position": "egen"}}).status_code == 400
        assert c.post("/api/settings/receivers", json={"adsb": {"kind": "nope"}}).status_code == 400
        assert c.post("/api/settings/receivers", json={"adsb": {"kind": "av"}, "ais": {"kind": "av"}}).status_code == 200
        assert cfg.read_text().count("sensors:") == 1 and "receivers:" not in cfg.read_text()
    finally:
        stop_manager()


def test_rewrite_block_keeps_rest():
    t = "a: 1\nreceivers:\n  adsb:\n    kind: beast\n\n# kommentar\nb: 2\n"
    out = rewrite_block(t, "receivers", "receivers:\n  adsb:\n    kind: sbs\n")
    d = yaml.safe_load(out)
    assert d == {"a": 1, "receivers": {"adsb": {"kind": "sbs"}}, "b": 2} and "# kommentar" in out


def test_receiver_test_endpoint(tmp_path, monkeypatch):
    c, s, _ = _client(tmp_path, monkeypatch)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.close()
    r = c.post("/api/settings/test-receiver", json={"family": "adsb", "input": {"kind": "sbs", "port": port}, "seconds": 1}).json()
    assert not r["ok"] and "nekad" in r["detail"]
    r = c.post("/api/settings/test-receiver", json={"family": "ais", "input": {"kind": "av"}}).json()
    assert not r["ok"]


def _free_udp() -> int:
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.bind(("127.0.0.1", 0))
    p = u.getsockname()[1]
    u.close()
    return p


def test_settings_ui_wiring():
    from pathlib import Path

    static = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    js = (static / "app.js").read_text(encoding="utf-8")
    assert 'id="settings-btn"' in html and 'data-act="settings"' in html and 'id="set-dlg"' in html
    assert "<tr><td>O</td><td>Inställningar" in html and 'id="st-rx"' in html
    assert '"o": "settings"' in js and '"settings": () =>' in js
    # key inputs are masked and never prefilled from the server
    for field in ("aisstream_key", "barentswatch_client_id", "barentswatch_client_secret", "aishub_username"):
        assert f'type="password" data-field="{field}"' in html
    assert html.count('data-rx="position"') == 1 and "SAMMA SOM PEJLPLATS" in html  # template row
