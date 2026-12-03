"""Top bar symmetry and "no empty boxes" check in a real browser.

    python scripts/check_topbar.py http://127.0.0.1:8000/ [--shot out.png]

1. C2 / RUTNÄT / DELAD have the same top, height and vertical centre as
   INSTÄLLNINGAR / SENSORER / REGLAGE / ? / STÄNG MÅLRUTOR (±0.5 px).
2. No visible element with a border or outline has empty text (status banners,
   badges, boxes) — in C2, RUTNÄT and DELAD.
Exit code 0 = OK. Prints "RESULTAT: N kontroller OK, M fel".
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

EMPTY_JS = r"""() => {
  const out = [];
  for (const el of document.querySelectorAll('body *')) {
    if (el.closest('.maplibregl-map canvas, .leaflet-pane, svg')) continue;
    if (['INPUT', 'SELECT', 'TEXTAREA', 'CANVAS', 'IMG', 'HR', 'OPTION'].includes(el.tagName)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity === 0) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) continue;
    const bordered = ['Top', 'Right', 'Bottom', 'Left'].filter((s) => parseFloat(cs['border' + s + 'Width']) > 0 && cs['border' + s + 'Style'] !== 'none').length >= 3
      || (parseFloat(cs.outlineWidth) > 0 && cs.outlineStyle !== 'none');
    if (!bordered) continue;
    // small filled colour swatches (legends) carry meaning through their colour
    if (r.width <= 16 && r.height <= 16 && !/rgba\(0, 0, 0, 0\)|transparent/.test(cs.backgroundColor)) continue;
    let anc = el.parentElement, hiddenAnc = false;
    while (anc) { const c = getComputedStyle(anc); if (c.display === 'none' || c.visibility === 'hidden' || +c.opacity === 0) { hiddenAnc = true; break; } anc = anc.parentElement; }
    if (hiddenAnc) continue;
    if ((el.innerText || '').trim() || el.querySelector('img, svg, canvas, input, select, textarea, .maplibregl-canvas')) continue;
    if (el.classList.contains('maplibregl-map') || el.classList.contains('leaflet-container')) continue;
    out.push((el.tagName + '#' + el.id + '.' + String(el.className)).slice(0, 80) + ' @' + Math.round(r.x) + ',' + Math.round(r.y) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  return out;
}"""

RECT_JS = """() => {
  const q = (sel) => [...document.querySelectorAll(sel)].filter((e) => getComputedStyle(e).display !== 'none').map((e) => { const r = e.getBoundingClientRect(); return {t: e.textContent.trim(), top: r.top, h: r.height, c: r.top + r.height / 2}; });
  return {views: q('#view-switch button'), tools: q('.hud-tools > .help-btn'), label: q('#map-views-label'), frame: q('#map-views')};
}"""


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/"
    shot = sys.argv[sys.argv.index("--shot") + 1] if "--shot" in sys.argv else None
    ok = bad = 0

    def check(cond: bool, name: str, detail: str = "") -> None:
        nonlocal ok, bad
        if cond:
            ok += 1
        else:
            bad += 1
            print("FEL", name, detail)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("STV_CHROME", "/usr/bin/google-chrome"),
                              args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.goto(url, wait_until="domcontentloaded")
        pg.evaluate("() => localStorage.setItem('stv.test.noauto', '1')")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_function("() => window.STV && window.STV40", timeout=30000)
        pg.wait_for_timeout(2500)
        r = pg.evaluate(RECT_JS)
        ref = r["tools"][0]
        for v in r["views"]:
            check(abs(v["top"] - ref["top"]) <= 0.5, f"{v['t']}: samma topp som {ref['t']}", f"{v['top']} vs {ref['top']}")
            check(abs(v["h"] - ref["h"]) <= 0.5, f"{v['t']}: samma höjd som {ref['t']}", f"{v['h']} vs {ref['h']}")
            check(abs(v["c"] - ref["c"]) <= 0.5, f"{v['t']}: samma mittlinje som {ref['t']}", f"{v['c']} vs {ref['c']}")
        for t in r["tools"]:
            check(abs(t["c"] - ref["c"]) <= 0.5 and abs(t["h"] - ref["h"]) <= 0.5, f"{t['t']}: samma mittlinje/höjd", str(t))
        fr, lb = r["frame"][0], r["label"][0]
        check(abs(fr["c"] - ref["c"]) <= 0.5, "KARTLÄGE-ramen centrerad på knappraden", f"{fr['c']} vs {ref['c']}")
        check(lb["t"] == "KARTLÄGE" and lb["top"] < fr["top"] + 2, "KARTLÄGE-etiketten ligger på ramen", str(lb))
        check(float(lb["top"]).is_integer() or abs(lb["top"] * 2 - round(lb["top"] * 2)) < 1e-6, "etiketten på hel/halv pixel", str(lb["top"]))
        if shot:
            pg.screenshot(path=shot)
        for view in ("c2", "alt", "split"):
            pg.evaluate(f"STV.setView('{view}')")
            pg.wait_for_timeout(1200)
            empty = pg.evaluate(EMPTY_JS)
            check(not empty, f"{view}: inga tomma rutor med ram", "; ".join(empty))
        pg.evaluate("STV.setView('c2')")
        b.close()
    print(f"RESULTAT: {ok} kontroller OK, {bad} fel")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
