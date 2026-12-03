"""F1: AIS vessel spoofing — jump, on-land, loop, cluster."""

from storningsverket.config import VesselSpoofConfig
from storningsverket.spoof.landmask import in_water, on_land
from storningsverket.spoof.vessels import check_land, check_pair, detect_clusters, detect_loop, detect_vessel_spoofing

CFG = VesselSpoofConfig()


def _row(mmsi, ts, lat, lon, *, name="TEST", sog=10, nav_stat=0):
    return {"ts": ts, "mmsi": mmsi, "name": name, "lat": lat, "lon": lon, "sog": sog, "cog": 0, "heading": 0, "nav_stat": nav_stat}


def test_landmask_sea_and_inland():
    assert in_water(56.0, 17.0) and not on_land(56.0, 17.0)  # mid-Baltic
    assert in_water(57.70, 11.96) and not on_land(57.70, 11.96)  # Göteborg harbour
    assert in_water(58.85, 13.2) and not on_land(58.85, 13.2)  # Vänern
    assert on_land(57.45, 12.48)  # Fotskäl, inland of Halland coast
    assert on_land(57.3, 14.0)  # inland Småland
    assert not on_land(59.33, 18.07)  # Stockholm inlet


def test_on_land_position_is_flagged():
    ev = check_land(_row("265000001", "2026-12-03T12:00:00Z", 57.45, 12.48, name="SPOOF"), CFG)
    assert ev and ev["kind"] == "land" and ev["priority"] == "P2"
    assert ev["target_kind"] == "vessel"
    assert ev["mmsi"] == "265000001"


def test_harbour_is_not_on_land():
    assert check_land(_row("265000002", "2026-12-03T12:00:00Z", 57.70, 11.96), CFG) is None


def test_implausible_jump_is_flagged():
    a = _row("265000003", "2026-12-03T12:00:00Z", 57.70, 11.96, sog=12)
    b = _row("265000003", "2026-12-03T12:01:00Z", 58.50, 11.96, sog=12)  # ~89 km in 60 s
    ev = check_pair(a, b, CFG)
    assert ev and ev["kind"] == "jump"


def test_normal_ferry_is_not_flagged():
    # ~15 kt ≈ 0.45 km/min
    a = _row("265000004", "2026-12-03T12:00:00Z", 57.70, 11.96, sog=15)
    b = _row("265000004", "2026-12-03T12:01:00Z", 57.704, 11.96, sog=15)
    assert check_pair(a, b, CFG) is None


def test_reported_sog_over_limit():
    a = _row("265000005", "2026-12-03T12:00:00Z", 57.70, 11.96, sog=91)
    b = _row("265000005", "2026-12-03T12:01:00Z", 57.702, 11.96, sog=90)
    ev = check_pair(a, b, CFG)
    assert ev and ev["kind"] == "speed"
    # a single odd value or 102.3 (= not available) is not an alarm
    assert check_pair(_row("265000005", "2026-12-03T12:00:00Z", 57.70, 11.96, sog=12), b, CFG) is None
    assert check_pair(_row("265000005", "2026-12-03T12:00:00Z", 57.70, 11.96, sog=102.3),
                      _row("265000005", "2026-12-03T12:01:00Z", 57.702, 11.96, sog=102.3), CFG) is None


def test_cluster_same_spot():
    ts = "2026-12-03T12:00:00Z"
    rows = [
        _row(f"26500001{i}", ts, 56.0000 + i * 0.0001, 17.0000, name=f"SHIP {i}")
        for i in range(3)
    ]
    evs = detect_clusters(rows, CFG)
    # ONE event per cluster, not one per ship; not P1 until confirmed
    assert len(evs) == 1
    ev = evs[0]
    assert ev["kind"] == "cluster" and ev["priority"] == "P2"
    assert ev["icao"].startswith("KLUSTER-")
    assert set(ev["mmsi"].split(",")) == {"265000010", "265000011", "265000012"}


