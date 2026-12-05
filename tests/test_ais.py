from storningsverket.ais.decode import (
    AisStreamDecoder,
    ais_text,
    bits_to_payload,
    decode_payload,
    payload_bits,
    split_nmea,
    ubits,
)
from storningsverket.ais.ingest import _merge
from storningsverket.ais.sources import fetch_digitraffic, _in_radius
from storningsverket.config import load_settings

import httpx


def _u(width: int, value: int) -> str:
    return f"{value & ((1 << width) - 1):0{width}b}"


def _s(width: int, value: int) -> str:
    if value < 0:
        value = (1 << width) + value
    return _u(width, value)


def pack_type1(*, mmsi: int, lat: float, lon: float, sog: float, cog: float, heading: int, nav: int = 0) -> str:
    bits = (
        _u(6, 1)
        + _u(2, 0)
        + _u(30, mmsi)
        + _u(4, nav)
        + _u(8, 128)  # ROT not available
        + _u(10, int(round(sog * 10)))
        + _u(1, 1)
        + _s(28, int(round(lon * 600000)))
        + _s(27, int(round(lat * 600000)))
        + _u(12, int(round(cog * 10)))
        + _u(9, heading)
        + _u(6, 0)
        + _u(2, 0)
        + _u(3, 0)
        + _u(1, 0)
        + _u(19, 0)
    )
    return bits_to_payload(bits)


def test_type1_roundtrip():
    payload = pack_type1(mmsi=265803000, lat=57.70, lon=12.40, sog=12.5, cog=215.0, heading=214)
    msg = decode_payload(payload)
    assert msg is not None
    assert msg.msg_type == 1
    assert msg.mmsi == "265803000"
    assert abs(msg.lat - 57.70) < 1e-4
    assert abs(msg.lon - 12.40) < 1e-4
    assert abs(msg.sog - 12.5) < 1e-6
    assert abs(msg.cog - 215.0) < 1e-6
    assert msg.heading == 214


def pack_type18(*, mmsi: int, lat: float, lon: float, sog: float) -> str:
    bits = (
        _u(6, 18)
        + _u(2, 0)
        + _u(30, mmsi)
        + _u(8, 0)
        + _u(10, int(round(sog * 10)))
        + _u(1, 1)
        + _s(28, int(round(lon * 600000)))
        + _s(27, int(round(lat * 600000)))
        + _u(12, 0)
        + _u(9, 511)
        + _u(6, 0)
        + _u(2, 0)
        + _u(3, 0)
        + _u(1, 0)
        + _u(20, 0)  # pad toward 168
    )
    return bits_to_payload(bits)


def test_type18_position():
    payload = pack_type18(mmsi=257000111, lat=59.0, lon=10.5, sog=4.2)
    msg = decode_payload(payload)
    assert msg.msg_type == 18
    assert msg.mmsi == "257000111"
    assert abs(msg.lat - 59.0) < 1e-4
    assert abs(msg.lon - 10.5) < 1e-4
    assert abs(msg.sog - 4.2) < 1e-6
    assert msg.heading is None


def test_type5_name():
    # 20 six-bit chars for the name field starting at bit 112
    def six_text(s: str, n: int) -> str:
        s = (s.upper() + "@" * n)[:n]
        out = ""
        for ch in s:
            if ch == "@" or ch == " ":
                out += "000000"
            elif "A" <= ch <= "Z":
                out += _u(6, ord(ch) - 64)
            else:
                out += _u(6, ord(ch))
        return out

    bits = _u(6, 5) + _u(2, 0) + _u(30, 230000001) + _u(2, 0) + _u(30, 0) + _u(42, 0)
    bits += six_text("TEST SHIP", 20)
    bits += _u(8, 70)  # cargo
    bits += "0" * (424 - len(bits))
    msg = decode_payload(bits_to_payload(bits))
    assert msg.msg_type == 5
    assert msg.mmsi == "230000001"
    assert msg.name == "TEST SHIP"
    assert msg.ship_type == 70


