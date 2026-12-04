"""UI check for the opt-in in-app ATC radio (Playwright, mock stream; no real audio is fetched).

    STV_URL=http://127.0.0.1:8770/ python scripts/check_radio_player.py [--shot PATH]

1. Toggle OFF (default): LYSSNA on an airport opens flygradiolive.se in a new browser tab.
2. Toggle ON: LYSSNA opens the STV receiver window, plays the (mocked) stream, the level meter
   moves, STOPPA and ✕ stop it and drop the connection. The toggle is turned off again at the end.
"""
from __future__ import annotations

import io
import math
import os
import random
import struct
import sys
import wave

import json
from playwright.sync_api import sync_playwright

URL = os.environ.get("STV_URL", "http://127.0.0.1:8770/")
SHOT = sys.argv[sys.argv.index("--shot") + 1] if "--shot" in sys.argv else None


def mock_wav(seconds: int = 30, rate: int = 8000) -> bytes:
    """Radio-like test signal: speech-band bursts with noise, silence between."""
    rnd = random.Random(1)
    frames = bytearray()
    for n in range(seconds * rate):
        t = n / rate
        on = (t % 3.0) < 1.6
        v = (0.35 * math.sin(2 * math.pi * 640 * t) * (0.6 + 0.4 * math.sin(2 * math.pi * 3 * t)) if on else 0.0) + rnd.uniform(-0.01, 0.01)
        frames += struct.pack("<h", int(max(-1, min(1, v)) * 32000))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


FAKE = "http://127.0.0.1:59997"


def mock_mp3() -> bytes:
    import os
    import shutil
    import subprocess
    import tempfile

    out = os.path.join(tempfile.mkdtemp(), "t.mp3")
    # a tone with pauses, so NIVÅ moves and the state switches MOTTAGNING / TYST
    subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=700:duration=30,volume='if(lt(mod(t,2),1),1,0)':eval=frame", "-ac", "1", "-ar", "16000", "-b:a", "8k", out], check=True)
    return open(out, "rb").read()


def main() -> int:
    ok = fail = 0
    stream_hits: list[str] = []

    def check(cond: bool, name: str, info: str = "") -> None:
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1
        print(("OK   " if cond else "FEL  ") + name + (f"  ({info})" if info else ""), flush=True)

    wav = mock_wav()  # noqa: F841 (kept for the direct fallback)
    mp3 = mock_mp3()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        ctx = b.new_context(viewport={"width": 1440, "height": 900})

        def live(route):
            stream_hits.append(route.request.url)
            route.fulfill(status=200, body=mp3, headers={"Content-Type": "audio/mpeg", "Access-Control-Allow-Origin": "*"})

        # the local pass-through (127.0.0.1) is mocked: same URL scheme, a generated MP3 tone
        ctx.route(FAKE + "/live/**", live)
        ctx.route("https://flygradiolive.se/live/**", live)
        ctx.route("**/api/radio/relay", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "base": FAKE, "port": 59997, "max": 6})))
        ctx.route("https://flygradiolive.se/", lambda r: r.fulfill(status=200, body="<html><title>Flygradio Live (test)</title></html>", headers={"Content-Type": "text/html"}))
        page = ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded")
        page.evaluate("() => localStorage.setItem('stv.test.noauto','1')")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => window.STV && window.STV40", timeout=30000)
        page.wait_for_timeout(3000)
        page.evaluate("() => window.STV40.setRadioPlayerPref(false)")
        page.wait_for_timeout(300)
        props = {"icao": "ESGG", "name": "Göteborg Landvetter Airport", "kind": "civil",
                 "freqs": [{"role": "TWR", "role_sv": "Torn", "name": "Göteborg Landvetter", "freq": "118.600"}]}
        page.evaluate("(p) => window.STV40.openRadioBox(p, null)", props)
        with ctx.expect_page(timeout=8000) as pop:
            page.click(".rad-listen")
        newp = pop.value
        newp.wait_for_load_state("domcontentloaded")
        check(newp.url.startswith("https://flygradiolive.se/"), "AV: LYSSNA öppnar flygradiolive.se i webbläsaren", newp.url)
        check(page.evaluate("() => document.getElementById('radio-win').classList.contains('hidden')"), "AV: inget spelarfönster")
        check(not stream_hits, "AV: ingen ström hämtas av STV", str(len(stream_hits)))
        newp.close()

        page.evaluate("() => window.STV40.setRadioPlayerPref(true)")
        page.wait_for_timeout(400)
        page.evaluate("(p) => window.STV40.openRadioBox(p, null)", props)
        check(page.locator(".rad-play").count() == 1, "PÅ: ▶ per frekvens i målrutan")
        page.click(".rad-listen")
        page.wait_for_timeout(4500)
        vis = page.evaluate("() => !document.getElementById('radio-win').classList.contains('hidden')")
        check(vis, "PÅ: STV-mottagarfönstret öppnas")
        check(page.inner_text("#radio-freq") == "118.600", "PÅ: frekvens som stor avläsning", page.inner_text("#radio-freq"))
        check("ESGG" in page.inner_text("#radio-icao"), "PÅ: ICAO visas")
        check(any(u.endswith("/live/landvetter_twr.mp3") for u in stream_hits), "PÅ: strömmen spelas via den lokala genomkopplingen (127.0.0.1/live/<station>.mp3)", ", ".join(stream_hits)[:120])
        lit = page.evaluate("() => document.querySelectorAll('#radio-level i.on').length")
        sig = page.evaluate("() => document.querySelectorAll('#radio-signal i.on').length")
        check(sig > 0, "PÅ: signalmätare", str(sig))
        states = set()
        for _ in range(16):
            states.add(page.inner_text("#radio-state"))
            lit = max(lit, page.evaluate("() => document.querySelectorAll('#radio-level i.on').length"))
            page.wait_for_timeout(250)
        check(lit > 3, "PÅ: nivåmätare (AnalyserNode) rör sig", str(lit))
        check("MOTTAGNING" in states and "TYST" in states, "PÅ: lägesrad MOTTAGNING / TYST", ", ".join(sorted(states)))
        page.fill("#radio-volume", "30")
        page.dispatch_event("#radio-volume", "input")
        if SHOT:
            # wait for a transmission so the meters show a level
            for _ in range(20):
                if page.inner_text("#radio-state") == "MOTTAGNING":
                    break
                page.wait_for_timeout(150)
            page.bring_to_front()
            page.evaluate("() => window.STV.map.triggerRepaint()")
            page.wait_for_timeout(1500)
            page.wait_for_function("() => window.STV.map.areTilesLoaded()", timeout=15000)
            page.screenshot(path=SHOT)
        n0 = len(stream_hits)
        page.click("#radio-stop")
        page.wait_for_timeout(500)
        check(page.inner_text("#radio-state") == "STOPPAD", "STOPPA stoppar")
        check(page.evaluate("() => document.querySelectorAll('#radio-level i.on').length") == 0, "STOPPA: nivåmätaren nollas")
        page.focus("#radio-win")
        page.keyboard.press("l")
        page.wait_for_timeout(2500)
        check(len(stream_hits) > n0, "tangent L startar igen (en ström)")
        page.click("#radio-win-close")
        page.wait_for_timeout(500)
        check(page.evaluate("() => document.getElementById('radio-win').classList.contains('hidden')"), "✕ stänger och stoppar")
        page.evaluate("() => window.STV40.setRadioPlayerPref(false)")
        page.wait_for_timeout(300)
        ctx.close()
        b.close()
    print(f"RESULTAT: {ok} kontroller OK, {fail} fel")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