def test_cluster_ignores_stationary_and_non_ship_mmsi():
    ts = "2026-12-03T12:00:00Z"
    rows = [
        _row("265000020", ts, 56.0, 17.0, name="A", sog=0.2),
        _row("265000021", ts, 56.0, 17.0, name="B", sog=12, nav_stat=1),  # at anchor
        _row("992651234", ts, 56.0, 17.0, name="BOJ", sog=12),  # AtoN
        _row("002655555", ts, 56.0, 17.0, name="KUST", sog=12),  # base station
        _row("265000022", ts, 56.0, 17.0, name="C", sog=12),
    ]
    assert detect_clusters(rows, CFG) == []


def test_busy_harbour_yields_zero_alarms():
    """Realistic busy Göteborg harbour snapshot: moored ships on the same quay,
    slow tugs, ferries manoeuvring, AtoN and a base station — no F1 events."""
    import math
    rows = []
    t = ["2026-12-03T12:00:00Z", "2026-12-03T12:01:00Z", "2026-12-03T12:02:00Z"]
    # 30 ships moored nose-to-tail at Skandiahamnen / Arendal (same coordinates ±10 m)
    for i in range(30):
        for ts in t:
            rows.append(_row(f"2650{i:05d}", ts, 57.6890 + (i % 3) * 0.00005, 11.8410, name=f"MOORED {i}", sog=0.0, nav_stat=5))
    # 8 vessels at anchor in the Vinga anchorage, close together
    for i in range(8):
        for ts in t:
            rows.append(_row(f"2660{i:05d}", ts, 57.630 + i * 0.0002, 11.620, name=f"ANCHOR {i}", sog=0.3, nav_stat=1))
    # tugs pushing a ship: three different MMSIs moving together at 4 kt inside the port
    for k, ts in enumerate(t):
        for j in range(3):
            rows.append(_row(f"2670000{j:02d}", ts, 57.695 + k * 0.001, 11.900 + j * 0.0001, name=f"TUG {j}", sog=4.0))
    # ferry turning in the river (several small loops)
    for i in range(24):
        ang = i / 24 * 6 * math.pi
        rows.append(_row("265999999", f"2026-12-03T11:{36 + i:02d}:00Z", 57.705 + 0.003 * math.cos(ang), 11.95 + 0.005 * math.sin(ang), name="FERRY", sog=6))
    # AtoN and base station, including on-land positions
    for ts in t:
        rows.append(_row("992650001", ts, 57.45, 12.48, name="FYR", sog=0))
        rows.append(_row("002650001", ts, 57.70, 11.97, name="GBG VTS", sog=0))
    evs = detect_vessel_spoofing(rows, CFG)
    assert evs == [], evs


def test_repeated_runs_give_one_alarm_per_cluster(tmp_path):
    from storningsverket.config import Settings
    from storningsverket.db import connect
    from storningsverket.spoof.run import run_vessel_spoof_detection

    db = tmp_path / "t.db"
    conn = connect(db)
    s = Settings()
    for minute in range(3):
        ts = f"2026-12-03T12:0{minute}:00Z"
        for i in range(3):
            conn.execute(
                "INSERT INTO ais_observations (ts, mmsi, name, lat, lon, sog, nav_stat) VALUES (?,?,?,?,?,?,?)",
                (ts, f"26500003{i}", f"S{i}", 56.0 + minute * 0.003, 17.0, 11.0, 0),
            )
        conn.commit()
        run_vessel_spoof_detection(conn, s, snapshot_ts=ts)
    n = conn.execute("SELECT COUNT(*) FROM spoof_events WHERE kind='cluster'").fetchone()[0]
    assert n == 1


def test_loop_small_circle():
    import math
    rows = []
    clat, clon = 56.0, 17.0
    for i in range(24):
        ang = i / 24 * 6 * math.pi  # three turns so accumulated heading exceeds 720°
        lat = clat + 0.009 * math.cos(ang)
        lon = clon + 0.016 * math.sin(ang)
        rows.append(_row("265000099", f"2026-12-03T12:{i:02d}:00Z", lat, lon, sog=8))
    ev = detect_loop(rows, CFG)
    assert ev and ev["kind"] == "loop"


