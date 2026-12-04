"""Round 5: the radio must play in Firefox (no MSE for audio/mpeg; plain <audio> never starts on the
8 kbit/s MPEG-2.5 stream) - WebAudio decode path, MSE watchdog, DEBUG shows path and last error."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI40 = (ROOT / "src/storningsverket/static/ui40.js").read_text(encoding="utf-8")


def test_webaudio_path_and_fallbacks_present():
    assert "function startWa(" in UI40 and "decodeAudioData" in UI40
    assert "function mseToWebAudio(" in UI40  # MSE gives no metadata -> WebAudio
    i = UI40.index("if (r.ctx && MSE_OK && !WA_FORCE) startMse(r, r.url);")
    assert "else if (r.ctx) startWa(r, r.url);" in UI40[i:i + 200]  # Firefox: no MSE -> WebAudio, not plain <audio>
    assert "WA_OV" in UI40  # bit reservoir overlap
    assert '"relä WebAudio"' in UI40 and "senast: " in UI40  # DEBUG shows path + last error


def _browser_ok(kind: str) -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            if kind == "firefox":
                p.firefox.launch().close()
            return True
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.parametrize("engine,extra", [("firefox", []), ("chrome", ["--webaudio"])])
def test_mpeg25_tone_plays_in_engine(engine, extra):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg saknas")
    if engine == "chrome" and not Path("/usr/bin/google-chrome").exists():
        pytest.skip("chrome saknas")
    if engine == "firefox" and not _browser_ok("firefox"):
        pytest.skip("playwright firefox saknas")
    import socket
    import time

    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    import os
    import tempfile

    d = tempfile.mkdtemp()
    cfg = Path(d) / "config.yaml"
    cfg.write_text(f"data_dir: {d}\ndatabase: {d}/stv.sqlite\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("AISSTREAM")}
    srv = subprocess.Popen([sys.executable, "-m", "storningsverket", "--config", str(cfg), "serve", "--host", "127.0.0.1", "--port", str(port), "--no-pid"],
                           cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request

        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        r = subprocess.run([sys.executable, str(ROOT / "scripts/check_radio_engine.py"), f"http://127.0.0.1:{port}/", "--engine", engine, "--mock", "--secs", "10", *extra],
                           capture_output=True, text=True, timeout=240)
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-1000:]
        assert "relä WebAudio" in r.stdout
    finally:
        srv.terminate()
        srv.wait(10)
