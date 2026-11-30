from storningsverket.infer.bands import infer_bands


def test_insufficient():
    r = infer_bands(n_adsb=2, n_adsb_degraded=2)
    assert r["label"] == "insufficient_data"
    assert r["confidence"] == 0.0


def test_l1_likely_capped():
    r = infer_bands(n_adsb=100, n_adsb_degraded=40)
    assert r["label"] == "l1_likely"
    assert r["bands"] == ["L1"]
    assert 0.25 <= r["confidence"] <= 0.55


def test_ais_co_location_slight_boost():
    a = infer_bands(n_adsb=80, n_adsb_degraded=20, n_ais=0)
    b = infer_bands(n_adsb=80, n_adsb_degraded=20, n_ais=20, n_ais_same_cells=8)
    assert b["confidence"] > a["confidence"]
    assert b["confidence"] <= 0.58


def test_spoofing_like_not_a_band():
    r = infer_bands(n_adsb=40, n_adsb_degraded=0, n_high_nic_inconsistent=5)
    assert r["label"] == "spoofing_like"
    assert r["bands"] == []
    assert r["confidence"] < 0.5
