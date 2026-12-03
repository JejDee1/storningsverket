"""X1, X3, X4, X8, X9, X10 — localization, RINEX, share baseline, report corrections."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from storningsverket.config import load_settings
from storningsverket.db import connect, insert_observations, utcnow_iso, upsert_hex_stats
from storningsverket.geo import haversine_m
from storningsverket.localize.geometry import radio_horizon_m
from storningsverket.localize.gnss_constraint import constraints_from_fix_loss
from storningsverket.localize.pairwise import circle_intersections, crossing_angle_deg, pairwise_intersections
from storningsverket.localize.quality import geometry_quality
from storningsverket.localize.tracks import ais_gaps, correlate_track_with_gaps, sentinel_links
from storningsverket.rinex.anomaly import loess, window_means, zscore_anomalies
from storningsverket.rinex.parse import parse_snr
from storningsverket.rinex.stations import load_stations
from storningsverket.report import collect_day, list_reports, summary_text, write_daily_report
from storningsverket.report_share import attach_share_baseline


def test_x1_crossing_angle_and_filter():
    # Two equal circles whose centres are 100 km apart, R = 100 km → 60° intersections.
    r = 100_000.0
    lat1, lon1 = 57.0, 13.0
    # ~100 km east
    lat2, lon2 = 57.0, 13.0 + (100.0 / (111.320 * __import__("math").cos(__import__("math").radians(57.0))))
    pts = circle_intersections(lat1, lon1, r, lat2, lon2, r)
    assert len(pts) == 2
    assert all(25 <= p[2] <= 165 for p in pts)
    assert abs(pts[0][2] - 60) < 3
    # Nearly concentric / grazing: d ≈ |R1-R2| → angle near 0 or 180, rejected by filter
    ang = crossing_angle_deg(100_000, 99_000, 500)
    assert ang is None or ang < 25 or ang > 165


def test_x1_pairwise_grid_peaks_near_common_intersection():
    # Three samples on a 150 km horizon around 57.5, 13.0
    r = radio_horizon_m(10.0, 35000 * 0.3048)
    # Place samples approximately on that circle (north, east, south-west)
    from storningsverket.localize.geometry import dest
    c_lat, c_lon = 57.50, 13.00
    samples = []
    for br in (0, 120, 240):
        lat, lon = dest(c_lat, c_lon, br, r)
        samples.append({"lat": lat, "lon": lon, "alt_baro": 35000, "icao": f"s{br}"})
    out = pairwise_intersections(samples, origin_lat=c_lat, origin_lon=c_lon)
    assert out["n_intersections"] >= 1
    assert out["peak"] is not None
    err = haversine_m(c_lat, c_lon, out["peak"]["lat"], out["peak"]["lon"]) / 1000.0
    assert err < 40.0, err
    assert "vs_mean" in out["cells"][0]
    assert out["cell_km"] == 10


def test_x8_thin_geometry_asks_for_side_by_side():
    rows = [
        {"ts": "2026-12-03T02:00:00Z", "icao": "a1", "lat": 57.7, "lon": 12.4, "nic": 0, "excluded_reason": None},
        {"ts": "2026-12-03T02:04:00Z", "icao": "a2", "lat": 57.8, "lon": 12.5, "nic": 0, "excluded_reason": None},
    ]
    q = geometry_quality(rows)
    assert q["thin"] is True
    assert q["show_methods_side_by_side"] is True
    assert q["night"] is True
    assert q["level"] in ("thin", "very_thin")
    assert q["note"]


def test_x8_ok_with_enough_aircraft_and_span():
    rows = []
    for i in range(10):
        rows.append({
            "ts": f"2026-12-03T12:{i*5:02d}:00Z",
            "icao": f"ac{i:02d}",
            "lat": 57.7, "lon": 12.4, "nic": 4, "excluded_reason": None,
        })
    q = geometry_quality(rows, crossings=rows)
    assert q["thin"] is False
    assert q["level"] == "ok"


def test_x9_fix_loss_adds_horizon_circle():
    ev = {"ts": "2026-12-03T12:00:00Z", "lat": 57.45, "lon": 12.48, "alt_m": 40.0, "fix": 0, "sensor_id": "taket"}
    circles = constraints_from_fix_loss([ev], h_tx_m=10.0)
    assert len(circles) == 1
    assert circles[0]["radius_m"] == radio_horizon_m(10.0, 40.0)
    assert circles[0]["source"] == "gnss_fix_loss"
    # no event if fix is healthy and jam_ind is low
    assert constraints_from_fix_loss([{"lat": 57.4, "lon": 12.5, "alt_m": 40, "fix": 3, "jam_ind": 5}]) == []


def test_x3_ais_gaps_and_sentinel_links():
    rows = [
        {"mmsi": "265000001", "name": "KBV 001", "ts": "2026-12-03T12:00:00Z", "lat": 57.6, "lon": 11.7},
        {"mmsi": "265000001", "name": "KBV 001", "ts": "2026-12-03T12:40:00Z", "lat": 57.61, "lon": 11.71},
    ]
    gaps = ais_gaps(rows, gap_min=15)
    assert len(gaps) == 1
    assert gaps[0]["gap_minutes"] == 40.0
    links = sentinel_links(57.5, 13.0, "2026-12-03")
    assert any("sentinel-hub" in l["url"] or "copernicus" in l["url"] for l in links)
    track = [{"ts": "2026-12-03T12:10:00Z", "ts_end": "2026-12-03T12:30:00Z", "lat": 57.6, "lon": 11.7}]
    linked = correlate_track_with_gaps(track, gaps)
    assert linked[0]["ais_gaps"]


def test_x4_stations_loess_and_snr_anomaly():
    st = load_stations()
    assert any(s["id"] == "ONSA" for s in st)
    # Synthesize a stable SNR with a late drop
    series = []
    for i in range(20):
        snr = 45.0 if i < 16 else 30.0
        series.append({
            "ts": f"2026-12-03T{i:02d}:00:00Z",
            "station": "ONSA", "constellation": "GPS", "band": "L1",
            "snr_mean": snr, "n": 10,
        })
    flagged = zscore_anomalies(series, z_thresh=2.0)
    drops = [r for r in flagged if r["anomaly"]]
    assert drops, [r["z"] for r in flagged]
    # LOESS is smooth on a line
    xs = list(range(10))
    ys = [2 * x + 1 for x in xs]
    fit = loess([float(x) for x in xs], [float(y) for y in ys], frac=0.6)
    assert all(abs(fit[i] - ys[i]) < 0.5 for i in range(10))


def test_x4_rinex_snr_parser():
    text = """     3.04           OBSERVATION DATA    M: MIXED                  RINEX VERSION / TYPE
