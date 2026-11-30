from storningsverket.infer.confidence import score_confidence


def test_agreement_and_notam_raise_score():
    weak = score_confidence(n_degraded=2, n_red_hex=0)
    assert weak["confidence"] <= 0.25
    strong = score_confidence(
        n_degraded=20,
        n_red_hex=4,
        n_yellow_hex=2,
        horizon={"lat": 57.5, "lon": 13.0},
        nls={"lat": 57.52, "lon": 13.05},
        n_notam_hits=2,
        ew_confidence=0.5,
        quiet_24h=False,
        hours_since_alert=2.0,
    )
    assert strong["confidence"] > weak["confidence"]
    assert 0.5 <= strong["confidence"] <= 1.0
    assert "0.25*sample" in strong["formula"]


def test_quiet_period_lowers_persistence():
    a = score_confidence(n_degraded=15, n_red_hex=3, quiet_24h=False, hours_since_alert=1.0)
    b = score_confidence(n_degraded=15, n_red_hex=3, quiet_24h=True, hours_since_alert=30.0)
    assert b["terms"]["persistence"] == 0.0
    assert b["confidence"] < a["confidence"]
