"""v0.3.2: vessels over all of Scandinavia.

Root cause of "only the Baltic": the keyless Norwegian source (Kystverket) sends every
sentence as ``!BSVDM`` (base station) with a tag block; the decoder only accepted ``!AIVDM``,
so Kystverket always gave 0 vessels. Without an aisstream key only Digitraffic (Baltic) was left.
"""

from __future__ import annotations

import re
import socket
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.ais import kystverket as kv
from storningsverket.ais.decode import AisStreamDecoder, split_nmea
from storningsverket.api.main import _ais_sources, create_app
from storningsverket.config import load_settings

# Real Kystverket lines (format as published; positions off Norway)
KV_LINES = [
    r"\s:2573345,c:1682294942*00\!BSVDM,1,1,,B,13mo2<?P05Pm<5rU<oBFGgv62@28,0*04",
    r"\s:2573010,c:1682294943*02\!BSVDM,1,1,,A,33m;7@50P0PHDnvRSn7G4V662DhJ,0*16",
    r"\s:2573345,c:1682294942*00\!BSVDM,2,1,6,B,53m>jk800000hOCK?81LThhTd0000000000000160`942t00000000000000,0*48",
    r"\s:2573345,c:1682294942*00\!BSVDM,2,2,6,B,00000000000,2*38",
]
STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
CONFIG = "data_dir: data\nhome:\n  name: Fotskal\n  lat: 57.70\n  lon: 12.40\n"


def _settings(tmp_path, monkeypatch, extra=""):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(CONFIG + extra, encoding="utf-8")
    monkeypatch.setenv("STV_CONFIG", str(cfg))
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    monkeypatch.delenv("STV_AISSTREAM_KEY", raising=False)
    return load_settings()


def test_any_talker_and_tag_blocks_are_decoded():
    for talker in ("AI", "BS", "AB", "AN", "SA"):
        assert split_nmea(f"!{talker}VDM,1,1,,A,13mo2<?P05Pm<5rU<oBFGgv62@28,0*04")
    assert split_nmea("!AIVDO,1,1,,A,13mo2<?P05Pm<5rU<oBFGgv62@28,0*04")
    assert split_nmea("$GPGGA,1,2,3") is None
    d = AisStreamDecoder()
    out = [d.push_line(x) for x in KV_LINES]
    assert (out[0].mmsi, round(out[0].lat, 3), round(out[0].lon, 3)) == ("257802800", 65.013, 11.619)
    assert out[1].mmsi == "257083200" and 60.3 < out[1].lat < 60.5
    assert out[2] is None and out[3].msg_type == 5 and out[3].name == "WILLIK"


def test_multipart_from_two_base_stations_with_same_id_do_not_mix():
    d = AisStreamDecoder()
    a1, a2 = KV_LINES[2], KV_LINES[3]
    other = r"\s:2573999,c:1682294942*00\!BSVDM,2,1,6,B,53m>jk800000hOCK?81LThhTd0000000000000160`942t00000000000000,0*48"
    assert d.push_line(a1) is None
    assert d.push_line(other) is None  # same id 6, other station: must not overwrite
    m = d.push_line(a2)
    assert m is not None and m.name == "WILLIK"


def _serve(lines, *, repeat=3):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)

    def run():
        c, _ = srv.accept()
        try:
            for _ in range(repeat):
                c.sendall(("\r\n".join(lines) + "\r\n").encode())
                time.sleep(0.2)
            time.sleep(3)
        finally:
            c.close()
            srv.close()

    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1]


def test_kystverket_collector_keeps_vessels_from_live_stream(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch)
    port = _serve(KV_LINES)
    col = kv.KystverketCollector(s, host="127.0.0.1", port=port)
    col.start()
    try:
        for _ in range(50):
            if len(col.snapshot()) >= 2:
                break
            time.sleep(0.1)
        snap = {r["mmsi"]: r for r in col.snapshot()}
        assert set(snap) >= {"257802800", "257083200"}
        assert all(r["source"] == "kystverket" for r in snap.values())
        assert col.status()["connected"] and col.status()["n_messages"] >= 3
    finally:
        col.stop()


def test_kystverket_unreachable_reports_swedish_error(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch)

    def refuse(addr, t):
        raise ConnectionRefusedError()

    col = kv.KystverketCollector(s, connect=refuse)
    col.start()
    try:
        for _ in range(30):
            if col.last_error:
                break
            time.sleep(0.05)
        assert col.last_error == "anslutning nekad" and not col.connected
    finally:
        col.stop()


