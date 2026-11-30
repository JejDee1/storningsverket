from storningsverket.config import load_settings
from storningsverket.geo import haversine_m
from storningsverket.localize.estimate import localize_observations
from storningsverket.localize.geometry import radio_horizon_m
from storningsverket.localize.horizon import first_unique_nic16, schaefer_crossings
from storningsverket.localize.synthetic import make_scenario


def test_nic16_selection_skips_nic0_schaefer_does_not():
    rows = make_scenario(jam_lat=57.5, jam_lon=13.0, fill_horizon=True, n_tracks=8)
    assert first_unique_nic16(rows) == []  # synthetic drops 8 -> 0, never 1-6
    assert len(schaefer_crossings(rows)) >= 8


def test_strong_jammer_horizon_recovers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    jam_lat, jam_lon = 57.50, 13.00
    rows = make_scenario(jam_lat=jam_lat, jam_lon=jam_lon, fill_horizon=True, n_tracks=16)
    settings = load_settings()
    settings.home.lat, settings.home.lon = 57.70, 12.40
    result = localize_observations(rows, settings)
    assert result["horizon"] is not None
    err_km = haversine_m(jam_lat, jam_lon, result["horizon"]["lat"], result["horizon"]["lon"]) / 1000.0
    assert err_km < 25.0, err_km
    assert result["horizon_sample_kind"] == "schaefer_crossings"


def test_weak_jammer_nls_beats_horizon(tmp_path, monkeypatch):
    """Critique: horizon method is biased when the jammed radius is well inside the radio horizon."""
    monkeypatch.chdir(tmp_path)
    jam_lat, jam_lon = 57.50, 13.00
    rows = make_scenario(jam_lat=jam_lat, jam_lon=jam_lon, fill_horizon=False, n_tracks=16)
    settings = load_settings()
    settings.home.lat, settings.home.lon = 57.70, 12.40
    result = localize_observations(rows, settings)
    assert result["nls"] is not None
    assert result["horizon"] is not None
    nls_err = haversine_m(jam_lat, jam_lon, result["nls"]["lat"], result["nls"]["lon"]) / 1000.0
    hor_err = haversine_m(jam_lat, jam_lon, result["horizon"]["lat"], result["horizon"]["lon"]) / 1000.0
    # The correction: do not trust the horizon fit alone for a short-range jammer.
    assert nls_err < hor_err
    assert nls_err < 40.0, nls_err
    rh = radio_horizon_m(10.0, 35000 * 0.3048) / 1000.0
    assert hor_err > 30.0  # systematically too far out
    assert rh > 200.0  # sanity: cruise radio horizon is hundreds of km
