#!/usr/bin/env python3
"""Playwright check: every toggle button shows the real state (lit m/26 style + aria-pressed).

For each toggle in REGLAGE (layers, KÄLLOR, windows, LJUD, ATC-SEKTORER, FLYGPLATSER, X1/X4 ...),
KARTLÄGE (C2/RUTNÄT/DELAD) and the topbar window buttons, the button is toggled by click and, where
there is one, by its keyboard shortcut. After each change aria-pressed, the .on/.active class and
the cyan "lit" style must match the actual state (map layer visibility, open window, app state).
It also checks the config-load path (saved ATC on -> lit after reload) and that FLYGPLATSER is ON
at start even with an old saved "off".

    python scripts/check_toggles.py http://127.0.0.1:8000/ [--shot FILE]
"""
from __future__ import annotations

import argparse
import os
import sys

from playwright.sync_api import sync_playwright

# id -> (JS truth expression, shortcut or None)
VIS = "(id) => { const m = window.STV.map; return !!m.getLayer(id) && m.getLayoutProperty(id, 'visibility') !== 'none'; }"
OPEN = "(id) => { const d = document.getElementById(id); return !!d && !d.classList.contains('hidden'); }"
TRUTH = {
    "layer-aircraft": ("window.STV.state.layers.aircraft", "q"),
    "layer-vessels": ("window.STV.state.layers.vessels", "f"),
    "layer-hex": ("window.STV.state.layers.hex", "x"),
    "layer-rings": ("window.STV.state.layers.rings", "r"),
    "layer-grid": ("window.STV.state.layers.grid", "g"),
    "layer-alerts": ("window.STV.state.layers.alerts", "l"),
    "layer-spoof": ("window.STV.state.layers.spoof", "p"),
    "layer-heat": ("window.STV.state.layers.heat", "k"),
    "layer-pairwise": (f"({VIS})('pw-fill')", "ä"),
    "layer-rinex": (f"({VIS})('rinex-pt')", "Shift+S"),
    "layer-radio": (f"({VIS})('radio-pt')", "Shift+F"),
    "atc": (f"({VIS})('atc-fill')", "z"),
    "sound": ("localStorage.getItem('stv.mute') !== '1'", "ö"),
    "ring-mode": ("window.STV.state.ringMode === 'map'", "c"),
    "trend": ("window.STV.state.trend", "t"),
    "help": ("window.STV.state.help", None),
    "debug": (f"({OPEN})('debug-dlg')", None),
    "osint": (f"({OPEN})('osint-dlg')", None),
    "cases": (f"({OPEN})('cases-dlg')", None),
    "quality": (f"({OPEN})('qual-dlg')", None),
    "daily-report": (f"({OPEN})('dr-win')", None),
    "settings": ("!!window.STV.state.setDlg", None),
    "sensors": ("!!window.STV.state.snDlg", None),  # v0.6.0: top bar SENSORER + N only (not in REGLAGE)
    "heat-smooth": ("window.STV40.heatSmooth()", "Shift+U"),
    "pb-toggle": ("window.STV.state.playback.active", None),
    "radio-player": ("window.STV40.radioPrefs().radio_player", "Shift+M"),
    "layer-tracks": (f"({VIS})('tracks-line')", "Shift+T"),
    "close-cards": ("window.STV40.cardsOpen() > 0", None),
    "radio-min-all": ("window.STV40.radioStates().some((s) => s.min)", "Shift+A"),
}
FEEDS = ["adsb", "digitraffic", "kystverket", "aisstream", "aishub", "barentswatch", "egna", "osint", "rinex", "notam"]