def test_tag_block_and_multipart_buffer():
    line = r"\s:BS*00\!AIVDM,1,1,,A," + pack_type1(mmsi=1, lat=58.0, lon=11.0, sog=1, cog=0, heading=0) + ",0*00"
    assert split_nmea(line).startswith("!AIVDM")
    dec = AisStreamDecoder()
    # two-part assembly: just verify buffer waits then emits
    p = pack_type1(mmsi=2, lat=58.1, lon=11.1, sog=2, cog=10, heading=10)
    mid = len(p) // 2
    a = f"!AIVDM,2,1,9,A,{p[:mid]},0*00"
    b = f"!AIVDM,2,2,9,A,{p[mid:]},0*00"
    assert dec.push_line(a) is None
    msg = dec.push_line(b)
    assert msg is not None and msg.mmsi == "000000002"


def test_digitraffic_parse_and_radius(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.ais.radius_nm = 50
    settings.coverage.ais_follow = False  # radius mode (coverage box tested in test_coverage.py)
    inside = {
        "type": "FeatureCollection",
        "features": [
            {
                "mmsi": 230044550,
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [12.5, 57.8]},
                "properties": {
                    "mmsi": 230044550,
                    "sog": 5.0,
                    "cog": 90.0,
                    "navStat": 0,
                    "heading": 90,
                    "timestampExternal": 1796040000000,
                },
            },
            {
                "mmsi": 230000099,
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [24.9, 60.2]},
                "properties": {"mmsi": 230000099, "sog": 0, "timestampExternal": 1796040000000},
            },
        ],
    }
    vessels = [{"mmsi": 230044550, "name": "TEST FERRY", "type": 60}]

    def handler(request: httpx.Request) -> httpx.Response:
        if "/locations" in str(request.url):
            assert "Digitraffic-User" in request.headers
            return httpx.Response(200, json=inside)
        if "/vessels" in str(request.url):
            return httpx.Response(200, json=vessels)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    rows = fetch_digitraffic(settings, client=client)
    assert len(rows) == 1
    assert rows[0]["mmsi"] == "230044550"
    assert rows[0]["name"] == "TEST FERRY"
    assert rows[0]["source"] == "digitraffic"
    assert _in_radius(57.8, 12.5, settings)
    assert not _in_radius(60.2, 24.9, settings)


def test_merge_keeps_first_position_fills_name():
    a = [{"mmsi": "1", "lat": 1.0, "lon": 2.0, "name": None, "source": "digitraffic"}]
    b = [{"mmsi": "1", "lat": 9.0, "lon": 9.0, "name": "X", "source": "kystverket"}]
    merged = _merge([a, b])
    assert len(merged) == 1
    assert merged[0]["lat"] == 1.0
    assert merged[0]["name"] == "X"


def test_vessels_endpoint(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from storningsverket.api.main import create_app
    from storningsverket.db import insert_ais_observations, record_ais_run, session
    from storningsverket.config import load_settings
    from fastapi.testclient import TestClient

    settings = load_settings()
    settings.ais.enabled = False
    settings.adsb.poll_seconds = 3600
    with session(settings.db_path) as conn:
        insert_ais_observations(
            conn,
            [{
                "ts": __import__("storningsverket.db", fromlist=["utcnow_iso"]).utcnow_iso(),
                "mmsi": "265803000",
                "source": "kystverket",
                "name": "TEST",
                "ship_type": 70,
                "lat": 57.8,
                "lon": 12.5,
                "sog": 8.0,
                "cog": 45.0,
                "heading": 46,
                "nav_stat": 0,
                "h3_cell": "x",
            }],
        )
        record_ais_run(conn, source="kystverket:1", n_vessels=1, ok=True)
    app = create_app(settings)
    app.router.on_startup.clear()
    client = TestClient(app)
    vs = client.get("/api/vessels").json()
    assert vs["features"]
    assert vs["features"][0]["properties"]["mmsi"] == "265803000"
    st = client.get("/api/status").json()
    assert st["counts"]["vessels"] == 1
    assert st["ais"]["source"] == "kystverket:1"
