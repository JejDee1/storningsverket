#!/usr/bin/env python3
"""Playwright check: every popup/window keeps its content inside its border, crisply placed.

For each window (målruta, ATC- och flygplatsruta, FLYGRADIO · MOTTAGARE, INSTÄLLNINGAR, SENSORER,
REGLAGE, HJÄLP, startguide, arkiv, LÄGESSTATISTIK, LOKALISERING med X4-tabellen, OSINT, DEBUG,
pejlplats, kartmeny, DYGNSRAPPORT inkl. tomt läge och områdesval) at 1280/1440/1920 px and deviceScaleFactor 1, 1.25 and 1.5:

- window.scrollWidth <= clientWidth (no horizontal overflow) and the window fits the viewport,
- every visible descendant's box lies inside the window border horizontally (and vertically
  unless it sits in a vertically scrolling area),
- no element that clips its content horizontally without an ellipsis,
- no scaling and no transform that lands on a fraction of a device pixel (that blurs the text).

    python scripts/check_windows.py http://127.0.0.1:8000/ [--shot DIR] [--only radio,atc] [--quick]
"""
from __future__ import annotations

import argparse
import io
import json
import math
import struct
import sys
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = "/usr/bin/google-chrome"
WIDTHS = (1280, 1440, 1920)
SCALES = (1, 1.25, 1.5)

AUDIT_JS = r"""
(sel) => {
  const root = document.querySelector(sel);
  if (!root) return {missing: true};
  const cs = getComputedStyle(root);
  if (cs.display === 'none' || root.offsetWidth === 0 || root.classList.contains('hidden')) return {missing: true};
  const dpr = window.devicePixelRatio || 1;
  const R = root.getBoundingClientRect();
  const issues = [];
  const name = (e) => (e.id ? '#' + e.id : e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/).slice(0,2).join('.') : '')) + (e.textContent ? ' "' + e.textContent.trim().slice(0, 28) + '"' : '');
  if (root.scrollWidth > root.clientWidth + 1) issues.push('fönstret scrollar i sidled: scrollWidth ' + root.scrollWidth + ' > ' + root.clientWidth);
  if (R.left < -0.5 || R.right > innerWidth + 0.5) issues.push('fönstret går utanför skärmen i sidled');
  if (R.top < -0.5 || R.bottom > innerHeight + 0.5) issues.push('fönstret går utanför skärmen i höjdled: ' + Math.round(R.top) + '–' + Math.round(R.bottom) + ' av ' + innerHeight);
  // crisp placement: border box on whole device pixels, no fractional transforms up the chain
  const frac = (v) => Math.abs(v * dpr - Math.round(v * dpr)) > 0.02;
  for (let e = root; e && e !== document.body; e = e.parentElement) {
    const t = getComputedStyle(e).transform;
    if (t && t !== 'none') {
      const m = t.match(/matrix\(([^)]+)\)/);
      if (!m) { issues.push('3D/skal-transform på ' + name(e)); continue; }
      const v = m[1].split(',').map(Number);
      if (Math.abs(v[0] - 1) > 1e-6 || Math.abs(v[3] - 1) > 1e-6) issues.push('skalning på ' + name(e));
      else if (frac(v[4]) || frac(v[5])) issues.push('transform på delpixel (suddig text): ' + name(e) + ' ' + v[4] + ',' + v[5] + ' @' + dpr);
    }
  }
  const scrollY = (e) => { const o = getComputedStyle(e).overflowY; return (o === 'auto' || o === 'scroll') && e.scrollHeight > e.clientHeight + 1; };
  let checked = 0;
  for (const el of root.querySelectorAll('*')) {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || el.closest('.hidden')) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    if (s.position === 'fixed') continue;
    checked++;
    // nearest clipping ancestor inside the window
    let L = R.left, Rt = R.right, T = R.top, B = R.bottom, vscroll = false;
    for (let a = el.parentElement; a && a !== root.parentElement; a = a.parentElement) {
      const as = getComputedStyle(a);
      if (as.overflowX !== 'visible' && a !== root) { const ar = a.getBoundingClientRect(); L = Math.max(L, ar.left); Rt = Math.min(Rt, ar.right); }
      if (scrollY(a)) vscroll = true;
      if (a === root) break;
    }
    if (scrollY(root)) vscroll = true;
    if (r.left < L - 0.75 || r.right > Rt + 0.75) issues.push('går utanför i sidled: ' + name(el) + ' [' + Math.round(r.left) + '–' + Math.round(r.right) + ' av ' + Math.round(L) + '–' + Math.round(Rt) + ']');
    else if (!vscroll && (r.top < T - 0.75 || r.bottom > B + 0.75)) issues.push('går utanför i höjdled: ' + name(el));
    if (s.overflowX !== 'visible' && el.scrollWidth > el.clientWidth + 1 && s.textOverflow !== 'ellipsis' && !(s.overflowX === 'auto' || s.overflowX === 'scroll'))
      issues.push('klipper innehåll: ' + name(el) + ' (' + el.scrollWidth + ' > ' + el.clientWidth + ')');
    if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 1)
      issues.push('scrollar i sidled: ' + name(el) + ' (' + el.scrollWidth + ' > ' + el.clientWidth + ')');
  }
  return {issues: [...new Set(issues)].slice(0, 12), checked, w: Math.round(R.width), h: Math.round(R.height)};
}
"""

