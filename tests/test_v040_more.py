"""v0.4.0: generic own AIS, feed toggles, F3 ellipse, Swedish method text, UI wiring."""

import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"


def test_generic_ais_shapes():
    from storningsverket.ais.generic import records_from_payload

    src = "egen:ais-http@x"
    a = records_from_payload([{"mmsi": 265000001, "lat": 58.0, "lon": 11.0, "speed": 10, "name": "A"}], src)
    b = records_from_payload({"vessels": [{"MMSI": "265000002", "LATITUDE": 1}]}, src)
    c = records_from_payload({"type": "FeatureCollection", "features": [
        {"type": "Feature", "mmsi": 265000003, "geometry": {"type": "Point", "coordinates": [11.5, 58.5]}, "properties": {"sog": 3}}]}, src)
    d = records_from_payload({"MetaData": {"MMSI": 265000004, "ShipName": "B", "latitude": 57.0, "longitude": 12.0},
                              "Message": {"PositionReport": {"UserID": 265000004, "Latitude": 57.0, "Longitude": 12.0, "Sog": 102.3}}}, src)
    e = records_from_payload([{"ERROR": False}, [{"MMSI": 265000005, "LATITUDE": 34800000, "LONGITUDE": 6600000}]], src)
    assert a[0]["mmsi"] == "265000001" and a[0]["sog"] == 10 and a[0]["source"] == src
    assert b == []
    assert c[0]["lat"] == 58.5 and c[0]["lon"] == 11.5
    assert d[0]["mmsi"] == "265000004" and d[0]["sog"] is None
    assert abs(e[0]["lat"] - 58.0) < 1e-6 and abs(e[0]["lon"] - 11.0) < 1e-6


def test_feed_toggles_persist(tmp_path):
    from storningsverket.config import Settings
    from storningsverket.feeds import FEED_IDS, is_on, set_feed, status

    s = Settings()
    s.data_dir = tmp_path
    assert all(is_on(s, f) for f in FEED_IDS)
    set_feed(s, "digitraffic", False)
    assert not is_on(s, "digitraffic") and is_on(s, "kystverket")
    assert {x["id"]: x["on"] for x in status(s)}["digitraffic"] is False
    assert json.loads((tmp_path / "feeds.json").read_text())["digitraffic"] is False


def test_paused_ais_feed_is_skipped(tmp_path, monkeypatch):
    from storningsverket.ais import ingest as ai
    from storningsverket.config import Settings
    from storningsverket.feeds import set_feed

    s = Settings()
    s.data_dir = tmp_path
    s.ais.kystverket = False
    called = []
    monkeypatch.setattr(ai, "fetch_digitraffic", lambda settings: called.append(1) or [])
    set_feed(s, "digitraffic", False)
    res = ai.ingest_ais_once(s)
    assert called == [] and not any(u.startswith("digitraffic") for u in res["used"])
    set_feed(s, "digitraffic", True)
    ai.ingest_ais_once(s)
    assert called == [1]


def test_feeds_api(tmp_path):
    from fastapi.testclient import TestClient

    from storningsverket.api.main import create_app
    from storningsverket.config import Settings

    s = Settings()
    s.data_dir = tmp_path
    app = create_app(s)
    c = TestClient(app)
    feeds = c.get("/api/feeds").json()["feeds"]
    assert {f["id"] for f in feeds} >= {"adsb", "digitraffic", "kystverket", "aisstream", "aishub", "egna", "osint"}
    r = c.post("/api/feeds/osint", json={"on": False}).json()
    assert r["ok"] and {f["id"]: f["on"] for f in r["feeds"]}["osint"] is False
    assert c.get("/api/osint").json().get("paused") is True
    assert c.post("/api/feeds/nope", json={"on": False}).status_code == 404
    assert c.post("/api/feeds/osint", json={"on": True}, headers={"Origin": "http://evil.example"}).status_code == 403


def test_f3_oriented_ellipse():
    from storningsverket.localize.ellipse import ellipse_from_cells

    cells = []
    for i in range(-10, 11):
        for j in range(-3, 4):
            # elongated along north-east
            lat = 58.0 + (i + j) * 0.01
            lon = 12.0 + (i - j) * 0.02
            cells.append({"lat": lat, "lon": lon, "p": 1.0})
    el = ellipse_from_cells(cells)
    assert el and el["a90_km"] > el["b90_km"] > 0 and el["a50_km"] < el["a90_km"]
    assert 20 < el["bearing_deg"] < 80  # major axis towards north-east


