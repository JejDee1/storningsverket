"""Whole-Baltic coverage: tile planning, merge, multi-tile fetch, retention and alert limits."""

import json

import httpx

from storningsverket.adsb.client import RateBudget
from storningsverket.adsb.coverage import TileCache, fetch_region, merge_by_hex, plan_tiles, tile_covers
from storningsverket.alerts import build_alerts
from storningsverket.config import BALTIC_BBOX, load_settings
from storningsverket.db import connect, insert_observations, prune_old


def test_default_box_is_the_baltic_region():
    (lat0, lon0), (lat1, lon1) = BALTIC_BBOX
    assert lat0 <= 54 and lat1 >= 71 and lon0 <= 5 and lon1 >= 31


def test_tiles_cover_the_whole_box():
    bbox = BALTIC_BBOX
    tiles = plan_tiles(bbox, 250)
    assert 6 <= len(tiles) <= 16  # ~11 requests per cycle for the default box
    (lat0, lon0), (lat1, lon1) = bbox
    steps = 24
    for i in range(steps + 1):
        for j in range(steps + 1):
            lat = lat0 + (lat1 - lat0) * i / steps
            lon = lon0 + (lon1 - lon0) * j / steps
            assert any(tile_covers(t, lat, lon, 250) for t in tiles), (lat, lon)
    # Fotskäl, Helsinki, Bodø, Gdańsk, Tromsø
    for lat, lon in [(57.62, 12.43), (60.17, 24.94), (67.28, 14.40), (54.35, 18.65), (69.65, 18.96)]:
        assert any(tile_covers(t, lat, lon, 250) for t in tiles)


def test_small_box_is_one_tile():
    assert len(plan_tiles([[57.0, 11.5], [58.0, 13.0]], 250)) == 1


def test_merge_by_hex_keeps_freshest_and_prefers_live_over_stale():
    a_old = {"hex": "ABC123", "seen_pos": 9.0, "lat": 1}
    a_new = {"hex": "abc123", "seen_pos": 1.0, "lat": 2}
    b_stale = {"hex": "def456", "seen_pos": 0.1, "_stale": True, "lat": 3}
    b_live = {"hex": "def456", "seen_pos": 5.0, "lat": 4}
    out = {a["hex"].lower(): a for a in merge_by_hex([[a_old, b_stale], [a_new, b_live], [{"hex": ""}]])}
    assert len(out) == 2
    assert out["abc123"]["lat"] == 2 and out["def456"]["lat"] == 4


class _NoWaitBudget(RateBudget):
    def wait_if_needed(self, name, spec):  # tests must not sleep
        self._roll()


def _settings(tmp_path, monkeypatch, **cov):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    for k, v in cov.items():
        setattr(s.coverage, k, v)
    return s


def _mock_client(calls, fail_first=False):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if fail_first and "adsb.fi" in request.url.host:
            return httpx.Response(503, json={"error": "busy"})
        n = len(calls)
        ac = [{"hex": "aaa111", "lat": 57.6, "lon": 12.4, "seen_pos": float(n)}, {"hex": f"t{n:05d}", "lat": 60, "lon": 20}]
        return httpx.Response(200, content=json.dumps({"ac": ac, "now": 1764500000000}).encode())

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_region_queries_every_tile_and_dedupes(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, bbox=[[55.0, 10.0], [62.0, 20.0]])
    calls: list[str] = []
    out = fetch_region(s, client=_mock_client(calls), budget=_NoWaitBudget(), cache=TileCache())
    n_tiles = len(plan_tiles(s.coverage.bbox, s.coverage.tile_radius_nm))
    assert n_tiles > 1 and len(calls) == n_tiles
    assert all("/dist/250" in u for u in calls)
    meta = out["_meta"]
    assert meta["coverage"] and meta["tiles_total"] == n_tiles and meta["tiles_fetched"] == n_tiles
    hexes = [a["hex"] for a in out["ac"]]
    assert hexes.count("aaa111") == 1  # seen by every tile, kept once
    assert len(hexes) == n_tiles + 1


def test_fetch_region_falls_back_to_next_source(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, bbox=[[57.0, 11.5], [58.0, 13.0]])
    calls: list[str] = []
    out = fetch_region(s, client=_mock_client(calls, fail_first=True), budget=_NoWaitBudget(), cache=TileCache())
    assert "adsb.fi" in calls[0] and "airplanes.live" in calls[1]
    assert out["_meta"]["source"] == "airplanes.live"


def test_rotation_carries_other_tiles_as_stale(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, bbox=[[55.0, 10.0], [62.0, 20.0]], max_tiles_per_cycle=1)
    cache, budget = TileCache(), _NoWaitBudget()
    calls: list[str] = []
    fetch_region(s, client=_mock_client(calls), budget=budget, cache=cache)
    out = fetch_region(s, client=_mock_client(calls), budget=budget, cache=cache)
    assert len(calls) == 2  # one tile per cycle
    assert out["_meta"]["tiles_fetched"] == 1 and out["_meta"]["carried"] >= 1
    assert any(a.get("_stale") for a in out["ac"])
    assert not next(a for a in out["ac"] if a["hex"] == "aaa111").get("_stale")  # fresh copy wins


def test_daily_capped_source_is_skipped(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, bbox=[[57.0, 11.5], [58.0, 13.0]], sources=["adsb.lol", "adsb.fi"])
    from storningsverket.adsb.client import SOURCE_SPECS

    assert SOURCE_SPECS["adsb.lol"]["daily_limit"] == 450
    budget = _NoWaitBudget()
    budget._roll()
    budget.daily_counts["adsb.lol"] = 450
    calls: list[str] = []
    fetch_region(s, client=_mock_client(calls), budget=budget, cache=TileCache())
    assert calls and all("adsb.lol" not in u for u in calls)


def _obs(ts, icao):
    return {
        "ts": ts, "icao": icao, "source": "t", "msg_type": "adsb_icao", "flight": icao, "lat": 57.7, "lon": 12.4,
        "alt_baro": 30000, "nic": 8, "nac_p": 9, "sil": 3, "rc": None, "gps_ok_before": None, "degraded": 0,
        "low_nic": 0, "low_nacp": 0, "integrity_unknown": 0, "excluded_reason": None, "h3_cell": None,
    }


def test_prune_old_drops_rows_past_retention(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, retention_hours=48)
    conn = connect(s.db_path)
    insert_observations(conn, [_obs("2020-01-01T00:00:00Z", "old"), _obs("2099-01-01T00:00:00Z", "new")])
    out = prune_old(conn, s, force=True)
    assert out["observations"] == 1
    left = [r[0] for r in conn.execute("SELECT icao FROM observations")]
    assert left == ["new"]
    assert prune_old(conn, s) == {}  # throttled: at most once an hour
    conn.close()


def test_alerts_limit_p3_to_home_radius_and_cap(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, p3_radius_km=400, max_alerts=3)
    near = [{"icao": f"n{i}", "ts": "t", "lat": 57.7 + i * 0.01, "lon": 12.4, "degraded": 1} for i in range(5)]
    far = [{"icao": "far", "ts": "t", "lat": 64.0, "lon": 26.0, "degraded": 1}]  # Uleåborg-trakten, > 700 km
    alerts = build_alerts([], near + far, s)
    assert len(alerts) == 3
    assert all(a.get("icao") != "far" for a in alerts)
    s.coverage.max_alerts = 0
    s.coverage.p3_radius_km = 0
    assert len(build_alerts([], near + far, s)) == 6
