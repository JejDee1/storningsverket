"""Headless UI regression for Störningsverket (v0.3.3).

Opens the dashboard in all three views (C2, RUTNÄT, DELAD) and
  * clicks every REGLAGE button (data-act), and
  * presses every keyboard shortcut,
asserting no JavaScript errors and the expected state after each action
(view, layer on/off, zoom, pan, dialogs, help, trend, playback, owner filter,
ring centre, exports downloaded) and, in DELAD, that both maps share centre and ground
scale after every action. Then the SENSORER part: one row to start with, LÄGG TILL SENSOR
(button and Alt+N), save, TA BORT with confirmation, the map menu (right-click and M) with
its sensor list and NY SENSOR HÄR, markers and hover cards in all views, and the end-to-end
sensor simulation (scripts/sim_sensors.py: BEAST, SBS, JSON, AIS NMEA TCP/UDP with fault
cases) checked against the app. The app's own sensor list is restored afterwards.
Prints one line per check and a summary; exit code 1 on any failure.

    STV_SIM=0 skips the simulator (e.g. when the ports are taken).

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
    selected: st.selectedId, helpVis: vis('help'), ctx: vis('ctx-menu'), ctl: document.getElementById('reglage') ? !document.getElementById('reglage').classList.contains('hidden') : null,
    dlg: Object.fromEntries(['debug-dlg', 'osint-dlg', 'cases-dlg', 'qual-dlg', 'rep-dlg', 'wiz-dlg', 'sn-dlg', 'set-dlg'].map((i) => [i, vis(i)])),
    atc: !!(window.STV40 && STV40.atcOn && STV40.atcOn()),
    pressed: Object.fromEntries([...document.querySelectorAll('#reglage [data-act^="feed-"], #reglage [data-act="sound"], #reglage [data-act="layer-pairwise"]')].map((b) => [b.dataset.act, b.getAttribute('aria-pressed')])) };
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
        ("m", "map-menu"), ("y", "pb-toggle"),
        # v0.4.0
        ("n", "sensors"), ("u", "debug"), ("z", "atc"), ("å", "osint"), ("ä", "layer-pairwise"), ("ö", "sound"),
        ("Shift+R", "report-archive"), ("Shift+C", "cases"), ("Shift+L", "quality"), ("Shift+G", "wizard"),
        ("Shift+Escape", "close-cards")]
DIALOG_OF = {"debug": "debug-dlg", "osint": "osint-dlg", "cases": "cases-dlg", "quality": "qual-dlg",
             "report-archive": "rep-dlg", "wizard": "wiz-dlg"}
PRESSED_TOGGLES = {"sound", "layer-pairwise"}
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
    if act == "settings":
        return b["setDlg"], d
    if act == "sensors":
        return b["dlg"]["sn-dlg"], d
    if act == "pb-toggle":
        return b["pb"] != a["pb"], d
    if act == "pb-play":
        return b["playing"] != a["playing"], d
    if act == "pb-speed":
        return b["speed"] != a["speed"], d
    if act in ("pb-back1", "pb-back10", "pb-first"):
        return b["idx"] <= a["idx"] or (a["playing"] and b["idx"] <= a["idx"] + 1), d  # playback may tick meanwhile
    if act in ("pb-fwd1", "pb-fwd10", "pb-last"):
        return b["idx"] >= a["idx"], d
    if act == "map-menu":
        return b["ctx"], d
    if act == "alert-detail":
        return True, d
    if act == "alert-close":
        return not b["help"] and not b["homeDlg"] and not b["setDlg"], d
    if act in DIALOG_OF:
        return b["dlg"][DIALOG_OF[act]] and not a["dlg"][DIALOG_OF[act]], d
    if act == "sensors":
        return b["dlg"]["sn-dlg"], d
    if act == "settings":
        return b["dlg"]["set-dlg"], d
    if act == "atc":
        return a["atc"] != b["atc"], d
    if act in PRESSED_TOGGLES or act.startswith("feed-"):
        return a["pressed"].get(act) != b["pressed"].get(act) and b["pressed"].get(act) in ("true", "false"), d
    return True, d  # alert-next/prev, ingest, heat-recompute, home-reset: no error is the check


async def undo(pg, act: str, s: dict) -> None:
    """Put the UI back after an action so the next check starts clean."""
    if act in ("help",) and s["help"]:
        await pg.keyboard.press("Escape")
    elif act == "home-set":
        await pg.keyboard.press("Escape")
    elif act in ("settings", "sensors"):
        await pg.keyboard.press("Escape")
    elif act == "map-menu":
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
    elif act in DIALOG_OF and s["dlg"].get(DIALOG_OF[act]):
        # close with the dialog's own ✕ (every window has one)
        sel = f'#{DIALOG_OF[act]} button.dlg-x'
        await pg.click(sel, timeout=4000)
        await pg.wait_for_timeout(200)
        vis = await pg.evaluate(f"(() => {{ const e = document.getElementById({json.dumps(DIALOG_OF[act])}); return !!e && !e.classList.contains('hidden'); }})()")
        if vis:
            raise RuntimeError(f"✕ stängde inte {DIALOG_OF[act]}")
    elif act in PRESSED_TOGGLES or act.startswith("feed-") or act == "atc":
        await pg.evaluate(f"STV.runAction({json.dumps(act)})")
        await pg.wait_for_timeout(450)
    await pg.wait_for_timeout(250)


async def press_key(pg, key: str) -> None:
    """Playwright cannot press keys missing on a US layout (å ä ö): dispatch them like a Swedish keyboard."""
    if key in ("å", "ä", "ö"):
        await pg.evaluate(
            "(k) => document.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}))", key
        )
    else:
        await pg.keyboard.press(key)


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
        await pg.evaluate("localStorage.clear(); localStorage.setItem('stv.test.noauto', '1')")
        await pg.reload(wait_until="networkidle")
        await pg.wait_for_timeout(7000)
        run.check(not errs, "laddning JS-fel", "; ".join(errs))
        acts = await pg.evaluate("[...document.querySelectorAll('#reglage [data-act]')].map(b => b.dataset.act)")
        pb_acts = [x for x in acts if x.startswith("pb-") and x != "pb-toggle"]
        plain = [x for x in acts if x not in pb_acts and x not in ("controls", "home-reset", "pb-toggle")]
        for view in (() if os.environ.get("STV_ONLY_SENSORS") else ("c2", "alt", "split")):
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
            await pg.click("#st-upd")  # focus the page (a passive status-bar cell), no map click
            for key, act in KEYS:
                if act == "controls":
                    await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: press_key(pg, key))
                    await pg.keyboard.press("b")
                    await pg.wait_for_timeout(300)
                    continue
                if act == "pb-toggle":
                    await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: press_key(pg, key))
                    await pg.wait_for_timeout(2000)
                    if await pg.evaluate("STV.state.playback.frames.length > 1"):
                        for k2, a2 in PB_KEYS:
                            await do(pg, run, errs, view, f"tangent {k2!r}", a2, lambda k2=k2: pg.keyboard.press(k2))
                        if await pg.evaluate("STV.state.playback.playing"):
                            await pg.keyboard.press(" ")
                    await pg.keyboard.press("y")
                    await pg.wait_for_timeout(600)
                    continue
                await do(pg, run, errs, view, f"tangent {key}", act, lambda key=key: press_key(pg, key))
            run.check(not await pg.evaluate("STV.state.playback.active"), f"{view} uppspelning av efteråt")
        await sensor_section(pg, run, errs)
        await br.close()
    print(f"\nRESULTAT: {run.ok} kontroller OK, {len(run.fail)} fel")
    for f in run.fail:
        print(" -", f[:400])
    return 1 if run.fail else 0


def _load_sim():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("sim_sensors", Path(__file__).with_name("sim_sensors.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def _api(pg, path: str, body=None):
    if body is None:
        return await pg.evaluate(f"fetch({json.dumps(path)}).then(r => r.json())")
    return await pg.evaluate(f"fetch({json.dumps(path)}, {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: {json.dumps(json.dumps(body))}}}).then(r => r.json())")


async def sensor_section(pg, run: Run, errs: list) -> None:
    """SENSORER: rows, add/remove, map menu, markers, hover, plus the simulator end to end."""
    sim_mod = _load_sim()
    sim = None
    if os.environ.get("STV_SIM", "1") != "0":
        try:
            sim = sim_mod.Simulator(drop_at=45, drop_len=15, quiet=True)
            sim.start()
        except OSError as exc:
            print("simulator: portarna upptagna, använder en redan körande simulator:", exc)
            sim = None
    saved = (await _api(pg, "/api/settings")).get("sensor_config") or []
    try:
        n0 = len(errs)
        await pg.evaluate("STV.setView('c2')")
        assert (await _api(pg, "/api/settings/sensors", {"sensors": []}))["ok"]
        await pg.click("#st-upd")
        await pg.keyboard.press("n")
        await pg.wait_for_timeout(900)
        run.check(await pg.locator(".sn-row").count() == 1, "sensorer: en rad från början", str(await pg.locator(".sn-row").count()))
        run.check(await pg.locator(".sn-row [data-rx=kind]").first.input_value() == "av", "sensorer: första raden är AV")
        await pg.click("#sn-add")
        await pg.wait_for_timeout(200)
        run.check(await pg.locator(".sn-row").count() == 2, "sensorer: LÄGG TILL SENSOR ger rad 2")
        await pg.keyboard.press("Alt+n")
        await pg.wait_for_timeout(200)
        run.check(await pg.locator(".sn-row").count() == 3, "sensorer: Alt+N ger rad 3")
        focused = await pg.evaluate("document.activeElement && document.activeElement.dataset.rx")
        run.check(focused == "name", "sensorer: ny rad får fokus i NAMN", str(focused))
        P = sim_mod.PORTS
        rows = [("REG BEAST", "beast", P["beast1"], ("Göteborg", "57.708", "11.974")), ("REG SBS", "sbs", P["sbs"], None),
                ("REG AIS UDP", "nmea-udp", P["nmea_udp"], ("Marstrand", "57.887", "11.585"))]
        for i, (nm, kind, port, place) in enumerate(rows):
            sec = pg.locator(".sn-row").nth(i)
            await sec.locator("[data-rx=name]").fill(nm)
            await sec.locator("[data-rx=kind]").select_option(kind)
            await sec.locator("[data-rx=port]").fill(str(port))
            if place:
                await sec.locator("[data-rx=position]").select_option("egen")
                await sec.locator("[data-rx=place_name]").fill(place[0])
                await sec.locator("[data-rx=lat]").fill(place[1])
                await sec.locator("[data-rx=lon]").fill(place[2])
        await pg.locator(".sn-row").nth(2).locator("[data-rx=name]").press("Enter")
        await pg.wait_for_timeout(1500)
        cfg = (await _api(pg, "/api/settings"))["sensor_config"]
        run.check([x["name"] for x in cfg] == ["REG BEAST", "REG SBS", "REG AIS UDP"], "sensorer: Enter sparar tre", json.dumps(cfg, ensure_ascii=False)[:300])
        run.check(cfg and cfg[0]["position"] == "egen" and abs(cfg[0]["lat"] - 57.708) < 1e-6 and cfg[1]["position"] == "hem", "sensorer: sensorplats per rad")
        if sim is not None:
            await pg.wait_for_timeout(9000)
            states = await pg.eval_on_selector_all(".sn-row [data-rxstate]", "els => els.map(e => e.textContent)")
            run.check(all(t.startswith("LEVERERAR") for t in states), "sensorer: alla tre LEVERERAR (simulator)", str(states))
            stx = " ".join((await pg.inner_text("#st-rx")).split())
            run.check(stx.startswith("SENSORER 3/3"), "statusrad SENSOR sammanfattar", stx)
            title = await pg.get_attribute("#st-rx", "title")
            run.check(all(n in title for n in ("REG BEAST", "REG SBS", "REG AIS UDP")), "statusrad SENSOR: muspekaren listar varje sensor", title[:200])
        # TA BORT: cancel, then confirm
        sec = pg.locator(".sn-row").nth(1)
        await sec.locator("[data-ract=remove]").click()
        run.check(await sec.locator(".sn-confirm").is_visible(), "sensorer: TA BORT frågar först")
        await pg.keyboard.press("Escape")
        run.check(await pg.locator(".sn-row").count() == 3 and await pg.evaluate("(() => { const e = document.getElementById('sn-dlg'); return !!e && !e.classList.contains('hidden'); })()"), "sensorer: Esc avbryter borttagning (dialogen öppen)")
        await sec.locator("[data-ract=remove]").click()
        await sec.locator("[data-ract=remove-yes]").click()
        await pg.wait_for_timeout(1200)
        cfg = (await _api(pg, "/api/settings"))["sensor_config"]
        run.check(await pg.locator(".sn-row").count() == 2 and [x["name"] for x in cfg] == ["REG BEAST", "REG AIS UDP"], "sensorer: JA, TA BORT tar bort och sparar", str([x["name"] for x in cfg]))
        await pg.keyboard.press("Escape")
        await pg.wait_for_timeout(300)
        # map menu: right-click -> list of sensors + NY SENSOR HÄR
        r = await pg.evaluate("(() => { const r = STV.map.getContainer().getBoundingClientRect(); return [r.left + r.width * 0.4, r.top + r.height * 0.4]; })()")
        await pg.mouse.click(r[0], r[1], button="right")
        await pg.wait_for_timeout(300)
        await pg.click("#ctx-sensor-btn")
        await pg.wait_for_timeout(300)
        items = await pg.eval_on_selector_all("#ctx-sub button", "els => els.map(e => e.textContent)")
        run.check(len(items) == 3 and "REG BEAST" in items[0] and "NY SENSOR HÄR" in items[-1], "högerklick: undermeny med alla sensorer + NY SENSOR HÄR", str(items))
        want = await pg.evaluate("(() => { const t = document.getElementById('ctx-coord').textContent; return t; })()")
        await pg.locator("#ctx-sub button").nth(1).click()
        await pg.wait_for_timeout(1200)
        cfg = (await _api(pg, "/api/settings"))["sensor_config"]
        run.check(cfg[1]["position"] == "egen" and f"{cfg[1]['lat']:.5f}" in want, "högerklick: sensorplats flyttad direkt", f"{want} -> {cfg[1].get('lat')}")
        # keyboard: M -> arrows -> ArrowRight -> Enter on NY SENSOR HÄR
        await pg.click("#st-upd")
        await pg.keyboard.press("m")
        await pg.wait_for_timeout(300)
        await pg.keyboard.press("ArrowDown")
        run.check(await pg.evaluate("document.activeElement.id") == "ctx-sensor-btn", "tangent M: pil ned till ANGE SENSORPLATS HÄR")
        await pg.keyboard.press("ArrowRight")
        await pg.wait_for_timeout(200)
        run.check(await pg.evaluate("document.activeElement.dataset.ctxSid") == cfg[0]["id"], "tangent M: pil höger öppnar listan")
        await pg.keyboard.press("End")
        await pg.keyboard.press("Enter")
        await pg.wait_for_timeout(1200)
        rows_now = await pg.locator(".sn-row").count()
        last = pg.locator(".sn-row").nth(rows_now - 1)
        run.check(await pg.evaluate("(() => { const e = document.getElementById('sn-dlg'); return !!e && !e.classList.contains('hidden'); })()") and rows_now == 3 and await last.locator("[data-rx=position]").input_value() == "egen",
                  "NY SENSOR HÄR: ny rad med platsen ifylld", f"rader={rows_now}")
        run.check(await pg.evaluate("document.activeElement.dataset.rx") == "kind", "NY SENSOR HÄR: fokus på TYP")
        await pg.keyboard.press("Escape")
        await pg.wait_for_timeout(300)
        # markers + hover cards in every view
        for view in ("c2", "alt", "split"):
            await pg.evaluate(f"STV.setView({json.dumps(view)})")
            await pg.wait_for_timeout(1500)
            n_on = await pg.evaluate("STV.state.sensors.length")
            if view in ("c2", "split"):
                n = await pg.evaluate("STV.map.getSource('sensors')._data.features.length")
                run.check(n == n_on == 2, f"{view}: sensormarkörer i C2", f"{n}/{n_on}")
            if view in ("alt", "split"):
                n = await pg.evaluate("document.querySelectorAll('#alt-map .sensor-icon').length")
                run.check(n == n_on, f"{view}: sensormarkörer i RUTNÄT", f"{n}/{n_on}")
            html = await pg.evaluate("STV.hoverHtml({kind: 'sn'}, STV.state.sensors[0])")
            run.check("REG BEAST" in html and "ADS-B BEAST" in html, f"{view}: hovringskort för sensor")
            b = await pg.evaluate(SNAP)
            if view == "split":
                run.check(abs(b["alt"][0] - b["center"][0]) < 0.01 and abs(b["scale"] - 1) < 0.02, "split: DELAD-synk med sensorer", str(b["scale"]))
        await pg.evaluate("STV.setView('c2')")
        run.check(len(errs) == n0, "sensorer: inga JS-fel", "; ".join(map(str, errs[n0:]))[:400])
        # the end-to-end simulation (all wire formats + fault cases)
        if os.environ.get("STV_SIM", "1") != "0":
            base = URL.rstrip("/") + "/"
            assert (await _api(pg, "/api/settings/sensors", {"sensors": sim_mod.sensors_for_app()}))["ok"]
            await pg.wait_for_timeout(75000)
            snap = await asyncio.to_thread(sim_mod.snapshot, base)
            for name, ok, det in sim_mod.evaluate(snap):
                run.check(ok, "simulering: " + name, det)
            if sim is not None:
                st = {x["id"]: x for x in (await _api(pg, "/api/status"))["receivers"]["sensors"]}
                run.check(sim.servers["beast2"].n_accepts >= 2 and st["sim-beast-thn"]["receiving"], "simulering: återansluter efter avbrott",
                          f"{sim.servers['beast2'].n_accepts} anslutningar")
            await pg.evaluate("STV.map.jumpTo({center: [12.1, 57.9], zoom: 7.2})")
            await pg.wait_for_timeout(2500)
            hov = await pg.evaluate("(() => { const a = STV.state.aircraft.find(x => String(x.source).includes('@sim-beast-gbg')); return a ? STV.hoverHtml({kind: 'ac'}, a) : ''; })()")
            run.check("SIM Göteborg BEAST" in hov, "simulering: hovringskortet visar sensorn som källa", hov[-200:])
            run.check(len(errs) == n0, "simulering: inga JS-fel", "; ".join(map(str, errs[n0:]))[:400])
    finally:
        await _api(pg, "/api/settings/sensors", {"sensors": saved})
        if sim is not None:
            sim.stop()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
