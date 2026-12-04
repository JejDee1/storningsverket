"""Radio playback per browser engine (round 5): Firefox (WebAudio decode path), Chrome/Edge (MSE, or
WebAudio when forced with ?radio=webaudio). Opens stations through a trusted click, then samples the
receiver state every second: path, time to first sound, played seconds, NIVÅ level, last error.

    python scripts/check_radio_engine.py http://127.0.0.1:8770/ --engine firefox|chrome|edge [--webaudio] [--secs 20]

Pass: every station plays within 8 s and its play clock advances ~real time; the ATIS station (continuous
speech) must show a level above -60 dBFS. Needs internet (flygradiolive.se).
"""
from __future__ import annotations

import argparse
import http.server
import json
import threading
import time
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

STATIONS = [
    {"icao": "ESGG", "key": "alingsas_119_055", "freq": "119.055", "name": "Göteborg/Landvetter 119.055"},
    {"icao": "ESGG", "key": "alingsas_118_375", "freq": "118.375", "name": "Landvetter TWR"},
    {"icao": "ESSA", "key": "arlanda_atis", "freq": "119.000", "name": "Arlanda ATIS", "speech": True},
]
def tone_mpeg25() -> bytes:
    """40 bytes of 0x55 padding + 8 kHz mono 8 kbit/s MP3 (MPEG-2.5), like Flygradio Live."""
    ff = shutil.which("ffmpeg")
    if not ff:
        sys.exit("ffmpeg saknas")
    with tempfile.TemporaryDirectory() as d:
        out = d + "/t.mp3"
        subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=700:duration=60", "-ac", "1", "-ar", "8000", "-b:a", "8k",
                        "-write_xing", "0", "-id3v2_version", "0", out], check=True)
        data = open(out, "rb").read()
    assert ((data[1] >> 3) & 3) == 0, "not MPEG-2.5"
    return b"\x55" * 40 + data


class _Paced(http.server.BaseHTTPRequestHandler):
    """Streams the tone at real-time pace (8 kbit/s = 1000 B/s) like the relay does."""
    data = b""

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin") or "*")
        self.end_headers()
        try:
            self.wfile.write(self.data[:2040]); self.wfile.flush()  # small burst on connect (like Icecast)
            pos = 2040
            while pos < len(self.data):
                time.sleep(0.25)
                self.wfile.write(self.data[pos:pos + 250]); self.wfile.flush(); pos += 250
        except OSError:
            pass

    def log_message(self, *a):  # noqa: D401
        pass


EXE = {"chrome": "/usr/bin/google-chrome", "edge": "/usr/bin/microsoft-edge-stable"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--engine", default="firefox", choices=["firefox", "chrome", "edge"])
    ap.add_argument("--webaudio", action="store_true", help="force the WebAudio path in Chromium")
    ap.add_argument("--secs", type=int, default=20)
    ap.add_argument("--mock", action="store_true", help="local MPEG-2.5 tone instead of the live relay (level must show)")
    a = ap.parse_args()
    url = a.url + ("?radio=webaudio" if a.webaudio else "")
    fails: list[str] = []
    with sync_playwright() as p:
        if a.engine == "firefox":
            b = p.firefox.launch(firefox_user_prefs={"media.autoplay.default": 1, "media.autoplay.blocking_policy": 1})
        else:
            b = p.chromium.launch(executable_path=EXE[a.engine], args=["--no-sandbox", "--use-gl=swiftshader", "--enable-webgl", "--autoplay-policy=user-gesture-required"])
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        if a.mock:
            _Paced.data = tone_mpeg25()
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Paced)
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            ctx.route("**/api/radio/relay", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "base": base, "port": 1, "max": 6, "active": 0})))
        page = ctx.new_page()
        logs: list[str] = []
        page.on("console", lambda m: m.type in ("error", "warning") and logs.append(m.text[:160]))
        page.goto(url)
        page.evaluate("() => fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ radio_player: true }) })")
        page.evaluate("() => { localStorage.setItem('stv.test.noauto','1'); localStorage.setItem('stv.atc','0'); }"); page.reload()
        page.wait_for_function("() => window.STV40 && window.STV40.playRadio", timeout=90000)
        page.wait_for_timeout(2500)
        env = page.evaluate("() => ({ ua: navigator.userAgent, mse: !!(window.MediaSource && MediaSource.isTypeSupported('audio/mpeg')) })")
        print("engine", a.engine, "|", env["ua"], "| MSE audio/mpeg", env["mse"])
        page.evaluate("""(sts) => sts.forEach((s, i) => { const b = document.createElement('button'); b.id = 'tst-' + i; b.textContent = s.key;
            b.style.cssText = 'position:fixed;left:' + (4 + i * 90) + 'px;top:2px;z-index:99999;font-size:9px';
            b.onclick = () => window.STV40.playRadio(s); document.body.appendChild(b); })""", STATIONS)
        for i in range(len(STATIONS)):
            page.click(f"#tst-{i}")
            page.wait_for_timeout(150)
        hist: dict[str, list] = {s["key"]: [] for s in STATIONS}
        for sec in range(1, a.secs + 1):
            page.wait_for_timeout(1000)
            for st in page.evaluate("() => window.STV40.radioStates()"):
                hist.setdefault(st["key"], []).append((sec, st))
        dbg = page.evaluate("() => [...document.querySelectorAll('[data-r=\"dbg\"]')].map((e) => e.textContent)")
        for s in STATIONS:
            h = hist.get(s["key"]) or []
            last = h[-1][1] if h else {}
            first = next((sec for sec, st in h if st.get("playing")), None)
            t_first = next((st.get("time", 0) for sec, st in h if st.get("playing")), 0)
            played = (last.get("time") or 0) - t_first
            span = a.secs - (first or a.secs)
            dbs = [st.get("db") for _, st in h if st.get("db") is not None]
            mx = max(dbs) if dbs else None
            ok = first is not None and first <= 8 and played >= 0.7 * span and (not (s.get("speech") or a.mock) or (mx is not None and mx > -60))
            print(f"  {'OK ' if ok else 'FEL'} {s['name']:30s} path {last.get('mode','–'):14s} first sound {first if first else '–'} s  played {played:5.1f} s of {span} s"
                  f"  max level {mx if mx is None else round(mx, 1)} dBFS  state {last.get('state','')}  {('err ' + last['lastErr']) if last.get('lastErr') else ''}")
            if not ok:
                fails.append(s["key"])
        for d in dbg:
            if d.strip():
                print("  ", d.strip()[:200])
        if logs:
            print("  console:", json.dumps(logs[:5], ensure_ascii=False))
        b.close()
    print("RESULTAT:", "OK" if not fails else "FEL " + ", ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
