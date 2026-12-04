"""Offline check of several MOTTAGARE at once + minimise/restore dock (no internet needed).

The relay and the stream are mocked (a generated 8 kbit/s MP3 tone), so this runs in CI:
  python scripts/check_radio_multi.py http://127.0.0.1:8000/ [--shot PATH]
Checks: one window per station with its own audio element, volume and mute; reopening the same
station focuses its window; the 7th station is refused with a message; – minimises into the dock
(above the status bar, no clipped text) and the audio keeps playing; a chip restores; Shift+A
minimises/restores all; windows and the dock take part in the shared z-order.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

FAKE = "http://127.0.0.1:59998"
ST = [("ESIB", "satenas_twr", "128.200", "Såtenäs F7 TWR"), ("ESGG", "alingsas_119_055", "119.055", "Göteborg TWR"),
      ("ESSA", "arlanda_twr", "118.500", "Arlanda Tower"), ("ESSB", "bromma_twr", "118.100", "Bromma Tower"),
      ("ESSA", "arlanda_atis", "119.000", "Arlanda ATIS"), ("ESGG", "alingsas_118_375", "118.375", "Landvetter ATIS"),
      ("ESGP", "save_twr", "118.250", "Säve Tower")]


def tone() -> bytes:
    ff = shutil.which("ffmpeg")
    if not ff:
        sys.exit("ffmpeg saknas")
    out = os.path.join(tempfile.mkdtemp(), "t.mp3")
    subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=700:duration=40", "-ac", "1", "-ar", "16000", "-b:a", "8k", out], check=True)
    return open(out, "rb").read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--shot", default="")
    a = ap.parse_args()
    mp3 = tone()
    fails: list[str] = []
    n = 0

    def check(ok: bool, what: str, extra: object = "") -> None:
        nonlocal n
        n += 1
        print(("OK  " if ok else "FEL ") + what + (f"  {extra}" if extra not in ("", None) else ""))
        if not ok:
            fails.append(what)

    exe = os.environ.get("STV_CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=exe, args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        ctx = b.new_context(viewport={"width": 1440, "height": 900})
        ctx.route("**/api/prefs", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"radio_player": True, "aircraft_photos": True, "track_minutes": 5})))
        ctx.route("**/api/radio/relay", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "base": FAKE, "port": 59998, "max": 6, "active": 0})))
        ctx.route("**/api/radio/resolve*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": False, "error": "test"})))
        ctx.route(FAKE + "/live/**", lambda r: r.fulfill(status=200, body=mp3, headers={"Content-Type": "audio/mpeg", "Access-Control-Allow-Origin": "*"}))
        page = ctx.new_page()
        page.goto(a.url); page.evaluate("() => { localStorage.setItem('stv.test.noauto','1'); localStorage.setItem('stv.atc','0'); }"); page.reload()
        page.wait_for_function("() => window.STV && window.STV40 && window.STV.map && window.STV.map.isStyleLoaded()", timeout=90000)
        page.wait_for_timeout(1500)
        play = "(s) => { const r = window.STV40.playRadio({ icao: s[0], key: s[1], freq: s[2], name: s[3] }); return r ? r.win.id : null; }"
        ids = [page.evaluate(play, list(s)) for s in ST[:3]]
        page.wait_for_timeout(5000)
        sts = page.evaluate("() => window.STV40.radioStates()")
        check(len(set(ids)) == 3 and all(ids), "tre stationer → tre egna fönster", ids)
        check(sum(1 for s in sts if s["playing"]) == 3, "alla tre spelar samtidigt", [(s["key"], round(s["time"], 1), s["state"]) for s in sts])
        auds = page.evaluate("() => new Set(window.STV40.radioStates().map((s) => s.url)).size")
        check(auds == 3, "en egen ström per fönster", auds)
        # reopening the same station focuses its window (no new window)
        top = page.evaluate(play, list(ST[0]))
        z = page.evaluate("(id) => [...document.querySelectorAll('.radio-win:not(.hidden)')].sort((x, y) => Number(y.style.zIndex) - Number(x.style.zIndex))[0].id", top)
        check(top == ids[0] and z == ids[0] and page.evaluate("() => window.STV40.radioStates().length") == 3, "samma station igen fokuserar sitt fönster", (top, z))
        # own volume and mute per window
        page.evaluate("(id) => { const w = document.getElementById(id); w.querySelector('[data-r=volume]').value = '20'; w.querySelector('[data-r=volume]').dispatchEvent(new Event('input')); w.querySelector('[data-r=mute]').click(); }", ids[1])
        mu = page.evaluate("() => window.STV40.radioStates().map((s) => s.muted)")
        check(mu == [False, True, False], "TYST bara i sitt eget fönster", mu)
        # click in a lower window brings it to the front (shared z-order)
        page.evaluate("(id) => document.getElementById(id).querySelector('[data-r=head]').dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))", ids[2])
        zs = page.evaluate("(ids) => ids.map((id) => Number(document.getElementById(id).style.zIndex))", ids)
        check(zs[2] == max(zs), "klick lyfter fönstret överst", zs)
        # cap 6
        for s in ST[3:6]:
            page.evaluate(play, list(s))
        r7 = page.evaluate(play, list(ST[6]))
        toast = page.evaluate("() => [...document.querySelectorAll('.toast40, #toast40, .toast')].map((t) => t.textContent).join(' ')")
        check(r7 is None and page.evaluate("() => window.STV40.radioStates().length") == 6 and "HÖGST 6" in toast, "7:e stationen nekas med tydligt besked", toast[:80])
        for s in ST[3:6]:
            page.evaluate("(k) => window.STV40.closeRadio(k)", s[1])
        page.wait_for_timeout(300)
        # minimise with the – button; audio continues; dock above status bar, nothing clipped
        page.click(f"#{ids[1]} [data-r=min]")
        page.click(f"#{ids[2]} [data-r=min]")
        page.wait_for_timeout(400)
        # (the mocked stream is a whole file, so time jumps; the live check measures real progress)
        s0 = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'arlanda_twr')")
        page.wait_for_timeout(2500)
        s1 = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'arlanda_twr')")
        check(s0["min"] and s1["min"] and s1["state"] not in ("STOPPAD", "STRÖM EJ TILLGÄNGLIG") and s1["rs"] >= 2 and s1["time"] != s0["time"],
              "minimerad mottagare spelar vidare", (round(s0["time"], 1), round(s1["time"], 1), s1["state"]))
        d = page.evaluate("""() => { const d = document.getElementById('radio-dock'), sb = document.getElementById('status-bar'), pane = document.getElementById('c2-pane');
            const r = d.getBoundingClientRect(), s = sb.getBoundingClientRect(), p = pane.getBoundingClientRect();
            const clip = [...d.querySelectorAll('button, b, span')].filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1).map((e) => e.textContent);
            return { chips: [...d.querySelectorAll('.rd-chip')].map((c) => c.innerText.replace(/\\n/g, ' ')), bottom: r.bottom, left: r.left, right: r.right, sbTop: s.top, pl: p.left, pr: p.right,
                     hidden: d.classList.contains('hidden'), clip, leds: d.querySelectorAll('.rd-led').length }; }""")
        check(not d["hidden"] and len(d["chips"]) == 2, "dockan visar två chip", d["chips"])
        check(d["bottom"] <= d["sbTop"] and d["left"] >= d["pl"] and d["right"] <= d["pr"] + 1, "dockan ligger i kartytan ovanför statusraden", d)
        check(not d["clip"] and d["leds"] == 2, "inga klippta texter i dockan, LED per chip", d["clip"])
        check(any("ESGG" in c and "119.055" in c for c in d["chips"]), "chip visar ICAO och frekvens", d["chips"])
        if a.shot:
            page.screenshot(path=a.shot)
        # chip mute and restore
        page.click("#radio-dock .rd-chip[data-key='alingsas_119_055'] .rd-mute")
        check(page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'alingsas_119_055').muted") is False, "chip LJUD slår på ljudet igen")
        page.click("#radio-dock .rd-chip[data-key='arlanda_twr'] .rd-open")
        page.wait_for_timeout(300)
        s = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'arlanda_twr')")
        check(not s["min"] and page.evaluate("() => !document.getElementById('radio-win-3').classList.contains('hidden')") if s["win"] == "radio-win-3" else not s["min"], "klick på chip återställer fönstret")
        # Shift+A: all down, all up
        page.evaluate("() => document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        page.keyboard.press("Shift+A"); page.wait_for_timeout(300)
        allmin = page.evaluate("() => window.STV40.radioStates().every((s) => s.min)")
        page.keyboard.press("Shift+A"); page.wait_for_timeout(300)
        allup = page.evaluate("() => window.STV40.radioStates().every((s) => !s.min) && document.getElementById('radio-dock').classList.contains('hidden')")
        check(allmin and allup, "Shift+A minimerar och återställer alla", (allmin, allup))
        # ✕ closes one; Esc closes the focused one
        page.click(f"#{ids[1]} [data-r=close]")
        check(page.evaluate("() => window.STV40.radioStates().length") == 2, "✕ stänger bara sitt fönster")
        page.evaluate("() => window.STV40.stopRadio(true)")
        check(page.evaluate("() => window.STV40.radioStates().length === 0 && document.querySelectorAll('.radio-win:not(.hidden)').length === 0"), "alla stängs")
        b.close()
    print(f"{n} kontroller, {len(fails)} fel")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
