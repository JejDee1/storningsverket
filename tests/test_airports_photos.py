"""v0.4.0: airports always on, the largest non-stream airports, player default, aircraft photos."""
import json
import re
from pathlib import Path

import httpx

from storningsverket import photos, prefs
from storningsverket.radio import airports as ra
from storningsverket.radio.major import MAJOR

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "storningsverket" / "static"
UI40 = (STATIC / "ui40.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")

PAGE = (ROOT / "tests" / "test_radio_airports.py").read_text(encoding="utf-8").split("PAGE = '''")[1].split("'''")[0]
PAGE = PAGE.replace("];", '''  { id: 50, statsKey: "S", mountKey: "ska_edeby_twr", name: "Skå-Edeby TWR", icao: "TWR / ESKS", freq: "123.200", url: "/live/s.mp3" },
  { id: 6,  statsKey: "G", mountKey: "gbg_kontroll", name: "Göteborg Control", icao: "South Sector", freq: "124.675", url: "/live/g.mp3" },
  { id: 22, statsKey: "A", mountKey: "sweden_control_acc", name: "Sweden Control ACC", icao: "ACC / EN-ROUTE", freq: "124.405", url: "/live/a.mp3" },
];''')


class _S:
    def __init__(self, d):
        self.data_dir = d


def _geo(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, "stations", lambda settings, **kw: {"stations": ra.parse_streams(PAGE), "all": ra.parse_all(PAGE), "source": "t", "fetched": 1})
    return ra.geojson(_S(tmp_path))


def test_airport_count_and_required_icaos(tmp_path, monkeypatch):
    g = _geo(tmp_path, monkeypatch)
    by = {f["properties"]["icao"]: f["properties"] for f in g["features"]}
    assert len(by) >= 110 and not g["missing"]
    for icao in ("ESSA", "ESIB", "ESDF", "ESPA", "ESCF", "ESIA", "ENGM", "ENBR", "EFHK", "EKCH", "EETN", "EVRA", "EYVI",
                 "EPWA", "EPGD", "EPKK", "UMKK", "EFMA", "ESSE"):
        assert icao in by, icao
    assert by["ESIB"]["kind"] == "militär" and by["ESDF"]["kind"] == "gemensam" and by["EKCH"]["kind"] == "civil"
    # Skå-Edeby is tagged ESKS on the site (that is Sälen): placed at ESSE, Sälen has no stream
    assert by["ESSE"]["stream"] and not by["ESKS"]["stream"]
    assert len(MAJOR) >= 110


def test_non_stream_airports_have_no_listen(tmp_path, monkeypatch):
    g = _geo(tmp_path, monkeypatch)
    non = [f["properties"] for f in g["features"] if not f["properties"]["stream"]]
    assert len(non) > 100
    assert all(p["listen_url"] == "" and p["freq_source"] == "OurAirports" for p in non)
    engm = next(p for p in non if p["icao"] == "ENGM")
    assert any(f["freq"] == "118.300" for f in engm["freqs"])  # OurAirports frequencies
    # UI: no active LYSSNA for those, a greyed one with the tooltip "Ingen ström"
    assert "rad-listen-off' disabled aria-disabled='true' title='Ingen ström'" in UI40


def test_airports_always_on_and_independent_of_atc():
    assert "let radioOn = true" in UI40
    assert 'localStorage.removeItem("stv.radio")' in UI40 and 'getItem("stv.radio")' not in UI40
    # ATC sectors are drawn below the airport symbols and never touch the airport layer
    atc = UI40[UI40.index("function setAtcVisible"):UI40.index("function toggleAtc")]
    assert "radio-pt" not in atc
    assert 'map.getLayer("radio-pt") ? "radio-pt" : undefined' in UI40
    assert "paintRadioLayer();  // airports are part of the base map" in UI40
    assert '"text-allow-overlap": false' in UI40


def test_atc_streams_mapping(tmp_path, monkeypatch):
    monkeypatch.setattr(ra, "stations", lambda settings, **kw: {"stations": ra.parse_streams(PAGE), "all": ra.parse_all(PAGE)})
    rows = [{"icao": "ESGG", "role": "TWR", "call": "Landvetter TWR", "freqs": ["118.600"]},
            {"icao": "ESGG", "role": "APP", "call": "Göteborg Control", "freqs": ["124.675"]},
            {"icao": "ESMM", "role": "ACC", "call": "Sweden Control", "freqs": ["124.405"]},
            {"icao": "ESMS", "role": "TWR", "call": "Sturup TWR", "freqs": ["118.100"]}]
    out = ra.atc_streams(_S(tmp_path), rows)
    assert [x["key"] for x in out[0]["streams"]] == ["landvetter_twr"]
    assert [x["key"] for x in out[1]["streams"]] == ["gbg_kontroll"]
    assert [x["key"] for x in out[2]["streams"]] == ["sweden_control_acc"]
    assert out[3]["listen"] is False and out[3]["streams"] == []


