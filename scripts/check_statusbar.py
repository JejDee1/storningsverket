"""Bottom status bar: no clipped text, no overlapping cells (Playwright).

    STV_URL=http://127.0.0.1:8770/ python scripts/check_statusbar.py [--shot PATH]

At 1280, 1440 and 1920 px: every visible cell has scrollWidth <= clientWidth, cells do not
overlap, the bar does not overflow, every cell has label + value rows and a full-text title.
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("STV_URL", "http://127.0.0.1:8770/")
SHOT = sys.argv[sys.argv.index("--shot") + 1] if "--shot" in sys.argv else None

MEASURE = """() => {
  const bar = document.getElementById('status-bar');
  const cells = [...bar.children].filter((e) => e.id && getComputedStyle(e).display !== 'none' && e.textContent.trim());
  const r = cells.map((e) => { const b = e.getBoundingClientRect(); return { id: e.id, l: b.left, r: b.right, t: b.top, bt: b.bottom,
    sw: e.scrollWidth, cw: e.clientWidth, rows: e.querySelectorAll('.sb-l, .sb-v').length, title: e.title || '',
    kids: [...e.querySelectorAll('.sb-l, .sb-v')].map((k) => [k.scrollWidth, k.clientWidth]),
    stacked: (() => { const l = e.querySelector('.sb-l'), v = e.querySelector('.sb-v'); return !l || !v || l.getBoundingClientRect().bottom <= v.getBoundingClientRect().top + 1; })() }; });
  const bb = bar.getBoundingClientRect();
  return { cells: r, barOverflow: bar.scrollWidth - bar.clientWidth, barR: bb.right, barT: bb.top, barB: bb.bottom,
           hidden: [...bar.children].filter((e) => e.classList.contains('sb-hidden')).map((e) => e.id) };
}"""


def main() -> int:
    ok = fail = 0

    def check(cond: bool, name: str, info: str = "") -> None:
        nonlocal ok, fail
        ok, fail = (ok + 1, fail) if cond else (ok, fail + 1)
        print(("OK   " if cond else "FEL  ") + name + (f"  ({info})" if info else ""), flush=True)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])
        for w, h in ((1280, 800), (1440, 900), (1920, 1080)):
            ctx = b.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            page.goto(URL, wait_until="domcontentloaded")
            page.evaluate("() => localStorage.setItem('stv.test.noauto','1')")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_function("() => window.STV && window.STV40", timeout=30000)
            page.wait_for_timeout(6000)
            m = page.evaluate(MEASURE)
            cells = m["cells"]
            clipped = [c["id"] for c in cells if c["sw"] > c["cw"] + 1 or any(k[0] > k[1] + 1 for k in c["kids"])]
            check(not clipped, f"{w}px: ingen cell klipps", ",".join(clipped))
            srt = sorted(cells, key=lambda c: c["l"])
            over = [f"{a['id']}/{b2['id']}" for a, b2 in zip(srt, srt[1:]) if a["r"] > b2["l"] + 0.5]
            check(not over, f"{w}px: inga celler överlappar", ",".join(over))
            check(m["barOverflow"] <= 1 and all(c["r"] <= m["barR"] + 0.5 for c in cells), f"{w}px: listen ryms", f"overflow {m['barOverflow']}, dolda {m['hidden']}")
            check(all(c["t"] >= m["barT"] - 0.5 and c["bt"] <= m["barB"] + 0.5 for c in cells), f"{w}px: cellerna ryms i höjd")
            two = [c["id"] for c in cells if c["id"] != "st-hint" and (c["rows"] != 2 or not c["stacked"])]
            check(not two, f"{w}px: etikettrad + värderad i varje cell", ",".join(two))
            check(all(c["title"] for c in cells if c["id"] != "st-hint"), f"{w}px: full text i title")
            print(f"     {w}px: {len(cells)} celler synliga, dolda: {', '.join(m['hidden']) or 'inga'}")
            if SHOT and w == 1440:
                page.screenshot(path=SHOT, clip={"x": 0, "y": h - 140, "width": w, "height": 140})
            ctx.close()
        b.close()
    print(f"RESULTAT: {ok} kontroller OK, {fail} fel")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
