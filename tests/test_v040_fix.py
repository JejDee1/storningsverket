"""v0.4.0 rebuild fixes: calm zoom-adaptive H3 hexes, lit toggles, window order, follow cards."""
from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from storningsverket.adsb.ingest import process_payload
from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import insert_observations, session, upsert_hex_stats

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "src/storningsverket/static/app.js").read_text(encoding="utf-8")
FIXTURE = Path(__file__).parent / "fixtures" / "adsb_sample.json"


def test_hexes_finer_resolution_same_bucket(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    result = process_payload(json.loads(FIXTURE.read_text(encoding="utf-8")), settings, "fixture")
    with session(settings.db_path) as conn:
        insert_observations(conn, result["observations"])
        upsert_hex_stats(conn, result["hexes"])
    app = create_app(settings)
    app.router.on_startup.clear()
    c = TestClient(app)
    base = c.get("/api/hexes").json()
    assert base["res"] == settings.aggregation.h3_resolution and base["features"]
    fine = c.get("/api/hexes?res=7").json()
    assert fine["res"] == 7
    import h3

    cells = [f["properties"]["h3_cell"] for f in fine["features"]]
    assert cells and all(h3.get_resolution(x) == 7 for x in cells)
    assert {f["properties"]["bucket_start"] for f in fine["features"]} == {base["features"][0]["properties"]["bucket_start"]}
    # same aircraft, just split finer
    tot = lambda fc: sum(f["properties"]["n_good"] + f["properties"]["n_bad"] + f["properties"]["n_unknown"] for f in fc["features"])  # noqa: E731
    assert tot(fine) == tot(base)
    assert c.get("/api/hexes?res=12").json()["res"] == settings.aggregation.h3_resolution  # capped


def test_hex_style_calm():
    i = APP.index('id: "hex-fill"')
    block = APP[i:APP.index('id: "hex-line"') + 600]
    # round 4: only disturbed cells are drawn at all (fill and outline), healthy ones never
    assert block.count('filter: ["match", ["get", "band"], ["red", "yellow"], true, false]') == 2
    assert '"green"' not in block.split('"fill-color"')[0]
    assert '"line-width": 0.8' not in block
    assert "function hexRes()" in APP and '"?res=" + hexRes()' in APP


def _py():
    venv = ROOT / ".venv" / "bin" / "python"
    for p in (str(venv), sys.executable):
        if Path(p).exists() and subprocess.run([p, "-c", "import playwright"], capture_output=True).returncode == 0:
            return p
    return None


@pytest.mark.skipif(not shutil.which("google-chrome") and not shutil.which("chromium"), reason="no browser")
@pytest.mark.parametrize("script", ["check_toggles.py", "check_follow_smooth.py"])
def test_browser_toggles_windows_follow(tmp_path, script):
    """Every toggle lights up (aria-pressed + cyan) and follows its state; LYSSNA brings MOTTAGARE above
    REGLAGE; pinned target boxes follow the map within a couple of pixels."""
    py = _py()
    if not py:
        pytest.skip("playwright not installed")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        f"data_dir: {tmp_path}/data\ndatabase: {tmp_path}/data/stv.sqlite\nport: {port}\n"
        f"adsb: {{sources: [adsb.fi], poll_seconds: 3600, readsb_url: {tmp_path}/none.json}}\n"
        "ais: {enabled: false}\ncrosscheck: {enabled: false}\nreports: {auto: false}\nnotifications: {enabled: false}\n"
        "coverage: {enabled: false}\n",
        encoding="utf-8",
    )
    env = {"STV_CONFIG": str(cfg), "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    srv = subprocess.Popen([sys.executable, "-c", "from storningsverket.cli import main; main(['serve'])"],
                           env={**env, "PYTHONPATH": str(ROOT / "src")}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request

        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        r = subprocess.run([py, str(ROOT / "scripts" / script), f"http://127.0.0.1:{port}/"],
                           env={**env, "STV_CHROME": chrome}, capture_output=True, text=True, timeout=900)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    finally:
        srv.terminate()
        srv.wait(timeout=10)