CLOSE_JS = """() => { try { window.STV40 && window.STV40.stopRadio && window.STV40.stopRadio(true); } catch (_) {}
  document.querySelectorAll('.home-dlg, .help, #reglage, .radio-win, #radio-dock, #dr-win, .atc-box, #ctx-menu').forEach((e) => { e.classList.add('hidden'); e.setAttribute('aria-hidden','true'); });
  try { window.STV40.closeAllCards(); } catch (_) {} }"""


def mock_wav(seconds: int = 20, rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 440 * i / rate) * (0.4 + 0.6 * ((i // 1600) % 2)))) for i in range(seconds * rate)))
    return buf.getvalue()


def open_window(pg, name: str):
    """Open one window; return the selector of its bordered box (or None to skip)."""
    act = lambda a: pg.evaluate("(a) => window.STV.runAction(a)", a)
    if name == "installningar": act("settings"); return "#set-dlg .home-card"
    if name == "sensorer": act("sensors"); pg.wait_for_timeout(600); return "#sn-dlg .home-card"
    if name == "reglage": act("controls"); return "#reglage"
    if name == "hjalp": act("help"); return "#help .help-card"
    if name == "startguide": pg.evaluate("() => window.STV40.openWizard(true)"); return "#wiz-dlg .home-card, #wiz-dlg .wiz-card"
    if name == "rapportarkiv": act("report-archive"); pg.wait_for_timeout(800); return "#rep-dlg .home-card"
    if name == "handelsearkiv": act("cases"); pg.wait_for_timeout(800); return "#cases-dlg .home-card"
    if name == "lagesstatistik": act("trend"); pg.wait_for_timeout(1200); return "#trend-panel .help-card"
    if name == "lokalisering-x4": act("quality"); pg.wait_for_timeout(3500); return "#qual-dlg .home-card"
    if name == "osint": act("osint"); pg.wait_for_timeout(1200); return "#osint-dlg .home-card"
    if name == "debug": act("debug"); pg.wait_for_timeout(800); return "#debug-dlg .home-card"
    if name == "pejlplats": act("home-set"); return "#home-dlg .home-card"
    if name == "kartmeny": act("map-menu"); return "#ctx-menu"
    if name == "malruta":
        ok = pg.evaluate("""() => { const s = window.STV.state; const a = (s.aircraft || []).find((x) => x.lat != null || x._lat != null);
          const v = (s.vessels || [])[0]; if (a) { window.STV40.openCard('ac', a.icao); return true; } if (v) { window.STV40.openCard('vs', v.mmsi); return true; } return false; }""")
        pg.wait_for_timeout(400)
        return ".follow-card:not(.atc-box)" if ok else None
    if name == "flygplats":
        pg.evaluate("""() => window.STV40.openRadioBox({icao: 'ESGG', name: 'Göteborg Landvetter', kind: 'civil',
          radio: JSON.stringify([{role: 'TWR', call: 'Landvetter Tower', freqs: ['118.805'], listen: true},
                                 {role: 'APP', call: 'Göteborg Approach', freqs: ['124.555', '119.105'], listen: true},
                                 {role: 'ATIS', call: 'Landvetter ATIS', freqs: ['126.555'], listen: false}])}, null)""")
        pg.wait_for_timeout(300)
        return "#rad-box"
    if name == "atc":
        pg.evaluate("() => window.STV40.setAtcVisible(true)")
        pg.evaluate("() => window.STV.map.jumpTo({center:[12.3,57.75], zoom:7.2})")
        pg.wait_for_timeout(2500)
        pt = pg.evaluate("""() => { const m = window.STV.map, c = m.getCanvas(); const W = c.clientWidth, H = c.clientHeight;
          const base = (f) => ['atc-fill', 'atc-line', 'atc-label'].includes(f.layer.id) || ['raster', 'background', 'fill', 'line'].includes(f.layer.type);
          for (let y = 140; y < H - 140; y += 25) for (let x = 140; x < W - 420; x += 25) {
            const fs = m.queryRenderedFeatures([x, y]); const a = fs.find((f) => f.layer.id === 'atc-fill');
            if (!a || !fs.every(base)) continue;
            const b = c.getBoundingClientRect(); return [b.left + x, b.top + y]; } return null; }""")
        if not pt: return None
        pg.mouse.click(pt[0], pt[1]); pg.wait_for_timeout(900)
        return "#atc-box"
    if name == "flygradio":
        pg.evaluate("() => window.STV40.playRadio({icao: 'ESGG', name: 'Göteborg Landvetter Tower', freq: '118.805'})")
        pg.wait_for_timeout(1800)
        return "#radio-win"
    if name == "dygnsrapport":
        act("daily-report"); pg.wait_for_timeout(1500); return "#dr-win"
    if name in ("dygnsrapport-tom", "dygnsrapport-omraden"):
        mock = MOCK_EMPTY if name == "dygnsrapport-tom" else MOCK_LIST
        pg.route("**/api/reports", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(mock)))
        pg.route(lambda u: "/api/reports/2030-01-0" in u, lambda r: r.fulfill(status=200, content_type="application/json",
                 body=json.dumps(MOCK_GEOJSON if r.request.url.endswith(".geojson") else MOCK_REPORT)))
        act("daily-report"); pg.wait_for_timeout(1200)
        if name == "dygnsrapport-omraden":
            pg.select_option("#dr-area", "Gotland/Mellersta Östersjön"); pg.wait_for_timeout(300)
        return "#dr-win"
    raise ValueError(name)


MOCK_EMPTY = {"reports": []}
MOCK_LIST = {"reports": [{"day": f"2030-01-0{i}", "level": lv, "level_label": lab} for i, lv, lab in
                         ((3, "P1", "P1 – allvarlig störning"), (2, "P2", "P2 – tydlig störning"), (1, "ok", "Ingen störning"))]}
_REG = [("Kaliningrad/Gdańskbukten", 14, 6, 97.0), ("Gotland/Mellersta Östersjön", 5, 9, 81.5), ("Baltikum/Rigabukten", 3, 4, 66.0),
        ("Södra Östersjön/Polens kust", 2, 7, 58.0), ("Finska viken", 0, 3, 31.0), ("Skagerrak/Kattegat", 0, 1, 22.0)]
MOCK_REPORT = {"day": "2030-01-03", "alarm_level": "P1", "n_red_cells": 24, "n_yellow_cells": 30, "n_degraded_aircraft": 412, "n_spoof_events": 37,
               "window": {"start": "2030-01-02T21:00:00Z", "end": "2030-01-03T21:00:00Z"},
               "regions": [{"region": r, "n_red": a, "n_yellow": b, "max_pct_bad": c} for r, a, b, c in _REG],
               "files": {"geojson": "stv-2030-01-03.geojson"},
               "summary": "Störningsverket – Pejl m/26 · dagsrapport 2030-01-03 (UTC)\n\nGNSS-störning: 24 röda och 30 gula H3-celler; 412 luftfartyg rapporterade låg integritet någon gång. "
                          "Per område: Kaliningrad/Gdańskbukten 14 röda/6 gula (max 97 %); Gotland/Mellersta Östersjön 5 röda/9 gula (max 82 %); en mycket lång rad utan mellanslag: "
                          "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA."}
MOCK_GEOJSON = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": None, "properties": {"typ": "störning", "h3_cell": f"8508b48{i:02d}ffffff", "region": "Gotland/Mellersta Östersjön",
     "n_red": 1 if i < 5 else 0, "n_yellow": 0 if i < 5 else 1, "max_pct_bad": 90 - i * 4, "first": "2030-01-03T04:15:00Z", "last": "2030-01-03T07:45:00Z"}}
    for i in range(14)]}


