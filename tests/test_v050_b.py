"""v0.5.0 part b: ATC transparency, vessel types incl. military, name labels, sensor reconnect."""
import re
import socket
import threading
import time
from pathlib import Path

import pytest

from storningsverket.lookup import VESSEL_CLASSES, enrich_vessel, vessel_class
from storningsverket.receivers import manager

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "storningsverket" / "static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
UI = (STATIC / "ui40.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")


def test_atc_sectors_half_as_opaque():
    assert '"fill-opacity": 0.06' in UI and '"line-opacity": 0.4' in UI


@pytest.mark.parametrize("code,name,want", [
    (35, "", "military"), (None, "HMS VISBY", "military"), (0, "HSwMS  Härnösand", "military"), (70, "KNM HELGE INGSTAD", "military"),
    (55, "POLIS 1", "authority"), (51, "SAR", "authority"), (70, "HMSHOST", "cargo"), (36, "", "leisure"), (30, "", "fishing"),
])
def test_vessel_class_military(code, name, want):
    assert vessel_class(code, "265000000", name) == want


def test_enrich_uses_name_and_every_class_has_colour_and_button():
    assert enrich_vessel({"ship_type": None, "mmsi": "219000000", "name": "HDMS ABSALON"})["vclass"] == "military"
    for c in VESSEL_CLASSES:
        assert re.search(rf"\b{c}: \"#[0-9a-f]{{6}}\"", APP), c
        assert f'data-act="vs-type-{c}"' in HTML, c
    for lbl in ("LAST", "TANK", "PASSAGERARE", "FISKE", "BOGSER/ARBETE", "SNABBGÅENDE", "SEGEL/FRITID", "MYNDIGHET/SAR/LOTS", "MILITÄRA"):
        assert f'<span class="lbl">{lbl}</span>' in HTML, lbl


def test_labels_button_and_shortcuts():
    assert 'data-act="labels"' in HTML and "<kbd>Shift+N</kbd>" in HTML and "<kbd>Shift+J</kbd>" in HTML
    assert 'if (k === "n" && e.shiftKey) return "labels"' in APP
    assert 'if (k === "j" && e.shiftKey) return "vs-type-cycle"' in APP
    assert 'id: "ac-lbl"' in APP and 'id: "vs-lbl"' in APP
    assert '"owner-filter"' in APP  # civil / military aircraft filter (J) stays


def test_tcp_sensor_reconnects_after_silence(monkeypatch):
    monkeypatch.setattr(manager, "IDLE_S", 1.5)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    port = srv.getsockname()[1]
    accepted = []

    def serve():
        srv.settimeout(10)
        try:
            while len(accepted) < 2:
                c, _ = srv.accept()
                accepted.append(c)  # accept and never send: a half-open feed
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    inp = manager.Input("adsb", {"kind": "sbs", "host": "127.0.0.1", "port": port})
    monkeypatch.setattr(inp.stop_event, "wait", lambda t: inp.stop_event.is_set() or time.sleep(0.2))
    th = threading.Thread(target=inp._run, daemon=True)
    th.start()
    t0 = time.time()
    while len(accepted) < 2 and time.time() - t0 < 8:
        time.sleep(0.1)
    inp.stop_event.set()
    srv.close()
    assert len(accepted) >= 2, "sensor did not reconnect after silence"