def test_ingest_uses_live_kystverket_snapshot(tmp_path, monkeypatch):
    from storningsverket.ais import ingest

    s = _settings(tmp_path, monkeypatch, "ais:\n  digitraffic: false\n  kystverket: true\n")
    port = _serve(KV_LINES)
    col = kv.start_collector(s, host="127.0.0.1", port=port)
    try:
        for _ in range(50):
            if col.snapshot():
                break
            time.sleep(0.1)
        res = ingest.ingest_ais_once(s)
        assert re.search(r"kystverket:[1-9]", res["source"]) and res["n_vessels"] >= 2
    finally:
        kv.stop_collector()


def test_source_status_and_hint(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch)
    kv.stop_collector()
    run = {"source": "digitraffic:943+kystverket:0", "error": "kystverket: ingen kontakt (tidsgräns)"}
    r = _ais_sources(s, run)
    by = {x["id"]: x for x in r["sources"]}
    assert by["digitraffic"]["state"] == "ok" and by["digitraffic"]["n"] == 943
    assert by["kystverket"]["state"] == "bad" and "tidsgräns" in by["kystverket"]["detail"]
    assert by["aisstream"]["state"] == "off" and "nyckel" in by["aisstream"]["detail"]
    assert r["hint"].startswith("Bara Östersjön")
    r = _ais_sources(s, {"source": "digitraffic:943+kystverket:800", "error": None})
    assert r["hint"].startswith("Västkusten") and {x["id"]: x for x in r["sources"]}["kystverket"]["state"] == "ok"
    monkeypatch.setenv("AISSTREAM_API_KEY", "x" * 40)
    r = _ais_sources(s, {"source": "digitraffic:943+kystverket:800+aisstream:3000", "error": None})
    a = {x["id"]: x for x in r["sources"]}["aisstream"]
    assert a["state"] in ("bad", "warn", "ok") and "x" * 40 not in str(r)


def test_status_endpoint_has_sources_without_secrets(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch)
    app = create_app(s)
    app.router.on_startup.clear()
    monkeypatch.setenv("AISSTREAM_API_KEY", "hemlig-nyckel-123456")
    j = TestClient(app).get("/api/status").json()
    assert [x["id"] for x in j["ais"]["sources"]][:3] == ["digitraffic", "kystverket", "aisstream"]
    assert "hemlig-nyckel-123456" not in str(j)


def test_ui_has_ais_source_indicator():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="st-ais"' in html and 'id="ais-src-list"' in html and 'id="ais-hint"' in html
    assert "function paintAisSources" in js and "AIS BARA ÖSTERSJÖN" in js


def test_aisstream_waits_for_slow_handshake_and_reports_connecting(tmp_path, monkeypatch):
    """aisstream.io answered the upgrade after 13–36 s (2026-11-30); v0.3.1 gave up at 15 s."""
    from storningsverket.ais import aisstream

    assert aisstream.OPEN_TIMEOUT_S >= 60
    s = _settings(tmp_path, monkeypatch)
    monkeypatch.setenv("AISSTREAM_API_KEY", "k" * 40)
    gate = threading.Event()

    class WS:
        def send(self, m):
            pass

        def recv(self, timeout=None):
            time.sleep(0.05)
            raise TimeoutError

        def close(self):
            pass

    def slow_connect(url):
        gate.wait(5)
        return WS()

    col = aisstream.AisStreamCollector(s, connect=slow_connect)
    col.start()
    try:
        time.sleep(0.2)
        st = col.status()
        assert st["connecting"] and st["attempts"] == 1 and not st["connected"]
        r = _ais_sources(s, {"source": "digitraffic:900", "error": None})
        a = {x["id"]: x for x in r["sources"]}["aisstream"]
        assert a["state"] == "off" or "ansluter" in a["detail"] or a["state"] in ("warn", "bad")
        gate.set()
        for _ in range(40):
            if col.connected:
                break
            time.sleep(0.05)
        assert col.connected and col.status()["handshake_s"] is not None
    finally:
        col.stop()
        gate.set()


def test_split_view_shares_ground_scale():
    """DELAD: MapLibre (512 px tiles) and Leaflet (256 px) need zoom + 1 for the same scale."""
    alt = (STATIC / "alt-view.js").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "const Z_OFF = 1;" in alt and "zoomSnap: 0" in alt
    assert "stv.map.getZoom() + Z_OFF" in alt and "altMap.getZoom() - Z_OFF" in alt
    assert 'map.on("move"' in js and "syncFromC2" in js
