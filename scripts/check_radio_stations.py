#!/usr/bin/env python3
"""Audit every Flygradio Live station in STV: click -> målruta -> LYSSNA -> MOTTAGARE with the right stream.

- Every airport with a stream (FLYGPLATSER) and every ATC sector with a stream (ATC-SEKTORER) is
  clicked with the real mouse (hit area, z-order vs ATC polygons, aircraft and DOM overlays count);
  its målruta must open; every LYSSNA / ▶ in it must open the in-app MOTTAGARE (top window) with
  that station's own stream (mount key from the live station list).
- Every stream URL is probed once from Python (short GET): live / offline.
- --play N: N live stations are played for real through the UI until audio frames are decoded
  (audio.currentTime increases), as the user would hear them.

    python scripts/check_radio_stations.py http://127.0.0.1:8000/ [--no-atc] [--play 4] [--shot FILE] [--report FILE]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

import httpx
from playwright.sync_api import sync_playwright

SITE = "https://flygradiolive.se"
UA = "Storningsverket/0.4.0 (+https://github.com/JejDee1/storningsverket)"


def probe(key: str) -> str:
    try:
        with httpx.stream("GET", f"{SITE}/live/{key}.mp3", headers={"User-Agent": UA}, timeout=8.0, follow_redirects=True) as r:
            if r.status_code != 200:
                return f"offline (HTTP {r.status_code})"
            n = 0
            for chunk in r.iter_bytes():
                n += len(chunk)
                if n >= 2048:
                    break
            return "live" if n >= 2048 else f"offline ({n} byte)"
    except httpx.HTTPError as exc:
        return f"offline ({type(exc).__name__})"


def walk(c, out):
    if isinstance(c[0], (int, float)):
        out.append(c)
    else:
        for q in c:
            walk(q, out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?", default="http://127.0.0.1:8000/")
    ap.add_argument("--no-atc", action="store_true")
    ap.add_argument("--only-atc", action="store_true")
    ap.add_argument("--play", type=int, default=0)
    ap.add_argument("--shot", default="")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    base = a.url.rstrip("/")
    airports = json.load(urllib.request.urlopen(base + "/api/radio/airports", timeout=60))
    streamed = [f for f in airports["features"] if f["properties"]["stream"]]
    atc = [] if a.no_atc else [f for f in json.load(urllib.request.urlopen(base + "/api/atc/sectors", timeout=120))["features"]
                               if any(r.get("streams") for r in f["properties"]["radio"])]
    keys = sorted({x["key"] for f in streamed for x in f["properties"]["freqs"] if x.get("key")}
                  | {x["key"] for f in atc for r in f["properties"]["radio"] for x in r.get("streams", [])})
    live = {k: probe(k) for k in keys}
    fails: list[str] = []
    rows: list[str] = []
    covered = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("STV_CHROME", "/usr/bin/google-chrome"),
                              args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.route("https://api.planespotters.net/**", lambda r: r.fulfill(status=404, body="{}"))
        page.goto(a.url, wait_until="domcontentloaded")
        page.evaluate("() => localStorage.setItem('stv.test.noauto','1')")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => window.STV && window.STV40 && window.STV.map.isStyleLoaded() && !!window.STV.map.getLayer('radio-pt')", timeout=60000)
        page.wait_for_function("() => window.STV40.radioPrefs().radio_player === true", timeout=15000)
        page.evaluate("() => window.STV.setControlsOpen(true)")  # REGLAGE open: MOTTAGARE must still come on top
        page.wait_for_timeout(1000)

        def front_ok() -> bool:
            return page.evaluate("""() => { const w = document.getElementById('radio-win'), r = w.getBoundingClientRect();
              const el = document.elementFromPoint(r.left + r.width / 2, r.top + 20); return !!el && w.contains(el); }""")

        verified: set[str] = set()

        def listen_all(selector: str, label: str, expected: list[str]) -> None:
            n = page.evaluate("(sel) => document.querySelectorAll(sel).length", selector)
            if n != len(expected):
                fails.append(f"{label}: {n} LYSSNA-knappar, väntade {len(expected)}")
            for i in range(min(n, len(expected))):
                if expected[i] in verified:  # this channel already played from another sector/airport
                    rows.append(f"{label:<34} {expected[i]:<22} OK   (knapp finns, kanalen redan provad)")
                    continue
                page.locator(selector).nth(i).click()
                page.wait_for_function("() => { const s = window.STV40.radioState(); const e = document.getElementById('radio-err'); return (s && s.url) || (e && !e.classList.contains('hidden')); }", timeout=20000)
                st = page.evaluate("() => ({ s: window.STV40.radioState(), open: !document.getElementById('radio-win').classList.contains('hidden'), err: document.getElementById('radio-err').classList.contains('hidden') ? '' : document.getElementById('radio-err').innerText })")
                want = f"{SITE}/live/{expected[i]}.mp3"
                url = (st["s"] or {}).get("url")
                top = front_ok()
                ok = st["open"] and url == want and top
                if not ok:
                    fails.append(f"{label} {expected[i]}: fönster={st['open']} överst={top} url={url} fel={st['err']!r}")
                rows.append(f"{label:<34} {expected[i]:<22} {'OK' if ok else 'FEL':<4} ström: {live.get(expected[i])}")
                if ok and label.startswith("ATC"):
                    verified.add(expected[i])
                page.evaluate("() => window.STV40.stopRadio(true)")

        def goto(lng, lat):
            page.evaluate("([lng, lat]) => { window.STV40.closeAllCards(); ['rad-box','atc-box'].forEach((id) => document.getElementById(id).classList.add('hidden')); window.STV.map.jumpTo({ center: [lng, lat], zoom: 8.5 }); window.STV.map.panBy([300, 0], { animate: false }); }", [lng, lat])
            page.wait_for_function("() => window.STV.map.loaded() && !window.STV.map.isMoving()", timeout=20000)
            page.wait_for_timeout(500)
            return page.evaluate("([lng, lat]) => { const m = window.STV.map, p = m.project([lng, lat]), r = m.getCanvas().getBoundingClientRect(); return [r.left + p.x, r.top + p.y]; }", [lng, lat])

        def open_airport(f) -> list[float] | None:
            pr = f["properties"]
            xy = goto(*f["geometry"]["coordinates"])
            page.mouse.click(xy[0], xy[1])
            try:
                page.wait_for_function("(icao) => { const b = document.getElementById('rad-box'); return b && !b.classList.contains('hidden') && b.innerText.includes(icao); }", arg=pr["icao"], timeout=3000)
                return xy
            except Exception:  # noqa: BLE001
                rows.append(f"{pr['icao']:<34} första klicket öppnade inte, nytt försök")
                page.mouse.click(xy[0], xy[1])
            try:
                page.wait_for_function("(icao) => { const b = document.getElementById('rad-box'); return b && !b.classList.contains('hidden') && b.innerText.includes(icao); }", arg=pr["icao"], timeout=5000)
                return xy
            except Exception:  # noqa: BLE001
                top = page.evaluate("([x, y]) => { const el = document.elementFromPoint(x, y); return el ? (el.id || String(el.className) || el.tagName) : null; }", xy)
                fails.append(f"{pr['icao']}: målrutan öppnas inte vid klick (överst: {top})")
                return None

        for f in ([] if a.only_atc else streamed):
            pr = f["properties"]
            exp = [x["key"] for x in pr["freqs"] if x.get("key")]
            if not open_airport(f):
                continue
            listen_all("#rad-box .rad-listen", pr["icao"] + " LYSSNA", exp[:1])
            if open_airport(f):
                listen_all("#rad-box .rad-play", pr["icao"] + " ▶", exp)
        if atc:
            # only sectors and airports under the pointer: aircraft/vessel/alert symbols would open their own cards
            page.evaluate("""() => { window.STV.setControlsOpen(false); window.STV40.setAtcVisible(true);
              for (const k of ['aircraft', 'vessels', 'alerts', 'spoof', 'heat', 'hex']) if (window.STV.state.layers[k]) window.STV.runAction('layer-' + k); }""")
            page.wait_for_function("() => !!window.STV.map.getLayer('atc-fill')", timeout=30000)
            page.wait_for_timeout(1500)
        for f in atc:
            pr = f["properties"]
            exp = [x["key"] for r in pr["radio"] for x in r.get("streams", [])]
            page.evaluate("() => { window.STV40.closeAllCards(); ['rad-box','atc-box'].forEach((id) => document.getElementById(id).classList.add('hidden')); }")
            pts = walk(f["geometry"]["coordinates"], [])
            xs, ys = [c[0] for c in pts], [c[1] for c in pts]
            page.evaluate("(bb) => window.STV.map.fitBounds(bb, { padding: { top: 60, bottom: 60, left: 60, right: 60 }, duration: 0, maxZoom: 10 })", [[min(xs), min(ys)], [max(xs), max(ys)]])
            # vector layers are drawn without waiting for basemap tiles
            page.wait_for_function("() => !window.STV.map.isMoving()", timeout=20000)
            page.evaluate("() => new Promise((r) => window.STV.map.once('render', () => requestAnimationFrame(() => r())))")
            page.wait_for_timeout(150)
            hit = page.evaluate("""(name) => { const m = window.STV.map, c = m.getCanvas(), W = c.clientWidth, H = c.clientHeight, r = c.getBoundingClientRect();
              let fallback = null;
              for (let y = 40; y < H - 40; y += 24) for (let x = 40; x < W - 40; x += 24) {
                const fs = m.queryRenderedFeatures([x, y], { layers: ['atc-fill', 'radio-pt'] });
                if (!fs.length || fs.some((q) => q.layer.id === 'radio-pt')) continue;
                const el = document.elementFromPoint(r.left + x, r.top + y);
                if (el !== c) continue;
                if (fs[0].properties.name === name) return { x: r.left + x, y: r.top + y, top: name, exact: true };
                if (!fallback && fs.some((q) => q.properties.name === name)) fallback = { x: r.left + x, y: r.top + y, top: fs[0].properties.name, exact: false };
              }
              return fallback; }""", pr["name"])
            label = f"ATC {pr['typ']} {pr['name']}"[:34]
            print("…", label, len(rows), "rader", len(fails), "fel", flush=True)
            if fails:
                print("   senaste fel:", fails[-1], flush=True)
            if not hit:
                fails.append(f"{label}: ingen klickbar punkt")
                continue
            page.mouse.click(hit["x"], hit["y"])
            try:
                page.wait_for_function("(n) => { const b = document.getElementById('atc-box'); return b && !b.classList.contains('hidden') && b.innerText.includes(n); }", arg=hit["top"], timeout=5000)
            except Exception:  # noqa: BLE001
                fails.append(f"{label}: sektorrutan öppnas inte")
                continue
            if hit["exact"]:
                listen_all("#atc-box .atc-listen", label, exp)
            else:
                covered += 1
                # the covering sector's box lists this sector's channels under ÄVEN HÄR
                have = set(page.evaluate("() => [...document.querySelectorAll('#atc-box .atc-listen')].map((b) => b.dataset.key)"))
                same = set(exp) <= have
                rows.append(f"{label:<34} {'täckt av ' + hit['top']:<22} {'OK' if same else 'FEL':<4} kanalerna finns under ÄVEN HÄR")
                if not same:
                    fails.append(f"{label}: helt täckt av {hit['top']}, saknar LYSSNA för {sorted(set(exp) - have)}")
                else:
                    todo = [k for k in exp if k not in verified]
                    for k in todo:
                        listen_all(f"#atc-box .atc-listen[data-key='{k}']", label, [k])
        # real audio through the UI
        played = 0
        if a.play:
            page.evaluate("() => window.STV40.setAtcVisible(false)")
            order = ["satenas_twr"] + [k for k in keys if k != "satenas_twr"]
            for k in order:
                if played >= a.play or live.get(k) != "live":
                    continue
                f = next((g for g in streamed if any(x.get("key") == k for x in g["properties"]["freqs"])), None)
                if not f or not open_airport(f):
                    continue
                i = [x.get("key") for x in f["properties"]["freqs"]].index(k)
                page.locator("#rad-box .rad-play").nth(i).click()
                try:
                    page.wait_for_function("() => { const s = window.STV40.radioState(); return s && s.playing && s.time > 2; }", timeout=90000, polling=500)
                    t1 = page.evaluate("() => window.STV40.radioState().time")
                    page.wait_for_timeout(3000)
                    st = page.evaluate("() => ({ s: window.STV40.radioState(), state: document.getElementById('radio-state').textContent })")
                    ok = st["s"]["time"] > t1 + 1.5
                    rows.append(f"LJUD {k:<26} {'OK' if ok else 'FEL':<4} currentTime {t1:.1f} -> {st['s']['time']:.1f} s, CORS={st['s']['cors']}, läge={st['state']}")
                    if not ok:
                        fails.append(f"ljud {k}: currentTime ökar inte")
                    played += 1
                    if a.shot and played == 1:
                        page.screenshot(path=a.shot)
                except Exception:  # noqa: BLE001
                    err = page.evaluate("() => document.getElementById('radio-state').textContent + ' ' + document.getElementById('radio-err').innerText")
                    fails.append(f"ljud {k}: inget ljud ({err})")
                page.evaluate("() => window.STV40.stopRadio(true)")
        b.close()
    summary = (f"{len(streamed)} flygplatser med ström, {len(atc)} ATC-sektorer med ström ({covered} helt täckta av en annan sektor), "
               f"{len(keys)} strömmar: {sum(1 for v in live.values() if v == 'live')} live, {sum(1 for v in live.values() if v != 'live')} offline")
    out = [summary] + rows + [f"STRÖM {k:<24} {v}" for k, v in sorted(live.items())] + ["FEL " + x for x in fails] + [f"{'OK' if not fails else 'FEL'}: {len(fails)} fel"]
    print("\n".join(out))
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
