"""Live radio check in the real browser engines (Chrome / Edge) from http://127.0.0.1:<port>.

Opens several MOTTAGARE at once through a trusted click (autoplay policy: user gesture required),
then measures per station: time to first sound ("playing"), currentTime after the run, stalls
(waiting after playing), error. Also checks the 6-stream cap, minimise/restore, and that closing
a window closes the relay's upstream connection. Needs internet (flygradiolive.se).

    python scripts/check_radio_live.py http://127.0.0.1:8770/ --browser chrome|edge [--secs 25] [--shot PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from playwright.sync_api import sync_playwright

STATIONS = [
    {"icao": "ESIB", "key": "satenas_twr", "freq": "128.200", "name": "Såtenäs F7 TWR"},
    {"icao": "ESGG", "key": "alingsas_119_055", "freq": "119.055", "name": "Göteborg TWR"},
    {"icao": "ESSA", "key": "arlanda_twr", "freq": "118.500", "name": "Arlanda Tower"},
    {"icao": "ESGG", "key": "alingsas_118_375", "freq": "118.375", "name": "Landvetter ATIS"},
    {"icao": "ESSA", "key": "arlanda_atis", "freq": "119.000", "name": "Arlanda ATIS"},
    {"icao": "ESSB", "key": "bromma_twr", "freq": "118.100", "name": "Bromma Tower"},
]
EXE = {"chrome": "/usr/bin/google-chrome", "edge": "/usr/bin/microsoft-edge-stable"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--browser", default="chrome", choices=sorted(EXE))
    ap.add_argument("--secs", type=float, default=25)
    ap.add_argument("--shot", default="")
    a = ap.parse_args()
    fails: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=EXE[a.browser], args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox", "--autoplay-policy=user-gesture-required"])
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.goto(a.url); page.evaluate("() => { localStorage.setItem('stv.test.noauto','1'); localStorage.setItem('stv.atc','0'); }"); page.reload()
        page.wait_for_function("() => window.STV && window.STV40 && window.STV.map && window.STV.map.isStyleLoaded()", timeout=90000)
        page.wait_for_timeout(2500)  # loadPrefs → relay known
        ua = page.evaluate("() => navigator.userAgent")
        # one trusted click per station (the user gesture), like LYSSNA in an ATC box
        page.evaluate("""(sts) => { window.__t = {}; sts.forEach((s, i) => { const b = document.createElement('button'); b.id = 'tst-' + i; b.textContent = s.key;
            b.style.cssText = 'position:fixed;left:' + (4 + i * 70) + 'px;top:2px;z-index:99999;font-size:9px';
            b.onclick = () => { window.__t[s.key] = { t0: performance.now() }; const r = window.STV40.playRadio(s);
              r.audio && r.audio.addEventListener('playing', () => { const x = window.__t[s.key]; if (!x.t1) x.t1 = performance.now(); });
              r.audio && r.audio.addEventListener('seeking', () => { const x = window.__t[s.key]; x.seeks = (x.seeks || 0) + 1; x.seekAt = performance.now(); });
              r.audio && r.audio.addEventListener('waiting', () => { const x = window.__t[s.key]; if (x.t1) x.w0 = performance.now(); });
              r.audio && r.audio.addEventListener('playing', () => { const x = window.__t[s.key]; if (x.w0) { const d = performance.now() - x.w0; x.w0 = 0;
                if (d > 250 && !(x.seekAt && performance.now() - x.seekAt < 1500)) { x.stalls = (x.stalls || 0) + 1; x.stallMs = (x.stallMs || 0) + d; } } }); };
            document.body.appendChild(b); }); }""", STATIONS)
        for i in range(len(STATIONS)):
            page.click(f"#tst-{i}")
            page.wait_for_timeout(150)
        t0 = time.time()
        page.wait_for_timeout(a.secs * 1000)
        res = page.evaluate("""() => window.STV40.radioStates().map((s) => ({ ...s, ...(window.__t[s.key] || {}) }))""")
        relay = page.evaluate("() => fetch('/api/radio/relay').then((r) => r.json())")
        print(f"browser {a.browser}: {ua}")
        print(f"relay: active {relay.get('active')} opened {relay.get('opened')} (base {relay.get('base')})")
        ok = 0
        for s in res:
            start = (s["t1"] - s["t0"]) / 1000 if s.get("t1") else None
            good = start is not None and start <= 6.0 and s["time"] > 10 and not s.get("stalls") and s["playing"]
            ok += good
            print(f"  {s['key']:<18} start {('%.1f s' % start) if start else '–':>7}  t {s['time']:5.1f} s  stalls {s.get('stalls', 0)} ({int(s.get('stallMs', 0))} ms)  seeks {s.get('seeks', 0)}  rs {s['rs']} ns {s['ns']}  "
                  f"err {s['err']}  {s['mode']}  {s['state']}  {'OK' if good else 'FEL'}")
        sts = {s["key"]: s for s in res}
        for need in ("satenas_twr", "arlanda_twr"):
            g = sts.get(need)
            if not (g and g.get("t1") and g["time"] > 10):
                fails.append(f"{need} spelade inte >10 s")
        if not any(sts.get(k, {}).get("time", 0) > 10 for k in ("alingsas_119_055", "alingsas_118_375")):
            fails.append("ESGG spelade inte")
        if ok < 5:
            fails.append(f"bara {ok} stationer OK (krav 5)")
        # cap: a 7th station is refused with a message
        r7 = page.evaluate("() => { const r = window.STV40.playRadio({ icao: 'ESSB', key: 'bromma_atis', freq: '118.375', name: 'x' }); return [r === null, window.STV40.radioStates().length, (document.querySelector('.toast40, #toast40, .toast') || {}).textContent || ''] }")
        print("  7:e stationen:", r7)
        if not (r7[0] and r7[1] == 6):
            fails.append("taket 6 fungerar inte")
        # minimise two, the audio keeps playing; dock above the status bar
        page.evaluate("() => { window.STV40.minimizeRadio('arlanda_atis'); window.STV40.minimizeRadio('bromma_twr'); window.STV40.minimizeRadio('alingsas_118_375'); }")
        page.wait_for_timeout(1500)
        dock = page.evaluate("""() => { const d = document.getElementById('radio-dock'), sb = document.getElementById('status-bar');
            const r = d.getBoundingClientRect(), s = sb.getBoundingClientRect();
            const clip = [...d.querySelectorAll('button')].filter((b) => b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1).map((b) => b.textContent);
            return { chips: d.querySelectorAll('.rd-chip').length, bottom: r.bottom, sbTop: s.top, clip, z: Number(d.style.zIndex || getComputedStyle(d).zIndex) }; }""")
        t_before = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'arlanda_atis').time")
        page.wait_for_timeout(3000)
        t_after = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'arlanda_atis').time")
        print("  docka:", dock, "minimerad spelar vidare:", round(t_before, 1), "→", round(t_after, 1))
        if dock["chips"] != 3 or dock["bottom"] > dock["sbTop"] or dock["clip"]:
            fails.append(f"dockan fel {dock}")
        if not t_after > t_before + 2:
            fails.append("minimerad mottagare tystnade")
        if a.shot:
            page.evaluate("() => document.querySelectorAll('[id^=tst-]').forEach((b) => b.remove())")
            page.evaluate("() => { window.STV40.minimizeRadio('satenas_twr', false); }")
            page.wait_for_timeout(800)
            page.screenshot(path=a.shot)
        page.click("#radio-dock .rd-chip[data-key='bromma_twr'] .rd-open")
        page.wait_for_timeout(600)
        rest = page.evaluate("() => window.STV40.radioStates().find((s) => s.key === 'bromma_twr')")
        if rest["min"]:
            fails.append("chip återställer inte")
        # closing closes the upstream
        before = page.evaluate("() => fetch('/api/radio/relay').then((r) => r.json())")
        page.evaluate("() => window.STV40.stopRadio(true)")
        page.wait_for_timeout(4000)
        after = page.evaluate("() => fetch('/api/radio/relay').then((r) => r.json())")
        print(f"  relä aktiva före stäng {before['active']}, efter {after['active']} (stängda totalt {after['closed']})")
        if after["active"] != 0:
            fails.append("uppströms stängdes inte")
        b.close()
    print("RESULTAT:", "OK" if not fails else "FEL: " + "; ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