ALL = ["dygnsrapport", "dygnsrapport-tom", "dygnsrapport-omraden", "flygradio", "flygplats", "atc", "malruta", "installningar", "sensorer", "reglage", "hjalp", "startguide",
       "rapportarkiv", "handelsearkiv", "lagesstatistik", "lokalisering-x4", "osint", "debug", "pejlplats", "kartmeny"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?", default="http://127.0.0.1:8000/")
    ap.add_argument("--shot", help="katalog för skärmbilder av varje fönster (1440 px, skala 1)")
    ap.add_argument("--shot-prefix", default="")
    ap.add_argument("--shot-scale", type=float, default=1.0, help="deviceScaleFactor för skärmbilderna (1, 1.25 eller 1.5)")
    ap.add_argument("--only", default="")
    ap.add_argument("--quick", action="store_true", help="bara 1440 px, skala 1 och 1,5")
    a = ap.parse_args()
    names = [n for n in ALL if not a.only or n in a.only.split(",")]
    combos = [(1440, 1), (1440, 1.5)] if a.quick else [(w, s) for w in WIDTHS for s in SCALES]
    if a.shot and a.quick and (1440, a.shot_scale) not in combos:
        combos.append((1440, a.shot_scale))
    ok = fail = 0
    failures: list[str] = []
    wav = mock_wav()
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=CHROME, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"])
        for (w, s) in combos:
            h = {1280: 800, 1440: 900, 1920: 1080}[w]
            ctx = br.new_context(viewport={"width": w, "height": h}, device_scale_factor=s)
            ctx.route("**/api/radio/resolve*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
                {"ok": True, "name": "Göteborg Landvetter Tower", "freq": "118.805", "icao": "ESGG",
                 "url": "https://flygradiolive.se/live/test.mp3", "source": "https://flygradiolive.se/"})))
            ctx.route("https://flygradiolive.se/live/**", lambda r: r.fulfill(status=200, body=wav, headers={"Content-Type": "audio/wav", "Access-Control-Allow-Origin": "*"}))
            ctx.route("**/api/prefs", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"radio_player": True})))
            ctx.route("**/api/radio/relay", lambda r: r.fulfill(status=503, content_type="application/json", body=json.dumps({"ok": False})))  # direct (mocked) stream
            pg = ctx.new_page()
            pg.add_init_script("localStorage.setItem('stv.test.noauto','1')")
            pg.goto(a.url, wait_until="domcontentloaded")
            pg.wait_for_function("() => window.STV && window.STV40 && window.STV.map && window.STV.map.loaded()", timeout=60000)
            pg.wait_for_timeout(2500)
            pg.evaluate(CLOSE_JS)
            pg.evaluate("() => window.STV40.loadPrefs && window.STV40.loadPrefs()")
            pg.wait_for_timeout(300)
            for n in names:
                pg.evaluate(CLOSE_JS); pg.wait_for_timeout(150)
                sel = open_window(pg, n)
                if sel is None:
                    print(f"SKIP {w}px @{s}: {n} (inget att öppna)"); continue
                res = None
                for one in sel.split(", "):
                    res = pg.evaluate(AUDIT_JS, one)
                    if not res.get("missing"): sel = one; break
                if res.get("missing"):
                    fail += 1; failures.append(f"{w}px @{s} {n}: fönstret öppnades inte ({sel})"); print("FEL ", failures[-1]); continue
                for pw in pg.query_selector_all("input[type=password]"):
                    pw.evaluate("e => e.value = ''")
                if a.shot and w == 1440 and abs(s - a.shot_scale) < 1e-6:
                    Path(a.shot).mkdir(parents=True, exist_ok=True)
                    box = pg.eval_on_selector(sel, "e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
                    m = 24
                    clip = {"x": max(0, box[0] - m), "y": max(0, box[1] - m), "width": min(w, box[2] + 2 * m), "height": min(h, box[3] + 2 * m)}
                    clip["width"] = min(clip["width"], w - clip["x"]); clip["height"] = min(clip["height"], h - clip["y"])
                    if clip["width"] > 0 and clip["height"] > 0:
                        pg.screenshot(path=str(Path(a.shot) / f"{a.shot_prefix}{n}.png"), clip=clip)
                if res["issues"]:
                    fail += 1
                    failures.append(f"{w}px @{s} {n}: " + " | ".join(res["issues"]))
                    print("FEL ", failures[-1])
                else:
                    ok += 1
                    print(f"OK   {w}px @{s}: {n} ({res['w']}×{res['h']}, {res['checked']} element)")
            ctx.close()
        br.close()
    print(f"RESULTAT: {ok} kontroller OK, {fail} fel")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
