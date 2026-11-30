"""Headless UI regression for Störningsverket (v0.3.2).

Opens the dashboard in all three views (C2, RUTNÄT, DELAD) and
  * clicks every REGLAGE button (data-act), and
  * presses every keyboard shortcut,
asserting no JavaScript errors and the expected state after each action
(view, layer on/off, zoom, pan, dialogs, help, trend, playback, owner filter,
ring centre, exports downloaded) and, in DELAD, that both maps share centre and ground
scale after every action. Prints one line per check and a summary;
exit code 1 on any failure.

    STV_URL=http://127.0.0.1:8766/ python scripts/regression_ui.py
Needs Playwright with a Chromium/Chrome (STV_CHROME=/usr/bin/google-chrome).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

from playwright.async_api import async_playwright

URL = os.environ.get("STV_URL", "http://127.0.0.1:8766/")
VERBOSE = bool(os.environ.get("STV_VERBOSE"))
CHROME = os.environ.get("STV_CHROME", "/usr/bin/google-chrome")

SNAP = """() => {
  const S = window.STV, st = S.state, m = S.map, alt = window.STVAlt && STVAlt.getMap();
  const vis = (id) => { const e = document.getElementById(id); return !!e && !e.classList.contains('hidden') && getComputedStyle(e).display !== 'none'; };
  const c = m.getCenter(), ac = alt ? alt.getCenter() : null;
  let scale = null;
  if (alt && st.view === 'split') {
    const r = m.getContainer().getBoundingClientRect();
    const a1 = m.unproject([r.width / 2 - 50, r.height / 2]), a2 = m.unproject([r.width / 2 + 50, r.height / 2]);
    const s1 = alt.getSize(), b1 = alt.containerPointToLatLng([s1.x / 2 - 50, s1.y / 2]), b2 = alt.containerPointToLatLng([s1.x / 2 + 50, s1.y / 2]);
    const mC2 = a1.distanceTo(a2), mAlt = alt.distance(b1, b2);
    scale = +(mAlt / mC2).toFixed(4);
  }
  return { view: st.view, scale, layers: JSON.stringify(st.layers), zoom: +m.getZoom().toFixed(3), center: [+c.lng.toFixed(4), +c.lat.toFixed(4)],
    alt: ac ? [+ac.lng.toFixed(4), +ac.lat.toFixed(4), alt.getZoom()] : null,
    help: !!st.help, controls: !!st.controls, trend: !!st.trend, pb: !!st.playback.active, playing: !!st.playback.playing,
    speed: st.playback.speed, idx: st.playback.idx, nframes: st.playback.frames.length,
    homeDlg: !!st.homeDlg, setDlg: !!st.setDlg, owner: st.ownerFilter, ring: st.ringMode, zoomKm: String(st.zoomKm),
    selected: st.selectedId, helpVis: vis('help'), ctl: document.getElementById('reglage') ? !document.getElementById('reglage').classList.contains('hidden') : null };
}"""

LAYER_OF = {"layer-aircraft": "aircraft", "layer-vessels": "vessels", "layer-hex": "hex", "layer-rings": "rings",
            "layer-grid": "grid", "layer-alerts": "alerts", "layer-spoof": "spoof", "layer-heat": "heat"}
KEYS = [("1", "zoom-1"), ("2", "zoom-2"), ("3", "zoom-3"), ("4", "zoom-4"), ("5", "zoom-5"), ("6", "zoom-6"), ("7", "zoom-region"),
        ("c", "ring-mode"), ("+", "zoom-in"), ("-", "zoom-out"), ("h", "home"),
        ("ArrowLeft", "pan-left"), ("a", "pan-left"), ("ArrowRight", "pan-right"), ("d", "pan-right"),
        ("ArrowUp", "pan-up"), ("w", "pan-up"), ("ArrowDown", "pan-down"), ("s", "pan-down"),
        ("q", "layer-aircraft"), ("f", "layer-vessels"), ("x", "layer-hex"), ("r", "layer-rings"), ("g", "layer-grid"),
        ("l", "layer-alerts"), ("p", "layer-spoof"), ("k", "layer-heat"), ("Shift+K", "heat-recompute"), ("j", "owner-filter"),
        ("Tab", "alert-next"), ("Shift+Tab", "alert-prev"), ("Enter", "alert-detail"), ("Escape", "alert-close"),
        ("t", "trend"), ("e", "export-geojson"), ("Shift+E", "export-kml"), ("i", "ingest"),
        ("Shift+H", "home-set"), ("o", "settings"), ("?", "help"), ("b", "controls"), ("v", "view-cycle"),
        ("y", "pb-toggle")]
PB_KEYS = [(" ", "pb-play"), ("m", "pb-speed"), (",", "pb-back1"), (".", "pb-fwd1"), ("[", "pb-back10"), ("]", "pb-fwd10"),
           ("Home", "pb-first"), ("End", "pb-last")]
# buttons that are legitimately greyed out in some states (nothing selected yet, etc.)
DISABLED_OK: set[str] = set()
VIEW_NEXT = {"c2": "alt", "alt": "split", "split": "c2"}


class Run:
    def __init__(self):
        self.ok = 0
        self.fail: list[str] = []

    def check(self, cond: bool, label: str, detail: str = "") -> None:
        if cond:
            self.ok += 1
        else:
            self.fail.append(f"{label}: {detail}")
            print("FAIL", label, detail)


def expect(act: str, a: dict, b: dict) -> tuple[bool, str]:
    """Is the state change from a to b what action `act` should do?"""
    d = f"före={json.dumps(a, ensure_ascii=False)} efter={json.dumps(b, ensure_ascii=False)}"
    if act.startswith("view-") and act != "view-cycle":
        return b["view"] == act[5:], d
    if act == "view-cycle":
        return b["view"] == VIEW_NEXT[a["view"]], d
    if act in LAYER_OF:
        la, lb = json.loads(a["layers"]), json.loads(b["layers"])
        k = LAYER_OF[act]
        return la[k] != lb[k], d
    if act.startswith("zoom-") and act[5:].isdigit():
        return b["zoomKm"] == {"1": "5", "2": "20", "3": "50", "4": "100", "5": "200", "6": "500"}[act[5:]], d
    if act == "zoom-region":
        return b["zoomKm"] == "region", d
    if act == "zoom-in":
        return b["zoom"] > a["zoom"], d
    if act == "zoom-out":
        return b["zoom"] < a["zoom"], d
    if act.startswith("pan-"):
        moved = b["center"] != a["center"]
        if b["view"] != "c2" and a["alt"] and b["alt"]:
            moved = moved and b["alt"][:2] != a["alt"][:2]  # the visible Leaflet map moves too
        return moved, d
    if act == "home":
        return True, d
    if act == "ring-mode":
        return a["ring"] != b["ring"], d
    if act == "owner-filter":
        return a["owner"] != b["owner"], d
    if act == "help":
        return b["help"] != a["help"] and b["helpVis"] == b["help"], d
    if act == "controls":
        return b["controls"] != a["controls"], d
    if act == "trend":
        return b["trend"] != a["trend"], d
    if act == "home-set":
        return b["homeDlg"], d
    if act in ("settings", "sensors"):
        return b["setDlg"], d
    if act == "pb-toggle":
        return b["pb"] != a["pb"], d
    if act == "pb-play":
        return b["playing"] != a["playing"], d
    if act == "pb-speed":
        return b["speed"] != a["speed"], d
    if act in ("pb-back1", "pb-back10", "pb-first"):
        return b["idx"] <= a["idx"], d
    if act in ("pb-fwd1", "pb-fwd10", "pb-last"):
        return b["idx"] >= a["idx"], d
    if act == "alert-detail":
        return True, d
    if act == "alert-close":
        return not b["help"] and not b["homeDlg"] and not b["setDlg"], d
    return True, d  # alert-next/prev, ingest, heat-recompute, home-reset: no error is the check


async def undo(pg, act: str, s: dict) -> None:
    """Put the UI back after an action so the next check starts clean."""
    if act in ("help",) and s["help"]:
        await pg.keyboard.press("Escape")
    elif act == "home-set":
        await pg.keyboard.press("Escape")
    elif act in ("settings", "sensors"):
        await pg.keyboard.press("Escape")
    elif act in LAYER_OF or act == "trend":
        await pg.evaluate(f"STV.runAction({json.dumps(act)})")
    elif act in ("zoom-4", "zoom-5", "zoom-6", "zoom-region", "zoom-out"):
        # wide views draw the whole region; with software GL every later frame gets slow
        await pg.evaluate("STV.runAction('zoom-3')")
        await pg.wait_for_timeout(700)
    elif act == "ring-mode":
        await pg.evaluate("STV.runAction('ring-mode')")
    elif act == "owner-filter":
        await pg.evaluate("(() => { for (let i = 0; i < 4 && STV.state.ownerFilter !== 'all'; i++) STV.runAction('owner-filter'); })()")
    await pg.wait_for_timeout(250)


async def do(pg, run: Run, errs: list, view: str, how: str, act: str, fire) -> None:
    t0 = time.time()
    a = await pg.evaluate(SNAP)
    n_err = len(errs)
    download = act in ("export-geojson", "export-kml")
    if download:
        async with pg.expect_download(timeout=8000) as dl:
            await fire()
        name = (await dl.value).suggested_filename
        run.check(name.endswith(".kml" if act == "export-kml" else ".geojson"), f"{view} {how} {act}", f"fil={name}")
    else:
        await fire()
    await pg.wait_for_timeout(900 if act.startswith(("zoom", "pan", "view", "home", "pb-toggle")) else 450)
    b = await pg.evaluate(SNAP)
    if not download:
        good, d = expect(act, a, b)
        run.check(good, f"{view} {how} {act}", d)
    run.check(len(errs) == n_err, f"{view} {how} {act} JS-fel", "; ".join(map(str, errs[n_err:])))
    if b["view"] == "split" and b["alt"]:
        await pg.wait_for_timeout(400)
        b = await pg.evaluate(SNAP)
        same_c = abs(b["alt"][0] - b["center"][0]) < 0.01 and abs(b["alt"][1] - b["center"][1]) < 0.01
        same_s = b["scale"] is not None and abs(b["scale"] - 1) < 0.02
        run.check(same_c and same_s, f"{view} {how} {act} DELAD-synk",
                  f"c2={b['center']} rutnät={b['alt'][:2]} skala rutnät/c2={b['scale']} zoom c2={b['zoom']} rutnät={b['alt'][2]}")
    t1 = time.time()
    await undo(pg, act, b)
    if act.startswith("view-"):
        await pg.evaluate(f"STV.setView({json.dumps(view)})")
        await pg.wait_for_timeout(700)
    if VERBOSE:
        print(f".. {view} {how} {act} {t1 - t0:.1f}s + {time.time() - t1:.1f}s", flush=True)


async def main() -> int:
    run = Run()
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path=CHROME, args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"])
        ctx = await br.new_context(viewport={"width": 1600, "height": 900}, accept_downloads=True)
        pg = await ctx.new_page()
        errs: list = []
        pg.on("pageerror", lambda e: errs.append(f"pageerror {e}"))
        pg.on("console", lambda m: errs.append(f"console {m.text}") if m.type == "error" else None)
        await pg.goto(URL, wait_until="networkidle")
        await pg.evaluate("localStorage.clear()")
        await pg.reload(wait_until="networkidle")
        await pg.wait_for_timeout(7000)
        run.check(not errs, "laddning JS-fel", "; ".join(errs))
        acts = await pg.evaluate("[...document.querySelectorAll('#reglage [data-act]')].map(b => b.dataset.act)")
        pb_acts = [x for x in acts if x.startswith("pb-") and x != "pb-toggle"]
        plain = [x for x in acts if x not in pb_acts and x not in ("controls", "home-reset", "pb-toggle")]
        for view in ("c2", "alt", "split"):
            await pg.evaluate(f"STV.setView({json.dumps(view)})")
            await pg.wait_for_timeout(2500)
            run.check((await pg.evaluate("STV.state.view")) == view, f"vy {view}")
            # --- REGLAGE buttons
            await pg.evaluate("STV.setControlsOpen(true)")
            await pg.wait_for_timeout(300)
            for act in plain:
                sel = f'#reglage [data-act="{act}"]'
                if await pg.evaluate(f"document.querySelector({json.dumps(sel)}).disabled"):
                    print("inaktiv knapp:", view, act)
                    run.check(act in DISABLED_OK, f"{view} knapp {act} inaktiv")
                    continue
                await do(pg, run, errs, view, "knapp", act, lambda sel=sel: pg.click(sel, timeout=6000))
                if not await pg.evaluate("STV.state.controls"):
                    await pg.evaluate("STV.setControlsOpen(true)")
            # playback buttons (enabled only with HISTORIK on)
            await pg.click('#reglage [data-act="pb-toggle"]')
            await pg.wait_for_timeout(2500)
            has_frames = await pg.evaluate("STV.state.playback.frames.length > 1")
            run.check(await pg.evaluate("STV.state.playback.active"), f"{view} knapp pb-toggle på")
            if has_frames:
                for act in pb_acts:
                    sel = f'#reglage [data-act="{act}"]'
                    await do(pg, run, errs, view, "knapp", act, lambda sel=sel: pg.click(sel, timeout=6000))
                if await pg.evaluate("STV.state.playback.playing"):
                    await pg.evaluate("STV.runAction('pb-play')")
            await pg.click('#reglage [data-act="pb-toggle"]')
            await pg.wait_for_timeout(800)
            await do(pg, run, errs, view, "knapp", "home-reset", lambda: pg.click('#reglage [data-act="home-reset"]'))
            await do(pg, run, errs, view, "knapp", "controls", lambda: pg.click('#reglage [data-act="controls"]'))
            run.check(not await pg.evaluate("STV.state.controls"), f"{view} REGLAGE stängd")
            # --- keyboard
            await pg.mouse.click(800, 880)  # focus the page (status bar), no map click
            for key, act in KEYS:
                if act == "controls":
                    await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: pg.keyboard.press(key))
                    await pg.keyboard.press("b")
                    await pg.wait_for_timeout(300)
                    continue
                if act == "pb-toggle":
                    await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: pg.keyboard.press(key))
                    await pg.wait_for_timeout(2000)
                    if await pg.evaluate("STV.state.playback.frames.length > 1"):
                        for k2, a2 in PB_KEYS:
                            await do(pg, run, errs, view, f"tangent {k2!r}", a2, lambda k2=k2: pg.keyboard.press(k2))
                        if await pg.evaluate("STV.state.playback.playing"):
                            await pg.keyboard.press(" ")
                    await pg.keyboard.press("y")
                    await pg.wait_for_timeout(600)
                    continue
                await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: pg.keyboard.press(key))
            run.check(not await pg.evaluate("STV.state.playback.active"), f"{view} uppspelning av efteråt")
        await br.close()
    print(f"\nRESULTAT: {run.ok} kontroller OK, {len(run.fail)} fel")
    for f in run.fail:
        print(" -", f[:400])
    return 1 if run.fail else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
