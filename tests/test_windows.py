"""Popups and windows: no overflow, crisp placement, DYGNSRAPPORT (v0.4.0 fix)."""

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


def _playwright_python():
    for cand in (sys.executable, "/tmp/stv-snap/.v/bin/python"):
        if Path(cand).exists() and subprocess.run([cand, "-c", "import playwright"], capture_output=True).returncode == 0:
            return cand
    return None


HTML = (STATIC / "index.html").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")
UI40 = (STATIC / "ui40.js").read_text(encoding="utf-8")


def test_radio_window_source_link_on_own_row():
    i = HTML.index('id="radio-win"')
    win = HTML[i:HTML.index("</div>\n  </div>", i)]
    btns = win[win.index('class="rw-btns"'):]
    btns = btns[:btns.index("</div>")]
    assert "radio-src" not in btns, "källa-länken ska ligga på egen rad, inte i knappraden"
    assert 'class="rw-src"' in win
    assert re.search(r"\.rw-btns \{[^}]*flex-wrap: wrap", CSS)
    assert re.search(r"\.radio-win \*[^{]*\{[^}]*box-sizing: border-box[^}]*min-width: 0", CSS)


def test_no_blurry_centering_or_text_rendering():
    assert "text-rendering: geometricPrecision" not in CSS
    for sel in (".range-readout", ".playback-bar", ".stv-toast", ".geo-quality", ".toast40"):
        rule = re.search(re.escape(sel) + r" \{[^}]*\}", CSS).group(0)
        assert "translateX(-50%)" not in rule, sel
    assert "function snap(" in UI40 and "function snapPx(" in APP


def test_dygnsrapport_button_between_help_and_close_cards():
    i_help, i_dr, i_close = HTML.index('id="help-btn"'), HTML.index('id="dr-btn"'), HTML.index('id="close-all-cards"')
    assert i_help < i_dr < i_close
    assert ">DYGNSRAPPORT</button>" in HTML
    assert 'if (k === "d" && e.shiftKey) return "daily-report";' in APP
    assert '"daily-report": () =>' in APP
    # Shift+D must not already be bound to something else
    assert APP.count('k === "d" && e.shiftKey') == 1
    for needle in ("◀ FÖREGÅENDE", "NÄSTA ▶", 'id="dr-day"', 'id="dr-area"'):
        assert needle in HTML
    assert "INGEN DYGNSRAPPORT ÄNNU" in UI40
    assert "DYGNSRAPPORT (Shift+D)" in HTML  # HJÄLP


@pytest.mark.skipif(not shutil.which("google-chrome") and not shutil.which("chromium"), reason="no browser")
def test_browser_windows_no_overflow(tmp_path, monkeypatch):
    """Real browser: every popup/window keeps its content inside its border (1440 px at 100 % and 150 %)."""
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
        r = subprocess.run([py, str(ROOT / "scripts" / "check_windows.py"), f"http://127.0.0.1:{port}/", "--quick", "--only", "dygnsrapport,dygnsrapport-tom,dygnsrapport-omraden,flygradio,flygplats,installningar,sensorer,reglage,hjalp,startguide,rapportarkiv,handelsearkiv,lagesstatistik,lokalisering-x4,osint,debug,pejlplats,kartmeny"],
                           env={**env, "STV_CHROME": chrome}, capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stdout + r.stderr
        assert ", 0 fel" in r.stdout
        if shutil.which("ffmpeg"):  # several MOTTAGARE + dock (mocked relay/stream)
            r = subprocess.run([py, str(ROOT / "scripts" / "check_radio_multi.py"), f"http://127.0.0.1:{port}/"],
                               env={**env, "STV_CHROME": chrome}, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, r.stdout + r.stderr
            assert ", 0 fel" in r.stdout
    finally:
        srv.terminate()
        srv.wait(timeout=10)

