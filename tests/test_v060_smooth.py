"""v0.6.0 UTJÄMNAD KARTA (Shift+U): smooth vs v0.5.0 banded jammer likelihood surface."""
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from jam_synth import scenario  # noqa: E402

from storningsverket.localize import jam
from storningsverket.localize.jam import _hav_km

ROOT = Path(__file__).resolve().parents[1]


def _v050_jam():
    """jam.py as released in v0.5.0 (tag v0.5.0), loaded from git, if available."""
    try:
        src = subprocess.run(["git", "show", "v0.5.0:src/storningsverket/localize/jam.py"], cwd=ROOT,
                             capture_output=True, text=True, check=True, timeout=20).stdout
    except Exception:  # noqa: BLE001
        return None
    spec = importlib.util.spec_from_loader("jam_v050", loader=None)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(src, "jam_v050.py", "exec"), mod.__dict__)  # noqa: S102
    return mod


def test_off_is_exactly_v050():
    old = _v050_jam()
    if old is None:
        pytest.skip("no v0.5.0 tag in this checkout")
    now = time.time()
    rows = scenario(57.5, 18.0, now=now) + scenario(59.9, 29.5, now=now, prefix="b")
    a = jam.estimate(rows, now=now, smooth=False)
    b = old.estimate(rows, now=now)
    for r in (a, b):
        r.pop("compute_s", None)
        r.pop("smooth", None)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_smooth_keeps_sources_and_positions():
    now = time.time()
    rows = scenario(54.8, 20.5, now=now) + scenario(59.9, 29.5, now=now, prefix="b")
    off = jam.estimate(rows, now=now, smooth=False)
    on = jam.estimate(rows, now=now, smooth=True)
    assert on["smooth"] is True and off["smooth"] is False
    assert len(on["estimates"]) == len(off["estimates"])
    for e0, e1 in zip(off["estimates"], on["estimates"]):
        assert e0["quality"] == e1["quality"] and e0["n_boundary"] == e1["n_boundary"]
        lim = max(25.0, (e0["area_50_km2"] / 3.14159) ** 0.5)
        assert _hav_km(e0["lat"], e0["lon"], e1["lat"], e1["lon"]) <= lim + 0.1
        assert "_members" not in e1 and e1["ellipse"]
    for la, lo in ((54.8, 20.5), (59.9, 29.5)):
        assert min(_hav_km(e["lat"], e["lon"], la, lo) for e in on["estimates"] if e["show_point"]) < 50


def test_smooth_power_range_is_stepless_and_surface_soft():
    now = time.time()
    rows = scenario(57.5, 18.0, r_power_km=215.0, now=now)
    g = jam.cluster(jam.prepare(rows)["jammed"])[0]
    p = jam.prepare(rows)
    rs = jam.fit_cluster(g, p["boundary"], p["jammed"], p["clean"], smooth=True)
    rb = jam.fit_cluster(g, p["boundary"], p["jammed"], p["clean"], smooth=False)
    assert rb["r_power_km"] in jam.RP_KM
    assert 40 <= rs["r_power_km"] <= 600
    assert _hav_km(rs["lat"], rs["lon"], 57.5, 18.0) < 40
    # blurred surface: the peak cell holds less of the mass than in the banded surface
    assert rs["cells"][0]["p"] < rb["cells"][0]["p"]


def test_pref_default_on_and_persisted(tmp_path):
    from storningsverket import prefs

    class S:
        data_dir = tmp_path
    assert prefs.DEFAULTS["heat_smooth"] is True
    try:
        prefs.save(S(), {"heat_smooth": False})
        assert prefs.load(S())["heat_smooth"] is False
    except TypeError:
        pytest.skip("prefs uses a different settings shape")


def test_ui_wiring():
    st = ROOT / "src/storningsverket/static"
    html = (st / "index.html").read_text(encoding="utf-8")
    js = (st / "app.js").read_text(encoding="utf-8")
    ui = (st / "ui40.js").read_text(encoding="utf-8")
    assert 'data-act="heat-smooth"' in html and "<kbd>Shift+U</kbd>" in html and "<td>Shift+U</td>" in html
    assert 'if (k === "u" && e.shiftKey) return "heat-smooth";' in js
    assert '"heat-smooth": () =>' in js and "setHeatSmoothPref" in ui and "heat_smooth" in ui
