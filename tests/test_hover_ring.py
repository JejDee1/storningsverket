"""Hover/tap card, ring centre HEM/KARTA, vessels in RUTNÄT and region zoom (static checks)."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
ALT = (STATIC / "alt-view.js").read_text(encoding="utf-8")


def _help_rows():
    help_html = HTML.split('id="help"', 1)[1]
    return re.findall(r"<td>(?:<span class=\"k\">)?([^<]+)", help_html)


def test_ring_mode_key_button_status_and_storage():
    assert '"c": "ring-mode"' in JS
    assert 'data-act="ring-mode"' in HTML and "RINGCENTRUM: PEJLPLATS" in HTML
    assert 'id="st-ring"' in HTML
    assert 'RING_KEY = "stv.ring.mode"' in JS
    assert "localStorage.setItem(RING_KEY" in JS
    # default HEM unless explicitly stored as map
    assert '=== "map" ? "map" : "home"' in JS
    assert re.search(r">C</td>", HTML)


def test_rings_sweep_and_cursor_use_ring_centre():
    assert "ringCenter()" in JS.split("function updateRings", 1)[1][:600]
    assert "state.ringMode" in JS.split("function drawSweep", 1)[1][:1200]  # sweep origin
    assert JS.count("ringCenter()") >= 2  # rings + cursor BRG/RNG
    assert "ringTick()" in JS


def test_region_and_500_km_presets():
    assert '"6": "zoom-6"' in JS and '"7": "zoom-region"' in JS
    assert 'data-act="zoom-6"' in HTML and 'data-act="zoom-region"' in HTML
    assert "500" in JS.split("PRESETS", 1)[1][:80]
    assert ">7</td>" in HTML


def test_hover_card_in_c2_painted_on_tick_and_tappable():
    assert 'id="hover-card"' in HTML
    assert "function hoverHtml" in JS and "function paintHover" in JS
    tick = JS.split("function tick", 1)[1][:2500]
    assert "paintHover()" in tick, "hover card must be painted on the shared tick"
    assert 'map.on("click"' in JS and "pinned: true" in JS
    for layer in ('"ac-deg"', '"ac-dot"', '"vs-dot"'):
        assert layer in JS.split("HOVER_LAYERS", 1)[1][:80]
    # Swedish labels for both kinds
    for label in ("REG", "ANROP", "OPERATÖR", "HÖJD", "FART", "KURS", "SQUAWK", "NIC/NACP", "KÄLLA", "MMSI", "FLAGGA", "IMO", "DESTINATION"):
        assert f'row("{label}"' in JS, label
    assert "hoverHtml" in JS.split("window.STV =", 1)[1][:400]


def test_grid_view_shows_vessels_and_uses_same_card():
    assert 'id="alt-lVs"' in HTML
    assert "function renderVessels" in ALT
    assert "stv.hoverHtml" in ALT
    assert "bindTooltip" in ALT and "bindPopup" in ALT  # hover + tap
    assert 'pane: "stv-vessels"' in ALT  # above the grid rectangles, else the grid swallows hover


def test_aircraft_icons_rotate_and_keep_alert_colours():
    assert "icon-rotate" in JS and '"track"' in JS
    assert "function addAircraftIcons" in JS
    assert "#ff7a18" in JS.lower()  # degraded outline colour


def test_degraded_aircraft_layer_has_valid_zoom_expression():
    # MapLibre rejects ["*", k, ["interpolate", ..., ["zoom"], ...]]: the ac-deg layer was never added,
    # so GNSS-degraded aircraft were invisible in C2 (found live before v0.3.0).
    assert not re.search(r'\["\*",[^\]]*AC_ICON_SIZE', JS)
    # v0.3.1: vector icons pre-rendered per zoom bucket; zoom only in a top-level step
    assert '"icon-image": ["step", ["zoom"]' in JS and '"icon-size": 1,' in JS
