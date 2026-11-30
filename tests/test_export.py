from storningsverket.api.main import _hex_feature
from storningsverket.export import build_geojson, geojson_to_kml
from storningsverket.geo import cell_to_h3


def test_geojson_and_kml_layers():
    cell = cell_to_h3(57.7, 12.4, 5)
    hexes = [
        {
            "h3_cell": cell,
            "band": "red",
            "pct_bad": 20,
            "n_good": 4,
            "n_bad": 6,
            "n_unknown": 0,
            "bucket_start": "2026-11-30T12:00:00Z",
        }
    ]
    aircraft = [{"icao": "abc123", "lat": 57.7, "lon": 12.4, "flight": "SAS", "nic": 8, "nac_p": 9, "degraded": 0, "source": "adsb.fi"}]
    vessels = [{"mmsi": "265000001", "lat": 57.8, "lon": 12.5, "name": "X", "source": "digitraffic", "sog": 5}]
    locs = [{"lat": 57.5, "lon": 13.0, "method": "radio_horizon", "n_samples": 8}]
    notams = [{"lat": 57.7, "lon": 12.4, "notam_id": "A1/26", "gnss_related": 1}]
    fc = build_geojson(
        hexes=hexes, aircraft=aircraft, vessels=vessels, localizations=locs, notams=notams, hex_feature=_hex_feature
    )
    layers = {f["properties"]["layer"] for f in fc["features"]}
    assert layers == {"hex", "aircraft", "vessel", "localization", "notam"}
    kml = geojson_to_kml(fc)
    assert "kml" in kml
    assert "abc123" in kml
    assert "LinearRing" in kml
