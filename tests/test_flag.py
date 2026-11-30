from storningsverket.adsb.flag import flag_observation
from storningsverket.config import FlaggingConfig

CFG = FlaggingConfig()


def _obs(**kwargs):
    base = {
        "icao": "4ac123",
        "lat": 57.7,
        "lon": 12.4,
        "nic": 8,
        "nac_p": 9,
        "msg_type": "adsb_icao",
        "mlat": [],
        "tisb": [],
    }
    base.update(kwargs)
    return base


def test_healthy_not_degraded():
    out = flag_observation(_obs(), CFG)
    assert out["degraded"] is False
    assert out["excluded_reason"] is None


def test_nic_below_7_is_degraded():
    out = flag_observation(_obs(nic=6), CFG)
    assert out["low_nic"] is True
    assert out["degraded"] is True


def test_nacp_below_8_is_degraded():
    out = flag_observation(_obs(nic=9, nac_p=7), CFG)
    assert out["low_nacp"] is True
    assert out["degraded"] is True


def test_missing_nic_is_unknown_not_bad():
    out = flag_observation(_obs(nic=None, nac_p=None), CFG)
    assert out["integrity_unknown"] is True
    assert out["degraded"] is False


def test_exclude_mlat():
    out = flag_observation(_obs(msg_type="mlat", nic=0), CFG)
    assert out["excluded_reason"] == "mlat"
    assert out["degraded"] is False


def test_exclude_tisb_tilde_hex():
    out = flag_observation(_obs(icao="~abc123", msg_type="tisb_icao"), CFG)
    assert out["excluded_reason"] == "tisb"


def test_exclude_no_position():
    out = flag_observation(_obs(lat=None, lon=None), CFG)
    assert out["excluded_reason"] == "no_pos"


def test_mlat_fields_on_position():
    out = flag_observation(_obs(msg_type="adsb_icao", mlat=["lat", "lon"]), CFG)
    assert out["excluded_reason"] == "mlat"
