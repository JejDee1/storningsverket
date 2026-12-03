from storningsverket.osint.collect import correlate_tips
from storningsverket.osint.keywords import matches
from storningsverket.osint.navtex import parse_navtex
from storningsverket.osint.rss import parse_feed
from storningsverket.osint.x_search import search_recent
from storningsverket.spaceweather import apply_space_weather, kp_tip, parse_kp_payload


class _Resp:
    def __init__(self, data, status=200):
        self._data = data
        self.status_code = status
        self.text = "err"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http")

    def json(self):
        return self._data


class _Client:
    def __init__(self, data):
        self.data = data

    def get(self, *a, **k):
        return _Resp(self.data)

    def close(self):
        pass


def test_kp_parsed_and_tips_never_as_fact():
    info = parse_kp_payload([{"time_tag": "2026-12-03T19:56:00", "kp_index": 6, "estimated_kp": 6.3}])
    assert info and info["storm"] and info["g_scale"] == "G2"
    tip = kp_tip(info)
    assert tip["tip"] is True and "inte faktum" in tip["disclaimer"].casefold() or "inte faktum" in tip["disclaimer"] or "Tips" in tip["disclaimer"]


def test_f2_downgrades_widespread_alerts():
    # many hex-like alerts + many cells → widespread
    hexes = [{"band": "red", "h3_cell": f"cell{i}", "lat": 55 + i * 0.8, "lon": 12 + i * 0.8} for i in range(10)]
    alerts = [{"id": "a1", "priority": "P1", "kind": "hex", "alert_class": "störning", "detail": "x", "lat": 56, "lon": 14}]
    out = apply_space_weather(alerts, hexes, {"effective_kp": 6.0, "g_scale": "G2"})
    assert out[0]["priority"] == "P2"
    assert out[0]["space_weather"]["adjusted"] is True


def test_f2_keeps_local_cluster():
    hexes = [{"band": "red", "h3_cell": "c1", "lat": 57.5, "lon": 13.0}]
    alerts = [{"id": "a1", "priority": "P1", "kind": "hex", "alert_class": "störning", "detail": "x", "lat": 57.5, "lon": 13.0}]
    out = apply_space_weather(alerts, hexes, {"effective_kp": 6.0, "g_scale": "G2"})
    assert out[0]["priority"] == "P1"
    assert out[0]["space_weather"]["adjusted"] is False


def test_rss_and_navtex_keyword_filter():
    rss = """<?xml version="1.0"?><rss version="2.0"><channel>
    <item><title>GPS-störning över Gotland</title><link>https://exempel.se/1</link><description>GNSS.</description></item>
    <item><title>Sportresultat</title><link>https://exempel.se/2</link><description>fotboll</description></item>
    </channel></rss>"""
    tips = parse_feed(rss, feed_url="https://exempel.se/rss")
    assert len(tips) == 1 and tips[0]["tip"] and "GPS" in tips[0]["title"]
    msg = """ZCZC JA01
NAVAREA I WARNING
GPS JAMMING REPORTED IN THE BALTIC SEA
NNNN
ZCZC JA02
GALE WARNING SKAGERRAK
NNNN
"""
    nav = parse_navtex(msg, source="https://example.invalid/navtex")
    assert len(nav) == 1 and nav[0]["kind"] == "navtex" and nav[0]["tip"]


def test_x_search_redacts_token_and_never_logs_it():
    class Boom:
        def get(self, *a, **k):
            class R:
                status_code = 401
                text = "bad token SECRETTOKEN1234567890"
            return R()
        def close(self):
            pass
    try:
        search_recent("SECRETTOKEN1234567890", client=Boom())
        assert False, "should raise"
    except ValueError as exc:
        assert "SECRETTOKEN1234567890" not in str(exc)
        assert "•••" in str(exc)


def test_correlate_tips_by_time_and_area():
    tips = [{"id": "t1", "ts": "2026-12-03T12:00:00Z", "lat": 57.5, "lon": 13.0, "title": "x"}]
    alerts = [{"id": "hex-1", "ts": "2026-12-03T12:20:00Z", "lat": 57.6, "lon": 13.1, "alert_class": "störning"}]
    out = correlate_tips(tips, alerts)
    assert out[0]["correlated"] and "hex-1" in out[0]["related_alerts"]
