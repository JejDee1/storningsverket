from storningsverket.geo import bearing_deg, haversine_m, to_mgrs


def test_fotskal_mgrs_is_33v_grid():
    # 12.4 E falls in UTM zone 33 (12°E–18°E), latitude band V
    mgrs = to_mgrs(57.70, 12.40, 4)
    assert mgrs.startswith("33V"), mgrs
    assert len(mgrs) >= 10


def test_distance_and_bearing_sanity():
    # ~111 km north
    d = haversine_m(57.70, 12.40, 58.70, 12.40)
    assert 100_000 < d < 130_000
    brg = bearing_deg(57.70, 12.40, 58.70, 12.40)
    assert 0 <= brg < 8 or brg > 352
