"""v0.3.3: any number of sensors (``sensors:`` list), migration from v0.3.1/0.3.2, N concurrent feeds."""

from __future__ import annotations

import importlib.util
import socket
import threading
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import SensorConfig, Settings, load_settings
from storningsverket.receivers.manager import ReceiverError, Receivers, get_manager, stop_manager, validate_sensors
from storningsverket.settingsconf import persist_migration

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "storningsverket" / "static"


def _sim():
    spec = importlib.util.spec_from_file_location("sim_sensors", ROOT / "scripts" / "sim_sensors.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


OLD_CONFIG = """# Min konfiguration (v0.3.2)
home:
  name: Fotskäl
  lat: 57.7
  lon: 12.4
receivers:
  adsb:
    kind: beast
    host: "192.168.1.20"
    port: 30005
    url: ""
    position: egen   # hem = samma som pejlplatsen (följer den), egen = egen sensorplats nedan
    name: "Taket"
    lat: 57.71
    lon: 12.45
    alt_m: 120
  ais:
    kind: udp
    host: "0.0.0.0"
    port: 10110
    url: ""
    position: hem   # hem = samma som pejlplatsen (följer den), egen = egen sensorplats nedan
# egen kommentar som ska finnas kvar
adsb:
  poll_seconds: 3600
"""


def _cfg(tmp_path, monkeypatch, text: str):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(text, encoding="utf-8")
    monkeypatch.setenv("STV_CONFIG", str(cfg))
    monkeypatch.setenv("STV_DATA_DIR", str(tmp_path / "data"))
    return cfg


def test_old_receivers_block_is_migrated_without_loss(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, OLD_CONFIG)
    s = load_settings()
    assert s.sensors_migrated and [x.id for x in s.sensors] == ["adsb", "ais"]
    a, v = s.sensors
    assert (a.kind, a.host, a.port, a.position, a.place_name, a.lat, a.lon, a.alt_m) == ("beast", "192.168.1.20", 30005, "egen", "Taket", 57.71, 12.45, 120.0)
    assert (v.kind, v.host, v.port, v.position) == ("nmea-udp", "0.0.0.0", 10110, "hem")
    bak = persist_migration(s)
    assert bak and Path(bak).read_text(encoding="utf-8") == OLD_CONFIG  # untouched backup
    text = cfg.read_text(encoding="utf-8")
    d = yaml.safe_load(text)
    assert "receivers" not in d and len(d["sensors"]) == 2 and d["adsb"]["poll_seconds"] == 3600
    assert "# egen kommentar som ska finnas kvar" in text and "# Min konfiguration" in text
    s2 = load_settings()
    assert not s2.sensors_migrated
    assert [(x.id, x.kind, x.host, x.port, x.position, x.place_name, x.lat, x.lon, x.alt_m) for x in s2.sensors] == [
        (x.id, x.kind, x.host, x.port, x.position, x.place_name, x.lat, x.lon, x.alt_m) for x in s.sensors]
    assert persist_migration(s2) is None  # once only


def test_migration_runs_at_app_start(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, OLD_CONFIG.replace("kind: beast", "kind: sbs").replace('"192.168.1.20"', '"127.0.0.1"').replace("30005", "1"))
    s = load_settings()
    app = create_app(s)
    starters = [f for f in app.router.on_startup if f.__name__ == "_startup"]
    assert starters
    # run only the migration part (no network threads in tests)
    from storningsverket.settingsconf import persist_migration as pm

    pm(s)
    d = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert [x["kind"] for x in d["sensors"]] == ["sbs", "nmea-udp"]


def test_empty_and_av_only_old_config_needs_no_migration(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch, "receivers:\n  adsb:\n    kind: av\n  ais:\n    kind: av\n")
    s = load_settings()
    assert s.sensors == [] and not s.sensors_migrated


def test_sensor_list_validation():
    out = validate_sensors([{"kind": "beast"}, {"kind": "tcp", "port": 10110}, {"kind": "json"}, {"kind": "av", "name": "Reserv"}])
    assert [x["kind"] for x in out] == ["beast", "nmea-tcp", "json", "av"]
    assert len({x["id"] for x in out}) == 4 and out[0]["port"] == 30005 and out[2]["url"].endswith("aircraft.json")
    # same id twice -> made unique
    out = validate_sensors([{"id": "a", "kind": "sbs"}, {"id": "a", "kind": "sbs"}])
    assert [x["id"] for x in out] == ["a", "a-2"]
    with pytest.raises(ReceiverError, match="Sensor 2"):
        validate_sensors([{"kind": "sbs"}, {"kind": "nope"}])
    with pytest.raises(ReceiverError, match="UDP-port 10110"):
        validate_sensors([{"kind": "nmea-udp", "port": 10110}, {"kind": "nmea-udp", "port": 10110}])
    with pytest.raises(ReceiverError, match="latitud"):
        validate_sensors([{"kind": "sbs", "position": "egen"}])
    # many sensors are fine
    assert len(validate_sensors([{"kind": "sbs", "port": 40000 + i} for i in range(60)])) == 60


class _Tcp:
    def __init__(self):
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.clients: list[socket.socket] = []
        threading.Thread(target=self._acc, daemon=True).start()

    def _acc(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.clients.append(c)

    def send(self, data: bytes):
        for c in list(self.clients):
            try:
                c.sendall(data)
            except OSError:
                self.clients.remove(c)

    def close(self):
        for c in self.clients:
            c.close()
        self.srv.close()


def _free_udp() -> int:
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.bind(("127.0.0.1", 0))
    p = u.getsockname()[1]
    u.close()
    return p


def test_five_concurrent_fake_feeds_3_sbs_2_nmea():
    """3 SBS + 1 NMEA TCP + 1 NMEA UDP at once; every target carries its own sensor's tag; an
    aircraft heard by two SBS sensors is one target with both tags."""
    sim = _sim()
    sbs = [_Tcp() for _ in range(3)]
    ais_tcp = _Tcp()
    uport = _free_udp()
    st = Settings()
    st.sensors = [SensorConfig(id=f"sbs{i}", name=f"SBS {i}", kind="sbs", port=s.port) for i, s in enumerate(sbs)]
    st.sensors += [SensorConfig(id="aist", name="AIS TCP", kind="nmea-tcp", port=ais_tcp.port),
                   SensorConfig(id="aisu", name="AIS UDP", kind="nmea-udp", port=uport),
                   SensorConfig(id="off", name="Reserv", kind="av")]
    mgr = Receivers(st)
    mgr.apply()
    try:
        assert set(mgr.inputs) == {"sbs0", "sbs1", "sbs2", "aist", "aisu"}  # AV sensor: no thread
        for _ in range(50):
            if all(s.clients for s in sbs) and ais_tcp.clients:
                break
            time.sleep(0.05)
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for k in range(3):
            for i, s in enumerate(sbs):
                lines = sim.Simulator._sbs_lines({"hex": f"4af{i}0{k}", "flight": f"SIM{i}{k}", "lat": 57.1 + i * 0.1, "lon": 12.0 + k * 0.1, "alt": 9000, "gs": 250, "track": 90})
                if i in (0, 1) and k == 0:  # same aircraft heard by sensor 0 and 1
                    lines += sim.Simulator._sbs_lines({"hex": "4afaaa", "flight": "SHARED", "lat": 57.5, "lon": 12.5, "alt": 10000, "gs": 300, "track": 10})
                s.send(("\r\n".join(lines) + "\r\n").encode())
            ais_tcp.send(("\r\n".join(sim.ais_position(265990100 + k, 57.6, 11.7 + k * 0.01, 10, 90, 90, (1, 2, 3)[k])) + "\r\n").encode())
            tx.sendto(("\r\n".join(sim.ais_position(265990200 + k, 57.9, 11.4 + k * 0.01, 5, 180, 180, 18)) + "\r\n").encode(), ("127.0.0.1", uport))
        ais_tcp.send(("\r\n".join(sim.ais_static5(265990100, "SIM ETT", "SIMX1", 70, "GOTEBORG")) + "\r\n").encode())
        tx.sendto(("\r\n".join(sim.ais_static24(265990200, "SIM TVA", "SIMX2", 37)) + "\r\n").encode(), ("127.0.0.1", uport))
        tx.close()
        for _ in range(60):
            if len(mgr.aircraft()) >= 10 and len(mgr.vessels()) >= 6:
                break
            time.sleep(0.1)
        ac = {a["hex"]: a for a in mgr.aircraft()}
        assert len(ac) == 10
        assert ac["4af000"]["_src"] == "egen:sbs@sbs0" and ac["4af201"]["_src"] == "egen:sbs@sbs2"
        assert set(ac["4afaaa"]["_src"].split("+")) == {"egen:sbs@sbs0", "egen:sbs@sbs1"}
        vs = {v["mmsi"]: v for v in mgr.vessels()}
        assert len(vs) == 6
        assert vs["265990100"]["source"] == "egen:nmea-tcp@aist" and vs["265990100"]["name"] == "SIM ETT"
        assert vs["265990200"]["source"] == "egen:nmea-udp@aisu" and vs["265990200"]["name"] == "SIM TVA" and vs["265990200"]["callsign"] == "SIMX2"
        stat = mgr.status()
        assert stat["n"] == 6 and stat["n_on"] == 5 and stat["n_receiving"] == 5
        rows = {r["id"]: r for r in stat["sensors"]}
        assert rows["sbs1"]["targets"] == 4 and rows["aisu"]["targets"] == 3 and not rows["off"]["enabled"]
        # remove one sensor: only that reader stops, the others keep their connection
        keep = {k: v for k, v in mgr.inputs.items()}
        st.sensors = [x for x in st.sensors if x.id != "sbs2"]
        mgr.apply()
        assert "sbs2" not in mgr.inputs and keep["sbs2"].stop_event.is_set()
        assert all(mgr.inputs[k] is keep[k] for k in ("sbs0", "sbs1", "aist", "aisu"))
    finally:
        mgr.stop()
        for s in sbs:
            s.close()
        ais_tcp.close()


def test_simulator_beast_frames_decode():
    """The simulator's BEAST output is real Mode S: CRC, CPR, NIC 0 for the jammed area."""
    from storningsverket.receivers.modes import Tracker
    from storningsverket.receivers.streams import BeastParser

    sim = _sim()
    t = Tracker(ref=(58.28, 12.29))
    p = BeastParser()
    for a in (sim.Aircraft("4af201", "SIMT101", 58.28, 12.29, 20, 12000, 300), sim.Aircraft("4af280", "SIMJ300", 58.43, 11.95, 2, 9000, 150, low_nic=True)):
        s = a.state()
        tc = 18 if a.low_nic else 11
        data = b"".join(sim.beast_frame(sim.df17(a.icao, m)) for m in (
            sim.me_ident(a.callsign), sim.me_opstatus(0 if a.low_nic else 9), sim.me_position(s["lat"], s["lon"], s["alt"], False, tc),
            sim.me_position(s["lat"], s["lon"], s["alt"], True, tc), sim.me_velocity(s["gs"], s["track"])))
        for msg in p.feed(data):
            assert t.feed(msg)
        got = t.ac[a.icao]
        assert got["flight"] == a.callsign and abs(got["lat"] - s["lat"]) < 1e-3 and abs(got["lon"] - s["lon"]) < 1e-3
        assert got["nic"] == (0 if a.low_nic else 8) and got["nac_p"] == (0 if a.low_nic else 9) and got["alt_baro"] == s["alt"]
    assert t.n_bad_crc == 0


def _client(tmp_path, monkeypatch, text="home:\n  name: Fotskäl\n  lat: 57.7\n  lon: 12.4\nadsb:\n  poll_seconds: 3600\n"):
    cfg = _cfg(tmp_path, monkeypatch, text)
    s = load_settings()
    app = create_app(s)
    app.router.on_startup.clear()
    return TestClient(app), s, cfg


def test_api_add_remove_many_sensors(tmp_path, monkeypatch):
    c, s, cfg = _client(tmp_path, monkeypatch)
    try:
        d = c.get("/api/settings").json()
        assert d["sensor_config"] == [] and d["sensors"] == []
        body = [{"name": f"S{i}", "kind": "sbs", "port": 1} for i in range(3)] + [{"name": "AIS", "kind": "nmea-udp", "port": _free_udp()}]
        r = c.post("/api/settings/sensors", json={"sensors": body})
        assert r.status_code == 200, r.text
        j = r.json()
        ids = [x["id"] for x in j["sensor_config"]]
        assert len(ids) == 4 and len(set(ids)) == 4 and [x["name"] for x in j["sensors"]] == ["S0", "S1", "S2", "AIS"]
        assert set(get_manager().inputs) == set(ids)
        assert len(yaml.safe_load(cfg.read_text())["sensors"]) == 4
        # remove the second one
        r = c.post("/api/settings/sensor-remove", json={"id": ids[1]})
        assert r.status_code == 200 and [x["id"] for x in r.json()["sensor_config"]] == [ids[0], ids[2], ids[3]]
        assert ids[1] not in get_manager().inputs
        assert c.post("/api/settings/sensor-remove", json={"id": "nope"}).status_code == 400
        assert c.post("/api/settings/sensor-remove", json={"id": ids[0]}, headers={"Origin": "http://evil.example"}).status_code == 403
        # status bar data
        st = c.get("/api/status").json()["receivers"]
        assert st["n"] == 3 and st["n_on"] == 3
        # test a list-form sensor
        r = c.post("/api/settings/test-receiver", json={"list": True, "input": {"kind": "sbs", "port": 1}}).json()
        assert not r["ok"] and "nekad" in r["detail"]
        # bad list
        assert c.post("/api/settings/sensors", json={"sensors": [{"kind": "x"}]}).status_code == 400
        assert c.post("/api/settings/sensors", json={"sensors": "nej"}).status_code == 400
        # all removed -> empty list written
        r = c.post("/api/settings/sensors", json={"sensors": []})
        assert r.json()["sensor_config"] == [] and yaml.safe_load(cfg.read_text())["sensors"] == []
    finally:
        stop_manager()


def test_multi_sensor_ui_wiring():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    alt = (STATIC / "alt-view.js").read_text(encoding="utf-8")
    assert 'id="sn-list"' in html and 'id="sn-add"' in html and 'id="sn-row-tpl"' in html and "LÄGG TILL SENSOR" in html
    tpl = html[html.index('id="sn-row-tpl"'):html.index("</template>")]
    for k in ('data-rx="name"', 'data-rx="kind"', 'data-rx="host"', 'data-rx="port"', 'data-rx="position"', 'data-rx="place_name"',
              'data-rx="lat"', 'data-rx="lon"', 'data-rx="alt_m"', 'data-ract="center"', 'data-ract="test"', 'data-ract="remove"', 'data-ract="remove-yes"'):
        assert k in tpl, k
    for kind in ("beast", "sbs", "json", "nmea-tcp", "nmea-udp", "av"):
        assert f'value="{kind}"' in tpl
    # one row to start with, unlimited rows, confirm before delete, keyboard paths
    assert "if (!list.length) addSensorRow(null)" in js and "/api/settings/sensors" in js and "/api/settings/sensor-remove" in js
    assert 'e.altKey && (e.key === "n"' in js and '"m": "map-menu"' in js and 'data-act="map-menu"' in html
    assert "NY ${TERMS.sensor} HÄR" in js and "data-ctx-sid" in js and "ArrowRight" in js
    assert "fmtSource" in js and "sensorLabels" in alt
