#!/usr/bin/env python3
"""Playwright check: pinned målrutor follow their map anchor smoothly while the map moves.

C2 (MapLibre): a pinned aircraft målruta, the airport box and the hover card are sampled on every
animation frame during an animated pan, a zoom + rotate and a fly back. Per frame the box position
must equal the placement rule for the anchor's projected point (error <= MAX_ERR px) and the box
may not jump relative to its anchor between frames (<= MAX_JUMP px, flips at the screen edge
excluded). Leaflet (RUTNÄT): a popup is sampled the same way during an animated pan.

    python scripts/check_follow_smooth.py http://127.0.0.1:8000/
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

MAX_ERR = 2.0
MAX_JUMP = 2.0

SAMPLER = r"""
async ({ steps }) => {
  const stv = window.STV, map = stv.map;
  const boxes = [...document.querySelectorAll('#follow-stack .follow-card:not(.hidden), #hover-card:not(.hidden)')];
  const parse = (el) => { const m = /translate3d\(([-\d.]+)px,\s*([-\d.]+)px/.exec(el.style.transform || ''); return m ? [+m[1], +m[2]] : null; };
  const snap = (v) => { const d = window.devicePixelRatio || 1; return Math.round(v * d) / d; };
  const anchorOf = (el) => {
    if (el.id === 'rad-box' || el.id === 'atc-box') return window.__anchorLL[el.id];
    if (el.id === 'hover-card') { const h = stv.state.hover; const r = h && (h.kind === 'ac' ? stv.state.aircraft.find((a) => String(a.icao) === String(h.key)) : null); return r ? [r._lng, r._lat] : null; }
    const key = el.dataset.key; const r = stv.state.aircraft.find((a) => String(a.icao) === key); return r ? [r._lng, r._lat] : null;
  };
  const expect = (el, p) => {
    const c = map.getContainer(), W = c.clientWidth, H = c.clientHeight, w = el.offsetWidth, h = el.offsetHeight;
    let x = p.x + 16, y = p.y + 16;
    if (x + w > W - 6) x = p.x - w - 16;
    if (y + h > H - 6) y = p.y - h - 16;
    x = Math.min(Math.max(4, x), Math.max(4, W - w - 4)); y = Math.min(Math.max(4, y), Math.max(4, H - h - 4));
    return [snap(x), snap(y)];
  };
  const res = { frames: 0, maxErr: 0, maxJump: 0, worst: '', boxes: boxes.map((b) => b.id || b.dataset.key) };
  const prev = new Map();
  let t0 = 0, done = false;
  const sample = () => {
    res.frames++;
    for (const el of boxes) {
      const a = parse(el), ll = anchorOf(el);
      if (!a || !ll) continue;
      const p = map.project(ll), e = expect(el, p);
      const err = Math.max(Math.abs(a[0] - e[0]), Math.abs(a[1] - e[1]));
      if (err > res.maxErr) { res.maxErr = err; res.worst = (el.id || el.dataset.key) + ' frame ' + res.frames + ' box ' + a + ' expected ' + e; }
      const q = prev.get(el);
      const W0 = map.getContainer().clientWidth, H0 = map.getContainer().clientHeight;
      const isClamped = (x, y) => x <= 4.5 || y <= 4.5 || x + el.offsetWidth >= W0 - 4.5 || y + el.offsetHeight >= H0 - 4.5;
      // relative to the anchor: the box offset from the anchor may only change at a flip/clamp
      const off = [a[0] - p.x, a[1] - p.y];
      if (q) {
        const j = Math.max(Math.abs(off[0] - q[0]), Math.abs(off[1] - q[1]));
        const flipped = Math.abs(off[0] - q[0]) > el.offsetWidth * 0.5 || Math.abs(off[1] - q[1]) > el.offsetHeight * 0.5;
        const clamped = isClamped(e[0], e[1]) || (q.length > 2 && q[2]);
        if (!flipped && !clamped && j > res.maxJump) { res.maxJump = j; res.worstJump = (el.id || el.dataset.key) + ' frame ' + res.frames + ' off ' + off.map(Math.round) + ' prev ' + q.map(Math.round) + ' size ' + el.offsetWidth + 'x' + el.offsetHeight + ' e ' + e; }
      }
      prev.set(el, [off[0], off[1], isClamped(a[0], a[1])]);
    }
    if (!done) requestAnimationFrame(sample);
  };
  t0 = performance.now();
  requestAnimationFrame(sample);
  for (const s of steps) {
    await new Promise((resolve) => { map.once('moveend', resolve); map.easeTo(Object.assign({ duration: 1400, easing: (t) => t }, s)); });
  }
  done = true;
  res.ms = performance.now() - t0;
  res.fps = Math.round(res.frames / (res.ms / 1000));
  return res;
}
"""

LEAFLET = r"""
async () => {
  const m = window.STVAlt.getMap();
  const ll = m.getCenter();
  const pop = L.popup({ autoPan: false }).setLatLng(ll).setContent('<b>TEST</b> målruta').openOn(m);
  await new Promise((r) => setTimeout(r, 300));
  const el = pop.getElement(), cont = m.getContainer().getBoundingClientRect();
  const off0 = (() => { const r = el.getBoundingClientRect(), p = m.latLngToContainerPoint(ll); return [r.left - cont.left - p.x, r.top - cont.top - p.y]; })();
  const res = { frames: 0, maxErr: 0, maxJump: 0 };
  let done = false, prev = null;
  const sample = () => {
    res.frames++;
    const r = el.getBoundingClientRect(), p = m.latLngToContainerPoint(ll);
    const off = [r.left - cont.left - p.x, r.top - cont.top - p.y];
    const err = Math.max(Math.abs(off[0] - off0[0]), Math.abs(off[1] - off0[1]));
    res.maxErr = Math.max(res.maxErr, err);
    if (prev) res.maxJump = Math.max(res.maxJump, Math.abs(off[0] - prev[0]), Math.abs(off[1] - prev[1]));
    prev = off;
    if (!done) requestAnimationFrame(sample);
  };
  const t0 = performance.now();
  requestAnimationFrame(sample);
  await new Promise((r) => { m.once('moveend', r); m.panBy([420, 200], { animate: true, duration: 1.4, easeLinearity: 1 }); });
  await new Promise((r) => { m.once('moveend', r); m.panBy([-420, -200], { animate: true, duration: 1.4, easeLinearity: 1 }); });
  done = true;
  res.fps = Math.round(res.frames / ((performance.now() - t0) / 1000));
  m.closePopup(pop);
  return res;
}
"""


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/"
    shot = sys.argv[2] if len(sys.argv) > 2 else ""
    chrome = os.environ.get("STV_CHROME", "/usr/bin/google-chrome")
    fails = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome, args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.route("https://api.planespotters.net/**", lambda r: r.fulfill(status=404, body="{}"))
        page.goto(url, wait_until="domcontentloaded")
        page.evaluate("() => localStorage.setItem('stv.test.noauto','1')")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("() => window.STV && window.STV40 && window.STV.map && window.STV.map.isStyleLoaded()", timeout=60000)
        page.wait_for_timeout(1500)
        # a synthetic aircraft so the check works offline; real ones are fine too
        page.evaluate("""() => {
          const c = window.STV.map.getCenter();
          window.__fakeAc = { icao: 'abc123', flight: 'TEST01', reg: 'SE-TST', _lat: c.lat + 0.05, _lng: c.lng - 0.1, alt_baro: 12000, source: 'test' };
          const s = window.STV.state; s.aircraft = (s.aircraft || []).filter((a) => a.icao !== 'abc123').concat([window.__fakeAc]);
          window.STV40.openCard('ac', 'abc123');
          document.querySelectorAll('#follow-stack .follow-card').forEach((el) => { if (!el.id) el.dataset.key = 'abc123'; });
          window.__anchorLL = { 'rad-box': [c.lng + 0.15, c.lat - 0.08] };
          window.STV40.openRadioBox({ icao: 'ESSA', name: 'Stockholm-Arlanda Airport', kind: 'civil', country: 'SE', stream: false, freqs: [] },
                                     { lng: c.lng + 0.15, lat: c.lat - 0.08 });
          // keep the synthetic aircraft in the list across data refreshes
          setInterval(() => { const st = window.STV.state; if (!st.aircraft.find((a) => a.icao === 'abc123')) st.aircraft = st.aircraft.concat([window.__fakeAc]); }, 50);
        }""")
        page.wait_for_timeout(600)
        steps = [{"offset": [0, 0], "center": None}]
        r = page.evaluate(SAMPLER, {"steps": [
            {"center": page.evaluate("() => { const c = window.STV.map.getCenter(); return [c.lng + 0.9, c.lat + 0.35]; }")},
            {"zoom": page.evaluate("() => window.STV.map.getZoom() + 1.2"), "bearing": 35},
            {"zoom": page.evaluate("() => window.STV.map.getZoom()"), "bearing": 0,
             "center": page.evaluate("() => { const c = window.STV.map.getCenter(); return [c.lng, c.lat]; }")},
        ]})
        ok = r["maxErr"] <= MAX_ERR and r["maxJump"] <= MAX_JUMP and r["frames"] > 30
        fails += 0 if ok else 1
        print(f"C2 (MapLibre): {r['frames']} bilder, {r['fps']} fps, max fel {r['maxErr']:.2f} px, max hopp {r['maxJump']:.2f} px, rutor {r['boxes']} -> {'OK' if ok else 'FEL ' + str(r.get('worst')) + ' | ' + str(r.get('worstJump'))}")
        if shot:
            page.evaluate("() => window.STV.map.panBy([260, 120], { duration: 900 })")
            page.wait_for_timeout(450)
            page.screenshot(path=shot)
            page.wait_for_timeout(700)
        # Leaflet (RUTNÄT)
        page.evaluate("() => window.STV.setView('alt')")
        page.wait_for_function("() => window.STVAlt && window.STVAlt.getMap()", timeout=30000)
        page.wait_for_timeout(1500)
        r2 = page.evaluate(LEAFLET)
        ok2 = r2["maxErr"] <= MAX_ERR and r2["maxJump"] <= MAX_JUMP and r2["frames"] > 30
        fails += 0 if ok2 else 1
        print(f"RUTNÄT (Leaflet): {r2['frames']} bilder, {r2['fps']} fps, max fel {r2['maxErr']:.2f} px, max hopp {r2['maxJump']:.2f} px -> {'OK' if ok2 else 'FEL'}")
        b.close()
    print(f"{'OK' if not fails else 'FEL'}: {fails} fel")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
