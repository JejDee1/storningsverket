from storningsverket.infer.ew import classify_ew


def test_wide_area():
    rows = [{"icao": f"{i:06x}", "nic": 0, "degraded": 1, "ts": "2026-11-30T12:00:00Z"} for i in range(20)]
    rows += [{"icao": f"g{i:04x}", "nic": 8, "degraded": 0, "ts": "2026-11-30T12:00:00Z"} for i in range(10)]
    r = classify_ew(rows)
    assert r["label"] == "wide_area_degradation"
    assert r["confidence"] <= 0.55


def test_intermittent():
    rows = []
    for icao in ("abc001", "abc002", "abc003"):
        for j, deg in enumerate((0, 1, 0, 1)):
            rows.append({"icao": icao, "nic": 0 if deg else 8, "degraded": deg, "ts": f"2026-11-30T12:0{j}:00Z"})
    r = classify_ew(rows)
    assert r["label"] == "intermittent"


def test_spoof_like():
    rows = [
        {"icao": f"{i:06x}", "nic": 8, "degraded": 0, "track_inconsistent": 1, "ts": "t"}
        for i in range(6)
    ]
    r = classify_ew(rows)
    assert r["label"] == "spoof_like"
    assert r["confidence"] <= 0.5