LIT = """(act) => {
  const b = document.querySelector('#reglage button[data-act="' + act + '"]');
  if (!b) return null;
  const s = getComputedStyle(b);
  return { pressed: b.getAttribute('aria-pressed'), on: b.classList.contains('on'), active: b.classList.contains('active'),
           border: s.borderTopColor, bg: s.backgroundColor };
}"""
CYAN = "rgb(61, 255, 200)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?", default="http://127.0.0.1:8000/")
    ap.add_argument("--shot", default="")
    a = ap.parse_args()
    fails: list[str] = []
    n = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("STV_CHROME", "/usr/bin/google-chrome"),
                              args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.route("https://api.planespotters.net/**", lambda r: r.fulfill(status=404, body="{}"))
        page.goto(a.url, wait_until="domcontentloaded")
        page.evaluate("() => { localStorage.setItem('stv.test.noauto','1'); localStorage.setItem('stv.radio','0'); localStorage.setItem('stv.atc','1'); }")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => window.STV && window.STV40 && window.STV.map.isStyleLoaded()", timeout=60000)
        page.wait_for_function("() => !!window.STV.map.getLayer('radio-pt') && !!window.STV.map.getLayer('atc-fill')", timeout=30000)
        page.evaluate("() => window.STV.setControlsOpen(true)")
        page.wait_for_timeout(800)

        def check(act: str, truth_js: str, how: str) -> None:
            nonlocal n
            n += 1
            truth = bool(page.evaluate(f"() => !!({truth_js})"))
            st = page.evaluate(LIT, act)
            if st is None and act == "sensors":  # v0.6.0: only on the top bar; it must still open
                if how == "klick 1" and not truth:
                    fails.append("sensors: SENSORER i topplisten öppnar inte")
                return
            if st is None:
                fails.append(f"{act}: knappen saknas"); return
            want = "true" if truth else "false"
            ok = st["pressed"] == want and st["on"] == truth and st["active"] == truth
            if truth and CYAN not in st["border"]:
                ok = False
            if not ok:
                fails.append(f"{act} efter {how}: läge={truth} men aria-pressed={st['pressed']} on={st['on']} active={st['active']} kant={st['border']}")

        # start state: FLYGPLATSER on despite old saved "off"; saved ATC on -> lit (config-load path)
        check("layer-radio", TRUTH["layer-radio"][0], "start (gammalt sparat AV)")
        if not page.evaluate(f"() => ({TRUTH['layer-radio'][0]})"):
            fails.append("FLYGPLATSER ska vara på från start")
        check("atc", TRUTH["atc"][0], "omladdning med sparat ATC PÅ")

        def settle():
            page.wait_for_timeout(450)

        def close_windows():
            page.evaluate("""() => { ['debug-dlg','osint-dlg','cases-dlg','qual-dlg','wiz-dlg','rep-dlg'].forEach((id) => { const d = document.getElementById(id); if (d) { d.classList.add('hidden'); } });
              if (window.STV.state.setDlg) window.STV.closeSettings(); if (window.STV.state.snDlg) window.STV.closeSensors();
              if (window.STV40.closeDaily) window.STV40.closeDaily(); window.STV.setControlsOpen(true); }""")
            settle()

        for act, (truth_js, key) in TRUTH.items():
            for i in range(2):  # on/off and back
                page.evaluate("""(act) => (document.querySelector('#reglage button[data-act="' + act + '"]')
                  || (act === 'sensors' ? document.getElementById('sensors-btn') : null)).click()""", act)
                settle()
                check(act, truth_js, f"klick {i + 1}")
                if act in ("debug", "osint", "cases", "quality", "daily-report", "settings", "sensors", "help", "trend"):
                    close_windows()
                    check(act, truth_js, "stängt fönster")
                    break
            if key:
                for i in range(2):
                    page.evaluate("() => { document.activeElement && document.activeElement.blur && document.activeElement.blur(); }")
                    if key in ("ä", "ö", "å"):
                        page.evaluate("(k) => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }))", key)
                    else:
                        page.keyboard.press(key)
                    settle()
                    check(act, truth_js, f"tangent {key} ({i + 1})")
                close_windows()
        # REGLAGE: no label may overflow or be clipped (labels wrap; FLYGRADIO, MÅLRUTA AV/PÅ, HÄNDELSER ...)
        over = page.evaluate("""() => [...document.querySelectorAll('#reglage button')].filter((b) => b.offsetParent).filter((b) => {
            const l = b.querySelector('.lbl') || b; return b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1 || l.scrollWidth > l.clientWidth + 1; }).map((b) => b.innerText.replace(/\\n/g, ' '))""")
        n += 1
        if over:
            fails.append(f"REGLAGE-knappar flödar över: {over}")
        # KÄLLOR: truth from the server
        for f in FEEDS:
            for i in range(2):
                page.evaluate("(act) => document.querySelector('#reglage button[data-act=\"' + act + '\"]').click()", "feed-" + f)
                page.wait_for_timeout(700)
                n += 1
                on = page.evaluate("async (id) => { const d = await (await fetch('/api/feeds')).json(); const x = (d.feeds || []).find((q) => q.id === id); return x ? !!x.on : null; }", f)
                st = page.evaluate(LIT, "feed-" + f)
                if on is None:
                    break
                if st["pressed"] != ("true" if on else "false") or st["on"] != on:
                    fails.append(f"feed-{f} klick {i + 1}: server={on} aria-pressed={st['pressed']} on={st['on']}")
        # KARTLÄGE: group buttons (REGLAGE + topbar) follow the view, also via V
        for v in ("alt", "split", "c2"):
            page.evaluate("(v) => document.querySelector('#reglage button[data-act=\"view-' + v + '\"]').click()", v)
            settle()
            n += 1
            st = page.evaluate("""(v) => ['c2','alt','split'].map((k) => [k, document.querySelector('#reglage button[data-act="view-' + k + '"]').getAttribute('aria-pressed'),
                document.querySelector('#view-switch [data-view="' + k + '"]').getAttribute('aria-pressed'), document.querySelector('#view-switch [data-view="' + k + '"]').classList.contains('active')])""", v)
            for k, rp, tp, ta in st:
                want = k == v
                if (rp == "true") != want or (tp == "true") != want or ta != want:
                    fails.append(f"KARTLÄGE {v}: {k} reglage={rp} topp={tp}/{ta}")
        page.keyboard.press("v"); settle()
        n += 1
        view = page.evaluate("() => window.STV.state.view")
        if page.evaluate("(v) => document.querySelector('#view-switch [data-view=\"' + v + '\"]').getAttribute('aria-pressed')", view) != "true":
            fails.append("KARTLÄGE via V: knappen följer inte")
        page.evaluate("() => window.STV.setView('c2')"); settle()
        # topbar window buttons
        for bid, act in (("settings-btn", "settings"), ("sensors-btn", "sensors"), ("help-btn", "help"), ("dr-btn", "daily-report")):
            page.evaluate("(act) => window.STV.runAction(act)", act); settle()
            n += 1
            st = page.evaluate("(id) => { const b = document.getElementById(id); return [b.getAttribute('aria-expanded'), b.classList.contains('active')]; }", bid)
            if st != ["true", True]:
                fails.append(f"{bid} öppet men ej tänd: {st}")
            close_windows()
            if page.evaluate("() => window.STV.state.help"):
                page.evaluate("() => window.STV.runAction('help')"); settle()
            n += 1
            st = page.evaluate("(id) => { const b = document.getElementById(id); return [b.getAttribute('aria-expanded'), b.classList.contains('active')]; }", bid)
            if st != ["false", False]:
                fails.append(f"{bid} stängt men tänd: {st}")
        # INSTÄLLNINGAR and REGLAGE share one radio state
        n += 1
        page.evaluate("() => window.STV.openSettings()"); settle()
        same = page.evaluate("() => [document.getElementById('set-radio-player').getAttribute('aria-pressed'), document.querySelector('#reglage button[data-act=\"radio-player\"]').getAttribute('aria-pressed')]")
        if same[0] != same[1] or same[0] != "true":
            fails.append(f"INBYGGD FLYGRADIO: INSTÄLLNINGAR={same[0]} REGLAGE={same[1]} (ska vara lika och på)")
        page.evaluate("() => document.getElementById('set-radio-player').click()"); page.wait_for_timeout(600)
        same = page.evaluate("() => [document.getElementById('set-radio-player').getAttribute('aria-pressed'), document.querySelector('#reglage button[data-act=\"radio-player\"]').getAttribute('aria-pressed')]")
        if same != ["false", "false"]:
            fails.append(f"INBYGGD FLYGRADIO av i INSTÄLLNINGAR syns inte i REGLAGE: {same}")
        # OFF: LYSSNA opens the browser (window.open), ON: the in-app MOTTAGARE
        page.evaluate("() => { window.__opened = []; window.open = (u) => { window.__opened.push(u); return null; }; }")
        close_windows()
        page.evaluate("() => window.STV40.openRadioBox({ icao: 'ESIB', name: 'Såtenäs', kind: 'militär', stream: true, freqs: [{ role: 'TWR', role_sv: 'Torn', name: 'Såtenäs F7 TWR', freq: '128.200', key: 'satenas_twr' }] }, null)")
        page.evaluate("() => document.querySelector('#rad-box .rad-listen').click()"); settle()
        n += 1
        st = page.evaluate("() => [window.__opened.length, document.getElementById('radio-win').classList.contains('hidden')]")
        if st != [1, True]:
            fails.append(f"AV: LYSSNA ska öppna webbläsaren, inte MOTTAGARE: {st}")
        page.evaluate("() => document.querySelector('#reglage button[data-act=\"radio-player\"]').click()"); page.wait_for_timeout(600)
        page.evaluate("() => window.STV40.openRadioBox({ icao: 'ESIB', name: 'Såtenäs', kind: 'militär', stream: true, freqs: [{ role: 'TWR', role_sv: 'Torn', name: 'Såtenäs F7 TWR', freq: '128.200', key: 'satenas_twr' }] }, null)")
        page.evaluate("() => document.querySelector('#rad-box .rad-listen').click()"); page.wait_for_timeout(1500)
        n += 1
        st = page.evaluate("""() => { const w = document.getElementById('radio-win'), g = document.getElementById('reglage'), r = w.getBoundingClientRect();
          const el = document.elementFromPoint(r.left + r.width / 2, r.top + 16);
          return { opened: window.__opened.length, open: !w.classList.contains('hidden'), zr: Number(w.style.zIndex), zg: Number(g.style.zIndex), top: !!el && w.contains(el) }; }""")
        if st["opened"] != 1 or not st["open"] or not st["top"] or st["zr"] <= st["zg"]:
            fails.append(f"PÅ: LYSSNA ska öppna MOTTAGARE överst (över REGLAGE): {st}")
        # clicking REGLAGE brings it back to the front (shared window order)
        page.evaluate("() => { const g = document.getElementById('reglage'); g.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); }")
        n += 1
        if not page.evaluate("() => Number(document.getElementById('reglage').style.zIndex) > Number(document.getElementById('radio-win').style.zIndex)"):
            fails.append("klick på REGLAGE lyfter inte REGLAGE överst")
        page.evaluate("() => window.STV40.stopRadio(true)")
        if a.shot:
            page.evaluate("() => { window.STV.setControlsOpen(true); window.STV40.setAtcVisible(true); window.STV.map.jumpTo({center:[16.2,59.3], zoom:5.4}); }")
            page.wait_for_timeout(3000)
            page.screenshot(path=a.shot)
        b.close()
    for f in fails:
        print("FEL", f)
    print(f"{'OK' if not fails else 'FEL'}: {n} kontroller, {len(fails)} fel")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
