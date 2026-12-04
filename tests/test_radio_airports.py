"""FLYGPLATSER (RADIO): station metadata from Flygradio Live, positions from OurAirports."""
import re
from pathlib import Path

from storningsverket.radio.airports import geojson, parse_streams

PAGE = '''<script>
const streams = [
  { id: 1,  statsKey: "Landvetter_TWR", mountKey: "landvetter_twr", name: "Göteborg Landvetter", icao: "TWR / ESGG", freq: "118.600", url: "/live/landvetter_twr.mp3" },
  { id: 18, statsKey: "Satenas_TWR", mountKey: "satenas_twr", name: "Såtenäs F7 TWR", icao: "TWR / ESIB", freq: "128.200", url: "/live/x.mp3" },
  { id: 40, statsKey: "K", mountKey: "karlstad_twr", name: "Karlstad TWR", icao: "TWR / ESPE", freq: "119.450", url: "/live/y.mp3" },
  { id: 36, statsKey: "K2", mountKey: "skovde_119_45", name: "Karlstad TWR", icao: "TWR / ESOK", freq: "119.450", url: "/live/z.mp3" },
  { id: 29, statsKey: "T", mountKey: "gbg_control_test", name: "Göteborg Control", icao: "TEST / 130m ö.h.", freq: "124.675", url: "/live/t.mp3" },
  { id: 51, statsKey: "M", mountKey: "marin", name: "Marin Ch 01", icao: "MARIN / 156.050", freq: "156.050", url: "/live/m.mp3" },
];
</script>'''


class _S:
    def __init__(self, d):
        self.data_dir = d


def test_parse_streams_only_icao_entries_no_audio_urls():
    st = parse_streams(PAGE)
    # "Karlstad TWR" tagged ESPE (Vidsel) on the site is corrected to ESOK
    assert {s["icao"] for s in st} == {"ESGG", "ESIB", "ESOK"}
    assert all("url" not in s and "mp3" not in str(s) for s in st)


def test_geojson_positions_kind_and_dedupe(tmp_path, monkeypatch):
    import storningsverket.radio.airports as ra

    monkeypatch.setattr(ra, "stations", lambda settings, **kw: {"stations": parse_streams(PAGE), "source": "test", "fetched": 1})
    g = geojson(_S(tmp_path))
    by = {f["properties"]["icao"]: f for f in g["features"] if f["properties"]["stream"]}
    assert set(by) == {"ESGG", "ESIB", "ESOK"}  # Karlstad listed under ESPE (Vidsel) is not placed at Vidsel
    assert by["ESIB"]["properties"]["freqs"][0]["key"] == "satenas_twr"
    assert by["ESIB"]["properties"]["kind"] == "militär" and by["ESGG"]["properties"]["kind"] == "civil"
    lon, lat = by["ESGG"]["geometry"]["coordinates"]
    assert abs(lat - 57.66) < 0.05 and abs(lon - 12.28) < 0.05
    assert by["ESGG"]["properties"]["freqs"][0]["freq"] == "118.600"
    assert by["ESGG"]["properties"]["listen_url"].startswith("https://flygradiolive.se")


def test_offline_snapshot_and_ui_toggle(tmp_path):
    g = geojson(_S(tmp_path), offline=True)
    assert len(g["features"]) >= 10
    root = Path(__file__).resolve().parents[1] / "src/storningsverket/static"
    html = (root / "index.html").read_text(encoding="utf-8")
    assert 'data-act="layer-radio"' in html and ">FLYGPLATSER<" in html and 'id="rad-player"' in html
    js = (root / "app.js").read_text(encoding="utf-8")
    assert '"layer-radio"' in js and 'k === "f" && e.shiftKey' in js


def test_prefs_on_by_default_and_resolve_gated(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import storningsverket.radio.airports as ra
    from storningsverket.api.main import create_app
    from storningsverket.config import Settings

    s = Settings()
    s.data_dir = tmp_path
    s.database = tmp_path / "stv.sqlite"
    c = TestClient(create_app(s))
    assert c.get("/api/prefs").json()["radio_player"] is True  # in-app MOTTAGARE is the default from v0.4.0
    c.post("/api/prefs", json={"radio_player": False}, headers={"Origin": "http://testserver"})
    # off (explicit choice): no stream address is handed out
    r = c.get("/api/radio/resolve", params={"icao": "ESGG", "freq": "118.600"})
    assert r.status_code == 403
    # on: resolved from the (mocked) Flygradio Live page at click time
    page = PAGE

    class _R:
        text = page
        def raise_for_status(self):
            return None

    class _H:
        def get(self, url):
            assert url == ra.SITE
            return _R()
        def close(self):
            pass

    monkeypatch.setattr(ra.httpx, "Client", lambda *a, **k: _H())
    assert c.post("/api/prefs", json={"radio_player": True}, headers={"Origin": "http://testserver"}).json()["radio_player"] is True
    d = c.get("/api/radio/resolve", params={"icao": "ESGG", "freq": "118.600"}).json()
    assert d["ok"] and d["url"] == "https://flygradiolive.se/live/landvetter_twr.mp3"
    assert c.get("/api/radio/resolve", params={"freq": "999.999"}).json()["ok"] is False
    # back off
    c.post("/api/prefs", json={"radio_player": False}, headers={"Origin": "http://testserver"})
    assert c.get("/api/radio/resolve", params={"freq": "118.600"}).status_code == 403


def test_no_stream_urls_shipped():
    """No list of stream URLs is shipped. Since round 4 (owner-approved local pass-through) the only
    stream URL patterns are Flygradio Live's public mount scheme, built from a station key at click time."""
    root = Path(__file__).resolve().parents[1] / "src/storningsverket"
    for f in list((root / "static").glob("*.js")) + [root / "radio/airports.py"]:
        txt = f.read_text(encoding="utf-8").replace('url.startswith("/")', "")
        allowed = ['"https://flygradiolive.se/live/" + st.key + ".mp3"', 'relayBase + "/live/" + key + ".mp3"', r"/flygradiolive\.se\/live\/([a-z0-9_]+)\.mp3/", '" + RADIO_MAX + "']
        for a in allowed:
            txt = txt.replace(a, "")
        assert "/live/" not in txt, f
        assert not re.search(r"flygradiolive\.se/live/[a-z0-9_]+\.mp3", txt), f
