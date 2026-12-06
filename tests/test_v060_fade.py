"""v0.6.0: targets fade from 60 s age until they are removed (symbol and label)."""
import time
from datetime import datetime, timezone
from pathlib import Path

from storningsverket.display import aircraft_fresh, vessels_fresh

JS = (Path(__file__).resolve().parents[1] / "src/storningsverket/static/app.js").read_text(encoding="utf-8")


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_aircraft_fade_60_to_120():
    now = time.time()
    rows = [{"icao": f"a{i}", "ts": _iso(now - age)} for i, age in enumerate((10, 60, 90, 119, 130))]
    out = {r["icao"]: r["stale"] for r in aircraft_fresh(rows, {}, now=now)}
    assert out["a0"] == 0 and out["a1"] <= 0.02 and 0.45 <= out["a2"] <= 0.55 and out["a3"] > 0.95 and "a4" not in out


def test_ships_fade_from_60_until_removal():
    now = time.time()
    rows = [{"mmsi": 1, "pos_ts": _iso(now - 59)}, {"mmsi": 2, "pos_ts": _iso(now - 330)},
            {"mmsi": 3, "pos_ts": _iso(now - 630), "nav_stat": 5}, {"mmsi": 4, "pos_ts": _iso(now - 700)}]
    out = {r["mmsi"]: r["stale"] for r in vessels_fresh(rows, {}, now=now)}
    assert out[1] <= 0.01 and 0.45 <= out[2] <= 0.55 and 0.45 <= out[3] <= 0.55 and 4 not in out


def test_map_layers_use_the_fade():
    assert 'const FADE_OPACITY = ["-", 1, ["*", 0.8, ["coalesce", ["get", "stale"], 0]]];' in JS
    assert JS.count('"icon-opacity": FADE_OPACITY') == 2 and JS.count('"text-opacity": FADE_OPACITY') == 2
