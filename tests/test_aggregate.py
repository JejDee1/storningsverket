from storningsverket.adsb.aggregate import aggregate_hexes, percent_bad
from storningsverket.config import AggregationConfig

CFG = AggregationConfig(h3_resolution=5, bucket_seconds=900, min_sample_count=5)


def test_gpsjam_formula_subtracts_one():
    assert percent_bad(9, 1) == 0.0
    assert percent_bad(0, 1) == 0.0
    assert abs(percent_bad(8, 2) - 10.0) < 1e-9


def test_unique_icao_per_cell_and_bad_wins():
    obs = []
    for i, nic in enumerate([9, 9, 9, 9, 9, 3]):
        obs.append({
            "ts": "2026-11-30T12:00:01Z",
            "icao": f"abc{i:03d}",
            "lat": 57.70,
            "lon": 12.40,
            "nic": nic,
            "degraded": nic < 7,
            "integrity_unknown": False,
            "excluded_reason": None,
        })
    rows = aggregate_hexes(obs, CFG)
    assert len(rows) == 1
    row = rows[0]
    assert row["n_good"] == 5
    assert row["n_bad"] == 1
    assert row["pct_bad"] == 0.0  # (1-1)/6
    assert row["band"] == "green"


def test_excluded_not_counted():
    obs = [{
        "ts": "2026-11-30T12:00:01Z",
        "icao": "mlat01",
        "lat": 57.7,
        "lon": 12.4,
        "degraded": True,
        "excluded_reason": "mlat",
        "integrity_unknown": False,
    }]
    assert aggregate_hexes(obs, CFG) == []
