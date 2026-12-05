"""v0.5.0 part c: OSINT jammer-site list (sources, confidence, prior) and AIS candidates."""
import os
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from jam_synth import scenario  # noqa: E402

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, session
from storningsverket.localize import auto, jam
from storningsverket.localize.shipcorr import candidates
from storningsverket.localize.sites import DEFAULT_SITES, apply_prior, validate

ROOT = Path(__file__).resolve().parents[1]


def test_default_sites_have_sources_and_confidence():
    assert len(DEFAULT_SITES) >= 5
    for s in DEFAULT_SITES:
        v = validate(s)
        assert v["confidence"] in ("hög", "medel", "låg")
        assert v["sources"] and all(x["url"].startswith("https://") for x in v["sources"])
    names = " ".join(s["name"] for s in DEFAULT_SITES)
    assert "Okunevo" in names and "Baltijsk" in names and "Petersburg" in names


def test_program_does_not_name_x_accounts():
    for p in (ROOT / "src").rglob("*"):
        if p.suffix in (".py", ".js", ".html", ".css", ".json"):
            t = p.read_text(encoding="utf-8", errors="ignore").lower()
            assert "auonsson" not in t and "threadreaderapp" not in t, p


def test_validate_rejects_bad_input():
    for bad in ({"name": ""}, {"name": "a", "lat": "x", "lon": 1}, {"name": "a", "lat": 1, "lon": 1, "confidence": "kanske"},
                {"name": "a", "lat": 1, "lon": 1, "sources": [{"url": "javascript:alert(1)"}]}):
        try:
            validate(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def _est(lat, lon):
    now = time.time()
    res = jam.estimate(scenario(lat, lon, now=now), now=now)
    return max(res["estimates"], key=lambda e: e["n_boundary"])


def test_prior_pulls_only_where_data_agree():
    site = [validate({"name": "T", "lat": 57.6, "lon": 18.1, "radius_km": 5, "confidence": "hög"})]
    e = _est(57.5, 18.0)
    a50 = e["area_50_km2"]
    apply_prior(e, site)
    assert e["site"]["name"] == "T" and e["prior_applied"]
    assert e["area_50_km2"] <= a50  # the prior can only sharpen where data already point
    far = _est(57.5, 18.0)
    lat0, lon0, a0 = far["lat"], far["lon"], far["area_50_km2"]
    apply_prior(far, [validate({"name": "Far", "lat": 63.0, "lon": 25.0, "radius_km": 5, "confidence": "hög"})])
    assert "site" not in far and (far["lat"], far["lon"]) == (lat0, lon0)
    assert abs(far["area_50_km2"] - a0) <= 0.05 * a0  # data override the list


def test_historic_sites_are_not_a_prior():
    e = _est(57.5, 18.0)
    cells0 = [c["p"] for c in e["cells"]]
    apply_prior(e, [validate({"name": "H", "lat": 57.5, "lon": 18.0, "radius_km": 5, "confidence": "hög", "status": "historisk"})])
    assert [c["p"] for c in e["cells"]] == cells0 and e["site"]["status"] == "historisk"


def test_ship_candidates_only_for_moving_sources():
    est = {"lat": 57.0, "lon": 18.0, "area_90_km2": 3000, "moving": True, "speed_kn": 12, "course_deg": 90}
    vs = [
        {"mmsi": "1", "name": "PASSAR", "lat": 57.05, "lon": 18.1, "sog": 11.5, "cog": 95},
        {"mmsi": "2", "name": "FEL KURS", "lat": 57.0, "lon": 18.05, "sog": 12, "cog": 270},
        {"mmsi": "3", "name": "LÅNGT BORT", "lat": 59.0, "lon": 18.0, "sog": 12, "cog": 90},
        {"mmsi": "4", "name": "FÖR LÅNGSAM", "lat": 57.0, "lon": 18.0, "sog": 0.1, "cog": 90},
    ]
    c = candidates(est, vs)
    assert [x["mmsi"] for x in c] == ["1"]
    assert candidates({**est, "moving": False}, vs) == []


def test_sites_api_roundtrip_and_label(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    app = create_app(settings)
    app.router.on_startup.clear()
    c = TestClient(app)
    d = c.get("/api/jammer-sites").json()
    assert len(d["sites"]) == len(DEFAULT_SITES) and d["geojson"]["features"]
    sites = d["sites"] + [{"name": "Testplats", "lat": 57.55, "lon": 18.05, "radius_km": 10, "confidence": "medel",
                           "sources": [{"title": "test", "url": "https://example.org/a"}]}]
    assert c.put("/api/jammer-sites", json={"sites": sites}, headers={"Origin": "https://evil.example"}).status_code == 403
    r = c.put("/api/jammer-sites", json={"sites": sites})
    assert r.status_code == 200 and len(r.json()["sites"]) == len(sites)
    assert c.put("/api/jammer-sites", json={"sites": [{"name": "x", "lat": 1, "lon": 1, "confidence": "?"}]}).status_code == 400
    with session(settings.db_path) as conn:
        insert_observations(conn, scenario(57.5, 18.0))
    res = auto.run_once(settings)
    e = max(res["estimates"], key=lambda x: x["n_boundary"])
    assert e["site"]["name"] == "Testplats" and "nära OSINT-plats Testplats" in e["label"]
