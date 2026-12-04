"""Round 6: KONTROLL channels under the responsible airport (Göteborg Control under ESGG/Landvetter).

    python scripts/check_kontroll.py http://127.0.0.1:8770/ [--engine firefox|chrome] [--mock] [--shot out.png] [--secs 12]

Opens Landvetter by a real click on the map symbol, checks the KONTROLL heading comes after the
TWR/APP/ATIS rows, the tooltip says it covers a larger area, the K badge and the amber map mark
exist, then plays Göteborg Control with ▶ in a receiver window (multi-station with an ESGG tower
channel at the same time) and reports path, first sound, level and state. With --mock the relay
is a local MPEG-2.5 tone (level must show); live, a silent channel must report it honestly.
"""
from __future__ import annotations

import argparse
import http.server
import json
import sys
import threading

from playwright.sync_api import sync_playwright

sys.path.insert(0, __file__.rsplit("/", 1)[0] if "/" in __file__ else ".")
from check_radio_engine import EXE, _Paced, tone_mpeg25  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--engine", default="firefox", choices=["firefox", "chrome"])
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--shot", default="")
    ap.add_argument("--secs", type=int, default=12)
    a = ap.parse_args()
    fails: list[str] = []
    with sync_playwright() as p:
        if a.engine == "firefox":
            br = p.firefox.launch(firefox_user_prefs={"media.autoplay.default": 0})
        else:
            br = p.chromium.launch(executable_path=EXE["chrome"], args=["--autoplay-policy=user-gesture-required"])
        ctx = br.new_context(viewport={"width": 1500, "height": 950})
        if a.mock:
            _Paced.data = tone_mpeg25()
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Paced)
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            ctx.route("**/api/radio/relay", lambda r: r.fulfill(status=200, content_type="application/json",
                                                                 body=json.dumps({"ok": True, "base": base, "port": 1, "max": 6, "active": 0})))
        page = ctx.new_page()
        page.goto(a.url)
        page.evaluate("() => fetch('/api/prefs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ radio_player: true }) })")
        page.evaluate("() => { localStorage.setItem('stv.test.noauto','1'); localStorage.setItem('stv.atc','0'); }"); page.reload()
        page.wait_for_function("() => window.STV40 && window.STV40.playRadio && window.STV.map && window.STV.map.getSource('radio')", timeout=90000)
        data = page.evaluate("() => fetch('/api/radio/airports').then((r) => r.json())")
        ctl = data.get("control") or []
        print("kontrollkanaler:", len(ctl))
        for c in ctl:
            print(f"  {c['name']:<22} {c['freq']:<8} -> {c['icao']}  ({c['basis']})")
        esgg = next((f for f in data["features"] if f["properties"]["icao"] == "ESGG"), None)
        if not esgg:
            print("FEL: ESGG saknas"); return 1
        lng, lat = esgg["geometry"]["coordinates"]
        page.evaluate("([lng, lat]) => { window.STV40.closeAllCards(); window.STV.map.jumpTo({ center: [lng, lat], zoom: 8.5 }); window.STV.map.panBy([300, 0], { animate: false }); }", [lng, lat])
        page.wait_for_function("() => window.STV.map.loaded() && !window.STV.map.isMoving()", timeout=20000)
        page.wait_for_timeout(1200)
        mark = None
        for _ in range(10):
            mark = page.evaluate("() => window.STV.map.getLayer('radio-ctl') ? window.STV.map.queryRenderedFeatures({ layers: ['radio-ctl'] }).map((f) => f.properties.icao) : null")
            if mark and "ESGG" in mark:
                break
            page.wait_for_timeout(700)
        if not mark or "ESGG" not in mark:
            fails.append(f"gul kontrollmarkering saknas på kartan för ESGG ({mark})")
        xy = page.evaluate("([lng, lat]) => { const m = window.STV.map, p = m.project([lng, lat]), r = m.getCanvas().getBoundingClientRect(); return [r.left + p.x, r.top + p.y]; }", [lng, lat])
        for _ in range(2):
            page.mouse.click(xy[0], xy[1])
            try:
                page.wait_for_function("() => { const b = document.getElementById('rad-box'); return b && !b.classList.contains('hidden') && b.innerText.includes('ESGG'); }", timeout=4000)
                break
            except Exception:  # noqa: BLE001
                pass
        info = page.evaluate("""() => { const b = document.getElementById('rad-box'); const sp = [...b.querySelectorAll('.kv > span')];
            const txt = sp.map((s) => s.innerText.trim()); const h = sp.findIndex((s) => s.classList.contains('rad-ctl-head'));
            const ctl = sp.filter((s) => s.classList.contains('rad-ctl')).map((s) => ({ t: s.innerText.trim(), title: s.title }));
            return { txt, h, ctl, badge: !!b.querySelector('.rad-ctl-badge'), play: b.querySelectorAll('.rad-play').length }; }""")
        print("Landvetter-listan:")
        for t in info["txt"]:
            print("   ", t.replace("\n", " "))
        head = info["h"]
        before = " ".join(info["txt"][:head]) if head >= 0 else ""
        if head < 0:
            fails.append("rubriken KONTROLL saknas")
        elif not all(r in before for r in ("Torn", "ATIS")):
            fails.append("KONTROLL står inte under TWR/ATIS")
        g = next((c for c in info["ctl"] if "Göteborg Control" in c["t"]), None)
        if not g:
            fails.append("Göteborg Control saknas under KONTROLL")
        elif "större område" not in g["title"]:
            fails.append("tooltip om större område saknas")
        if not info["badge"]:
            fails.append("K-märke saknas i rutan")
        if a.shot:
            page.locator("#rad-box").screenshot(path=a.shot)
            print("skärmbild:", a.shot)
        # play an ESGG tower channel and Göteborg Control side by side (multi-station + dock)
        btns = page.locator("#rad-box .rad-play")
        idx = page.evaluate("() => [...document.querySelectorAll('#rad-box .rad-play')].map((b) => b.closest('span').innerText)")
        gi = next((i for i, t in enumerate(idx) if "Göteborg Control" in t), -1)
        ti = next((i for i, t in enumerate(idx) if "Göteborg Control" not in t), -1)
        if gi < 0:
            fails.append("▶ saknas för Göteborg Control")
        else:
            btns.nth(gi).click(); page.wait_for_timeout(300)
            if ti >= 0:
                page.mouse.click(xy[0], xy[1]); page.wait_for_timeout(600)
                page.locator("#rad-box .rad-play").nth(ti).click()
            hist: dict[str, list] = {}
            for sec in range(1, a.secs + 1):
                page.wait_for_timeout(1000)
                for st in page.evaluate("() => window.STV40.radioStates()"):
                    hist.setdefault(st["key"], []).append((sec, st))
            dbg = page.evaluate("() => [...document.querySelectorAll('[data-r=\"dbg\"]')].map((e) => e.textContent)")
            print("mottagare:", len(hist))
            for key, h in hist.items():
                last = h[-1][1]
                first = next((sec for sec, st in h if st.get("playing")), None)
                dbs = [st.get("db") for _, st in h if st.get("db") is not None]
                mx = max(dbs) if dbs else None
                print(f"  {key:<22} väg {last.get('mode','–'):<14} första ljud {first or '–'} s  tid {round(last.get('time') or 0, 1)} s  max {mx if mx is None else round(mx, 1)} dBFS  läge {last.get('state','')}  {('fel ' + last['lastErr']) if last.get('lastErr') else ''}")
            gk = hist.get("gbg_kontroll")
            if not gk:
                fails.append("ingen mottagare för gbg_kontroll")
            else:
                last = gk[-1][1]
                first = next((sec for sec, st in gk if st.get("playing")), None)
                if a.mock and (first is None or first > 8):
                    fails.append(f"Göteborg Control spelade inte inom 8 s (mock): {last.get('state')}")
                if not a.mock and first is None and not last.get("state"):
                    fails.append("Göteborg Control varken spelar eller rapporterar läge")
            for d in dbg:
                print("  DEBUG", d)
            # dock: minimise all, chips exist
            page.keyboard.press("Shift+A"); page.wait_for_timeout(500)
            chips = page.evaluate("() => document.querySelectorAll('#radio-dock [data-key]').length")
            print("dock-chips:", chips)
        br.close()
    for f in fails:
        print("FEL:", f)
    print("OK" if not fails else f"{len(fails)} fel")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