def test_localisation_text_is_swedish():
    from storningsverket.localize import horizon, nls

    for mod in (horizon, nls):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        notes = re.findall(r'"note": "([^"]+)"', src)
        assert notes
        for n in notes:
            assert not re.search(r"\b(the|of|for|not|inspired|reproduction|least-squares)\b", n, re.I), n
            assert "Liu" not in n and "Schäfer" not in n and "NAVIGATION" not in n
    js = (STATIC / "ui40.js").read_text(encoding="utf-8")
    assert '["NLS", data.nls]' not in js


def test_reglage_has_feed_section_and_new_keys():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for fid in ("adsb", "digitraffic", "kystverket", "aisstream", "aishub", "barentswatch", "egna", "osint"):
        assert f'data-act="feed-{fid}"' in html and f'"feed-{fid}": () =>' in js
    assert 'data-act="layer-pairwise"' in html and '"ä": "layer-pairwise"' in js
    assert 'data-act="sound"' in html and '"ö": "sound"' in js
    assert 'data-act="wizard"' in html
    for k in ("Ä", "Ö", "Shift+R", "Shift+C", "Shift+L", "Shift+G"):
        assert f"<tr><td>{k}</td>" in html, k
    assert 'id="alt-flagged"' in html and "<td>Å</td>" not in html.split('id="alt-flagged"')[1].split("</table>")[0]


def test_links_are_themed():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    js = (STATIC / "ui40.js").read_text(encoding="utf-8")
    assert "a.ext-link" in css and "text-decoration: none" in css.split("a.ext-link", 1)[1][:400]
    assert ">länk</a>" not in js and "function extLink" in js


def test_navtex_sjofartsverket_page_baltic_wide():
    from storningsverket.osint.navtex import parse_sjv_html

    html = """<h5>Sydv&#xE4;stra &#xD6;stersj&#xF6;n</h5><p> 120912 UTC OCT <br /><b>BALTIC SEA NAV VARN 030/26</b>
    <span>SÖDRA, SYDÖSTRA, MELLERSTA OCH NORRA ÖSTERSJÖN, FINSKA VIKEN. STÖRNINGAR OBSERVERADE PÅ GNSS, AIS, RADAR OCH DGPS.</span></p>
    <h5>Finska viken</h5><p> 120912 UTC OCT <br /><b>BALTIC SEA NAV VARN 030/26</b>
    <span>SÖDRA, SYDÖSTRA, MELLERSTA OCH NORRA ÖSTERSJÖN, FINSKA VIKEN. STÖRNINGAR OBSERVERADE PÅ GNSS, AIS, RADAR OCH DGPS.</span></p>
    <h5>Södra Östersjön</h5><p> 030848 UTC DEC <b>POLISH NAV WARN 326/26</b> SOUTHERN BALTIC. DUE TO MILITARY EXERCISES ZONE IS CLOSED.</p>
    <h5>Skagerrak</h5><p>Inga aktiva varningar i området</p>"""
    tips = parse_sjv_html(html)
    assert len(tips) == 2
    assert tips[0]["title"].startswith("BALTIC SEA NAV VARN 030/26") and tips[0]["areas"] == ["Sydvästra Östersjön", "Finska viken"]
    assert all(t["tip"] for t in tips)


def test_notam_fetch_all_firs_with_mock():
    import json as _json

    import httpx

    from storningsverket.notam import fetch as nf

    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
        fir = form["designatorsForLocation"]
        seen.append(fir)
        msg = (f"A0001/26 NOTAMN\r\nQ) {fir}/QXXXX/IV/BO/E/000/999/5900N02400E999\r\nA) {fir} B) 2611010000 C) 2701010000\r\n"
               "E) GNSS SIGNAL INTERFERENCE CAN BE EXPECTED.")
        return httpx.Response(200, text=_json.dumps({"notamList": [{"icaoMessage": msg}], "totalNotamCount": 1}))

    nf._last.clear()
    res = nf.fetch_all(http=httpx.Client(transport=httpx.MockTransport(handler)), force=True)
    assert set(seen) == {"ESAA", "ENOR", "EFIN", "EKDK", "EETT", "EVRR", "EYVL", "EPWW", "UMKK"}
    assert len(res["notams"]) == 9 and all(n["gnss_related"] and n["start"] == "2026-11-01T00:00:00Z" for n in res["notams"])
