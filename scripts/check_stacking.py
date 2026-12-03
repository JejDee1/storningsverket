"""Headless browser audit: every overlay is topmost in C2, RUTNÄT and DELAD.

Usage: python scripts/check_stacking.py http://127.0.0.1:8000/ [screenshot_dir]

For each view it opens each overlay and asks the browser which element is topmost
(document.elementFromPoint) at the overlay's centre and four inner points; all must
belong to the overlay. Elements that are click-through on purpose (pointer-events: none,
e.g. corner readouts and hover cards) are made hit-testable only while probing.
Items that cannot be opened without data (hover card, map tooltip) are reported as
skipped. Exit code 0 = no overlay was covered. Needs playwright + Chromium/Chrome.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

PROBE = """(sel) => {
  const el = [...document.querySelectorAll(sel)].find(e => e.offsetParent !== null || getComputedStyle(e).position === 'fixed');
  if (!el || el.classList.contains('hidden')) return {visible: false};
  const b0 = el.getBoundingClientRect();
  // Only probe the painted part: clip by ancestors that hide overflow (e.g. a map edge).
  let L = b0.left, T = b0.top, R = b0.right, B = b0.bottom;
  for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
    const cs = getComputedStyle(a);
    if (cs.overflow !== 'visible' || cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
      const q = a.getBoundingClientRect();
      L = Math.max(L, q.left); T = Math.max(T, q.top); R = Math.min(R, q.right); B = Math.min(B, q.bottom);
    }
  }
  const r = {left: L, top: T, width: R - L, height: B - T};
  if (r.width < 2 || r.height < 2) return {visible: false};
  const st = document.createElement('style');
  st.textContent = sel + ', ' + sel + ' * { pointer-events: auto !important; }';
  document.head.appendChild(st);
  const pts = [[0.5, 0.5], [0.2, 0.25], [0.8, 0.25], [0.2, 0.75], [0.8, 0.75]];
  const bad = [];
  for (const [fx, fy] of pts) {
    const x = r.left + r.width * fx, y = r.top + r.height * fy;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    const top = document.elementFromPoint(x, y);
    if (!top || !el.contains(top)) bad.push({x: Math.round(x), y: Math.round(y), top: top ? (top.id || String(top.getAttribute('class') || '').slice(0, 60) || top.tagName) : null});
  }
  st.remove();
  return {visible: true, bad};
}"""

MAP_EL = "document.getElementById(STV.state.view === 'c2' ? 'map' : 'alt-map').getBoundingClientRect()"

# name, selector, open (JS), close (JS), required, views (None = all)
ITEMS = [
    ("toppfält", ".top-hud", "", "", True, None),
    ("statusrad", "#status-bar", "", "", True, None),
    ("larmlista", "#alert-panel", "", "", True, ("c2",)),
    ("måldata", "#detail-panel", "", "", True, ("c2",)),
    ("hörnavläsning", "#cursor-readout", "", "", True, ("c2", "split")),
    ("avståndsetikett", "#range-readout", "", "", True, ("c2", "split")),
    ("RUTNÄT-panel/legend", "#alt-panel", "", "", True, ("alt", "split")),
    ("REGLAGE", "#reglage",
     f"STV.setControlsOpen(true); (() => {{ const r = document.getElementById('reglage'); const m = {MAP_EL}; r.style.left = Math.max(4, Math.min(Math.round(m.left + 40), innerWidth - r.offsetWidth - 8)) + 'px'; r.style.top = Math.max(4, Math.min(Math.round(m.top + 40), innerHeight - r.offsetHeight - 8)) + 'px'; }})()",
     "STV.setControlsOpen(false)", True, None),
    ("hjälp (?)", "#help .help-card", "STV.runAction('help')", "STV.runAction('help')", True, None),
    ("trendpanel", "#trend-panel .help-card", "STV.runAction('trend')", "STV.runAction('trend')", True, None),
    ("ANGE HEM-dialog", "#home-dlg .home-card", "STV.openHomeDialog(null)", "document.getElementById('home-cancel').click()", True, None),
    ("kartmeny (högerklick)", "#ctx-menu",
     f"(() => {{ const m = {MAP_EL}; STV.openCtxMenu(m.left + m.width / 2, m.top + m.height / 2, 57.7, 12.4); }})()",
     "document.getElementById('ctx-menu').classList.add('hidden')", True, None),
    ("kartmeny: undermeny sensorplats", "#ctx-sub",
     f"(() => {{ const m = {MAP_EL}; STV.openCtxMenu(m.left + m.width / 2, m.top + m.height / 2, 57.7, 12.4); document.getElementById('ctx-sensor-btn').click(); }})()",
     "document.getElementById('ctx-menu').classList.add('hidden')", True, None),
    ("tidslinje (uppspelning)", "#playback-bar", "STV.runAction('pb-toggle')", "STV.runAction('pb-toggle')", True, None),
    ("infokort C2 (hovring)", "#hover-card",
     "(() => { const a = STV.state.aircraft.find(x => x._lat); if (!a) return; STV.map.jumpTo({center: [a._lng, a._lat]}); STV.state.hover = {kind: 'ac', key: String(a.icao), pinned: true}; })()",
     "STV.state.hover = null", False, ("c2", "split")),
    ("kartetikett RUTNÄT (tooltip)", ".leaflet-tooltip",
     "(() => { const m = window.STVAlt && STVAlt.getMap(); if (!m) return; let done = false; m.eachLayer(l => { if (!done && l.getTooltip && l.getTooltip() && l.getLatLng && m.getBounds().contains(l.getLatLng())) { l.openTooltip(); done = true; } }); })()",
     "(() => { const m = window.STVAlt && STVAlt.getMap(); if (m) m.eachLayer(l => l.closeTooltip && l.closeTooltip()); })()", False, ("alt", "split")),
]

FIT = """() => {
  const body = document.querySelector('#reglage .reglage-body');
  const panel = document.getElementById('reglage').getBoundingClientRect();
  if (!body) return ['no panel'];
  const out = [];
  if (body.scrollWidth > body.clientWidth + 1) out.push('horizontal overflow ' + body.scrollWidth + '>' + body.clientWidth);
  if (panel.right > innerWidth + 1 || panel.bottom > innerHeight + 1 || panel.left < -1 || panel.top < -1) out.push('panel outside window');
  for (const b of body.querySelectorAll('button')) {
    const r = b.getBoundingClientRect();
    if (r.right > panel.right + 1 || r.left < panel.left - 1) out.push('clipped: ' + b.dataset.act);
  }
  return out;
}"""

VIEW_SV = {"c2": "C2", "alt": "RUTNÄT", "split": "DELAD"}


async def run(url: str, out_dir: str | None, chrome: str | None, shots: dict[str, str] | None = None) -> tuple[list[str], list[str], int]:
    from playwright.async_api import async_playwright

    errors: list[str] = []
    skipped: list[str] = []
    n_ok = 0
    async with async_playwright() as p:
        kw = {"args": ["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"]}
        if chrome:
            kw["executable_path"] = chrome
        b = await p.chromium.launch(**kw)
        vw, vh = (int(x) for x in os.environ.get("STV_VIEWPORT", "1600x900").split("x"))
        pg = await b.new_page(viewport={"width": vw, "height": vh})
        await pg.goto(url, wait_until="networkidle")
        await pg.evaluate("localStorage.removeItem('stv.reglage.pos'); localStorage.removeItem('stv.reglage.open'); localStorage.setItem('stv.test.noauto', '1')")
        await pg.reload(wait_until="networkidle")
        inject = os.environ.get("STV_STACK_INJECT_CSS")  # self-test: re-create the old bug
        if inject:
            await pg.add_style_tag(content=inject)
        await pg.wait_for_timeout(5000)
        for view in ("c2", "alt", "split"):
            await pg.evaluate(f"STV.setView('{view}')")
            await pg.wait_for_timeout(2500)
            for name, sel, opener, closer, required, views in ITEMS:
                if views and view not in views:
                    continue
                if opener:
                    await pg.evaluate(opener)
                    await pg.wait_for_timeout(700)
                res = await pg.evaluate(PROBE, sel)
                label = f"{name} i {VIEW_SV[view]}"
                if not res.get("visible"):
                    (errors if required else skipped).append(label + ": syns inte")
                elif name == "REGLAGE" and (fit := await pg.evaluate(FIT)):
                    errors.append(label + ": knappar får inte plats: " + ", ".join(fit))
                elif res["bad"]:
                    errors.append(label + ": täcks av " + json.dumps(res["bad"], ensure_ascii=False))
                else:
                    n_ok += 1
                key = f"{name}:{view}"
                if out_dir and shots and key in shots:
                    await pg.screenshot(path=os.path.join(out_dir, shots[key]))
                if closer:
                    await pg.evaluate(closer)
                    await pg.wait_for_timeout(300)
        await b.close()
    return errors, skipped, n_ok


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/"
    out = sys.argv[2] if len(sys.argv) > 2 else None
    errs, skipped, n_ok = asyncio.run(run(url, out, os.environ.get("STV_CHROME")))
    for e in errs:
        print("FEL:", e)
    for s in skipped:
        print("HOPPADES ÖVER:", s)
    print(f"{n_ok} kontroller OK, {len(errs)} fel, {len(skipped)} överhoppade")
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
