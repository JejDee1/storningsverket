"""REGLAGE, help and dialogs must stay above the maps in C2, RUTNÄT and DELAD.

Leaflet puts its panes at z-index 400-1000. Before v0.3.1 the RUTNÄT map was not its own
stacking context, so those panes covered REGLAGE (z-index 15) in RUTNÄT and DELAD.
"""

import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "storningsverket" / "static"
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
LEAFLET_MAX = 1000  # .leaflet-top/.leaflet-bottom controls


def _z(var):
    m = re.search(r"--" + var + r":\s*(\d+)", CSS)
    assert m, var
    return int(m.group(1))


def test_maps_are_isolated_stacking_contexts():
    rule = re.search(r"#map, #alt-map, \.map-pane \{([^}]*)\}", CSS)
    assert rule and "isolation: isolate" in rule.group(1) and "z-index: 0" in rule.group(1)


def test_overlays_use_high_z_index_in_order():
    for sel, var in ((".reglage", "z-reglage"), (".help", "z-help"), (".home-dlg", "z-dialog"), (".ctx-menu", "z-ctx")):
        assert re.search(re.escape(sel) + r" \{[^}]*z-index: var\(--" + var + r"\)", CSS), sel
    # windows share one raise-on-click order from 1700 upward (ui40 bringToFront); the map menu stays above all
    assert LEAFLET_MAX < _z("z-reglage") < _z("z-dialog") < _z("z-help") < _z("z-ctx")


def _playwright_python():
    for cand in (sys.executable, "/tmp/stv-snap/.v/bin/python"):
        if Path(cand).exists() and subprocess.run([cand, "-c", "import playwright"], capture_output=True).returncode == 0:
            return cand
    return None


@pytest.mark.skipif(not shutil.which("google-chrome") and not shutil.which("chromium"), reason="no browser")
def test_browser_topmost_element_in_all_views(tmp_path, monkeypatch):
    """Real browser: elementFromPoint inside REGLAGE/help/dialog returns that element in every view."""
    py = _playwright_python()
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
    # No DISPLAY: headless Chrome's software WebGL fails if DISPLAY points at a dead X server.
    env = {"STV_CONFIG": str(cfg), "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    srv = subprocess.Popen([sys.executable, "-c", "from storningsverket.cli import main; main(['serve'])"], env={**env, "PYTHONPATH": str(ROOT / "src")},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request

        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        r = subprocess.run([py, str(ROOT / "scripts" / "check_stacking.py"), f"http://127.0.0.1:{port}/"],
                           env={**env, "STV_CHROME": chrome}, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stdout + r.stderr
        assert " 0 fel" in r.stdout
    finally:
        srv.terminate()
        srv.wait(timeout=10)