G    4 C1C L1C S1C S2W                                          SYS / # / OBS TYPES
                                                            END OF HEADER
> 2026 12  3 12  0  0.0000000  0  2
G01  20000000.000 1  10000000.000 1  48.500          42.000
G02  20000000.000 1  10000000.000 1  47.250          40.500
"""
    rows = parse_snr(text, station="ONSA")
    assert len(rows) == 4  # 2 sats × 2 SNR types
    bands = {r["band"] for r in rows}
    assert "L1" in bands and "L2" in bands
    means = window_means(rows)
    assert means and means[0]["station"] == "ONSA"


def test_x10_share_baseline_and_low_traffic(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "t.sqlite"
    conn = connect(db)
    # baseline: 14 days of hour 10 with 10% bad, plenty of traffic
    for d in range(1, 14):
        day = f"2026-11-{d:02d}T10:00:00Z"
        upsert_hex_stats(conn, [{
            "h3_cell": "851f26dffffffff", "bucket_start": day, "bucket_seconds": 900,
            "resolution": 5, "n_good": 90, "n_bad": 10, "n_unknown": 0, "pct_bad": 10.0, "band": "yellow",
        }])
    # report day 14: same hour, 40% bad + a low-traffic bucket
    upsert_hex_stats(conn, [
        {"h3_cell": "851f26dffffffff", "bucket_start": "2026-11-14T10:00:00Z", "bucket_seconds": 900,
         "resolution": 5, "n_good": 60, "n_bad": 40, "n_unknown": 0, "pct_bad": 40.0, "band": "red"},
        {"h3_cell": "851f26dffffffff", "bucket_start": "2026-11-14T11:00:00Z", "bucket_seconds": 900,
         "resolution": 5, "n_good": 2, "n_bad": 1, "n_unknown": 0, "pct_bad": 33.3, "band": "yellow"},
    ])
    conn.commit()
    rep: dict = {"day": "2026-11-14"}
    share = attach_share_baseline(conn, rep, "2026-11-13T21:00:00Z", "2026-11-14T21:00:00Z")
    ten = next(s for s in share["series"] if s["ts"].startswith("2026-11-14T10:"))
    assert ten["baseline"] is not None and abs(ten["baseline"] - 10) < 0.5
    assert ten["delta"] is not None and ten["delta"] > 20
    assert share["n_low_traffic"] >= 1
    assert "Låg trafik" in (share["warning"] or "")
    conn.close()


def test_x10_report_correction_is_marked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    settings.data_dir = tmp_path / "data"
    settings.database = tmp_path / "data" / "stv.sqlite"
    settings.data_dir.mkdir()
    conn = connect(settings.database)
    # A 21:00-window day 2026-11-14 is [13 21:00, 14 21:00)
    ts = "2026-11-14T10:00:00Z"
    insert_observations(conn, [{
        "ts": ts, "icao": "abc123", "lat": 57.7, "lon": 12.4, "nic": 8, "nac_p": 9,
        "degraded": 0, "low_nic": 0, "low_nacp": 0, "integrity_unknown": 0, "excluded_reason": None,
        "flight": "SAS1", "alt_baro": 35000,
    }])
    conn.commit()
    first = write_daily_report(settings, "2026-11-14", conn=conn)
    assert not first.get("correction")
    insert_observations(conn, [{
        "ts": "2026-11-14T11:00:00Z", "icao": "def456", "lat": 57.8, "lon": 12.5, "nic": 0, "nac_p": 0,
        "degraded": 1, "low_nic": 1, "low_nacp": 1, "integrity_unknown": 0, "excluded_reason": None,
        "flight": "SAS2", "alt_baro": 35000,
    }])
    conn.commit()
    second = write_daily_report(settings, "2026-11-14", conn=conn)
    assert second.get("correction") is True
    assert second.get("previous")
    text = (Path(second["dir"]) / f"rapport-2026-11-14.txt").read_text(encoding="utf-8")
    assert "KORREKTION" in text
    archive = list_reports(settings)
    assert any(x["day"] == "2026-11-14" and x.get("correction") for x in archive)
    conn.close()


def test_x4_crinex3_decompression_matches_known_values():
    """Real EUREF NRT file (SPT7 Borås, 4 epochs): Hatanaka decompression + SNR parse."""
    from pathlib import Path

    from storningsverket.rinex.crx import crx_to_rnx
    from storningsverket.rinex.parse import parse_snr

    text = (Path(__file__).parent / "fixtures" / "spt7_4epochs.crx").read_text(encoding="ascii")
    rnx = crx_to_rnx(text)
    assert "END OF HEADER" in rnx and "CRINEX" not in rnx.splitlines()[0]
    lines = rnx.splitlines()
    i = next(k for k, ln in enumerate(lines) if "END OF HEADER" in ln)
    assert lines[i + 1].startswith("> 2026 12 03 18 00  0.0000000  0 38")
    assert lines[i + 2].startswith("C06  38246290.027 7  38246290.672 7")
    epochs = [ln for ln in lines if ln.startswith(">")]
    assert len(epochs) == 4 and epochs[1].startswith("> 2026 12 03 18 00 30.0000000")
    snr = parse_snr(rnx, station="SPT7")
    g = [s["snr"] for s in snr if s["obs"] == "S1C" and s["sys"] == "G"]
    assert g and 25 < min(g) and max(g) < 60
    c06 = [s for s in snr if s["prn"] == "C06" and s["obs"] == "S1X" and s["ts"] == "2026-12-03T18:00:00Z"]
    assert c06 and c06[0]["snr"] == 45.2


def test_x4_nearest_stations_from_fotskal():
    from storningsverket.rinex.fetch import nearest_stations

    st = nearest_stations(57.45, 12.48, n=3)
    assert st[0]["id"] in ("SPT7", "VAE6", "SPT0", "ONSA", "ONS1") and all(s["nrt"] for s in st)


def test_x4_area_covers_nordic_and_baltic_not_only_pejlplats():
    from storningsverket.rinex.fetch import area_stations

    st = area_stations(57.70, 12.40)
    countries = {s["country"] for s in st}
    assert len(st) >= 40
    assert {"SE", "FI", "DK", "EE", "LV"} <= countries
    assert any(s["lat"] > 65 for s in st) and any(s["lon"] > 24 for s in st)
    assert [s["country"] for s in st] == sorted(s["country"] for s in st)