def test_radio_player_default_on_and_upgrade(tmp_path):
    s = _S(tmp_path)
    assert prefs.load(s)["radio_player"] is True
    # an old prefs.json with the former default OFF does not keep it off after the upgrade
    (tmp_path / "prefs.json").write_text(json.dumps({"radio_player": False}), encoding="utf-8")
    assert prefs.load(s)["radio_player"] is True
    # an explicit OFF in this version sticks
    prefs.save(s, {"radio_player": False})
    assert prefs.load(s)["radio_player"] is False
    prefs.save(s, {"aircraft_photos": False})
    assert prefs.load(s)["radio_player"] is False and prefs.load(s)["aircraft_photos"] is False
    assert "STRÖM EJ TILLGÄNGLIG" in HTML and 'id="radio-err-link"' in HTML


PHOTO = {"photos": [{"id": "1", "thumbnail": {"src": "https://t.plnspttrs.net/1/1_t.jpg", "size": {"width": 200, "height": 133}},
                     "thumbnail_large": {"src": "https://t.plnspttrs.net/1/1_280.jpg", "size": {"width": 420, "height": 280}},
                     "link": "https://www.planespotters.net/photo/1/se-roe?utm_source=api", "photographer": "A. Fotograf"}]}


def _client(calls, status=200, body=None):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        assert "contact" in req.headers["user-agent"] or "+https://" in req.headers["user-agent"]
        return httpx.Response(status, json=body if body is not None else PHOTO)
    return httpx.Client(transport=httpx.MockTransport(handler), headers={"User-Agent": photos.UA})


def test_photo_lookup_hex_cache_and_negative_cache(tmp_path):
    photos.reset_rate_limit()
    s, calls = _S(tmp_path), []
    r = photos.lookup(s, "4AC9E5", "SE-ROE", http=_client(calls))
    assert r["ok"] and r["photo"]["photographer"] == "A. Fotograf" and r["photo"]["link"].startswith("https://www.planespotters.net/")
    assert calls == ["https://api.planespotters.net/pub/photos/hex/4ac9e5"]
    # served from the on-disk cache (no new request); image bytes are never fetched or stored
    r2 = photos.lookup(s, "4ac9e5", "", http=_client(calls))
    assert r2["cached"] and len(calls) == 1
    cache = (tmp_path / "photo_cache.json").read_text(encoding="utf-8")
    assert ".jpg" in cache and "base64" not in cache and not list(tmp_path.glob("*.jpg"))
    # miss: hex then reg fallback, then a negative cache entry
    photos.reset_rate_limit()
    calls2 = []
    r3 = photos.lookup(s, "abcdef", "SE-XYZ", http=_client(calls2, 200, {"photos": []}))
    assert r3["ok"] and r3["photo"] is None and len(calls2) == 2 and calls2[-1].endswith("/reg/SE-XYZ")
    # rate limit: a second lookup within a second is refused without a request
    r5 = photos.lookup(s, "fedcba", "", http=_client(calls2, 200, {"photos": []}))
    assert r5.get("limited") and len(calls2) == 2
    n = len(calls2)
    r4 = photos.lookup(s, "abcdef", "SE-XYZ", http=_client(calls2, 200, {"photos": []}))
    assert r4["photo"] is None and r4["cached"] and len(calls2) == n


def test_photo_errors_and_bad_input_are_silent(tmp_path):
    photos.reset_rate_limit()
    s = _S(tmp_path)
    assert photos.lookup(s, "zz", "")["ok"] is False
    def boom(req):
        raise httpx.ConnectError("offline")
    r = photos.lookup(s, "123456", "", http=httpx.Client(transport=httpx.MockTransport(boom)))
    assert r["ok"] is False and "photo" not in r
    assert not (tmp_path / "photo_cache.json").exists() or "123456" not in (tmp_path / "photo_cache.json").read_text()


def test_photo_api_endpoint_and_pref(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from storningsverket.api.main import create_app
    from storningsverket.config import Settings

    st = Settings()
    st.data_dir = tmp_path
    st.database = tmp_path / "stv.sqlite"
    c = TestClient(create_app(st))
    monkeypatch.setattr(photos, "lookup", lambda settings, h, r: {"ok": True, "photo": {"thumbnail": "x", "link": "y", "photographer": "z"}, "hex": h})
    assert c.get("/api/prefs").json()["aircraft_photos"] is True
    assert c.get("/api/photo", params={"hex": "4ac9e5"}).json()["ok"] is True
    c.post("/api/prefs", json={"aircraft_photos": False}, headers={"Origin": "http://testserver"})
    assert c.get("/api/photo", params={"hex": "4ac9e5"}).json().get("off") is True


def test_photo_ui_attribution_and_hotlink():
    i = UI40.index("async function paintPhoto")
    fn = UI40[i:UI40.index("function closeCard")]
    assert "Planespotters.net</a>" in fn and "© " in fn and "INGET FOTO" in fn
    assert "nofollow" not in fn and "ph.link" in fn and "ph.thumbnail_large || ph.thumbnail" in fn
    # round 4: compact målruta, photo ~166 px wide (55-60 % of the old ~287 px), aspect kept
    assert re.search(r"\.ac-photo-link \{[^}]*width: 166px; height: 111px", (STATIC / "style.css").read_text(encoding="utf-8"))
    assert 'id="set-photos"' in HTML and "FLYGPLANSFOTON (PLANESPOTTERS)" in HTML