def test_detect_combines_land_and_jump():
    rows = [
        _row("265000077", "2026-12-03T12:00:00Z", 57.70, 11.96, name="X"),
        _row("265000077", "2026-12-03T12:01:00Z", 57.45, 12.48, name="X"),  # jump onto land (Fotskäl)
    ]
    evs = detect_vessel_spoofing(rows, CFG)
    kinds = {e["kind"] for e in evs}
    assert "jump" in kinds
    assert "land" in kinds


def test_coastal_traffic_and_sog_not_available_yield_zero_alarms():
    """Pilot boats in fjords (coarse land mask), SOG 102.3 = 'not available', one odd SOG."""
    cfg = VesselSpoofConfig()
    rows = []
    for i in range(6):
        ts = f"2026-12-03T20:{10 + i:02d}:00Z"
        rows.append(_row("265000101", ts, 60.061 + i * 0.0005, 18.589, name="PILOT 1", sog=8.0))
        rows.append(_row("265000102", ts, 60.169 + i * 0.0004, 18.490, name="PILOT 2", sog=9.0))
        rows.append(_row("265000103", ts, 59.30 + i * 0.001, 18.30, name="NA SOG", sog=102.3))
    rows.append(_row("265000104", "2026-12-03T20:16:00Z", 59.20, 18.50, name="GLITCH", sog=88.0))
    rows.append(_row("265000104", "2026-12-03T20:17:00Z", 59.201, 18.50, name="GLITCH", sog=9.0))
    assert detect_vessel_spoofing(rows, cfg) == []


def test_archipelago_ferries_and_lake_ships_not_on_land():
    """Nagu ferries (several ships, coarse mask) and a Saimaa lake ship: no land alarm."""
    cfg = VesselSpoofConfig()
    rows = []
    for i in range(5):
        ts = f"2026-12-03T20:{10 + i:02d}:00Z"
        rows.append(_row("230000001", ts, 60.400 + i * 0.002, 22.090, name="FERRY A", sog=9.0))
        rows.append(_row("230000002", ts, 60.408 - i * 0.002, 22.092, name="FERRY B", sog=9.0))
        rows.append(_row("230000003", ts, 62.150 + i * 0.002, 28.320, name="LAKE", sog=8.0))
    assert [e for e in detect_vessel_spoofing(rows, cfg) if e["kind"] == "land"] == []


def test_sea_track_moving_inland_is_flagged():
    cfg = VesselSpoofConfig()
    rows = [_row("265000301", "2026-12-03T20:00:00Z", 57.60, 11.50, name="S", sog=10.0)]
    rows += [_row("265000301", f"2026-12-03T20:{5 + i:02d}:00Z", 58.0, 14.0 + i * 0.001, name="S", sog=10.0) for i in range(3)]
    assert "land" in {e["kind"] for e in detect_vessel_spoofing(rows, cfg)}


def test_stale_feed_positions_do_not_fake_jumps():
    """Feed repeats a stale position for minutes, then the real one: no jump/speed alarm."""
    cfg = VesselSpoofConfig()
    rows = []
    for i in range(5):  # snapshot every minute, position stuck (source time 20:48)
        r = _row("246293000", f"2026-12-03T20:{48 + i:02d}:30Z", 58.5191, 19.9859, name="S", sog=13.7)
        r["pos_ts"] = "2026-12-03T20:48:20Z"
        rows.append(r)
    r = _row("246293000", "2026-12-03T20:53:30Z", 58.5368, 19.9947, name="S", sog=13.6)
    r["pos_ts"] = "2026-12-03T20:53:10Z"
    rows.append(r)
    assert detect_vessel_spoofing(rows, cfg) == []
