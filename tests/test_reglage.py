"""REGLAGE: on-screen control panel covering every keyboard function."""

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")


class _Buttons(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_reglage = 0
        self.depth = 0
        self.buttons = []  # (act, aria-pressed present)
        self.kbd = []
        self._in_kbd = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id") == "reglage":
            self.in_reglage = 1
            self.depth = 0
        if self.in_reglage and tag == "div":
            self.depth += 1
        if self.in_reglage and tag == "button" and "data-act" in a:
            self.buttons.append((a["data-act"], "aria-pressed" in a))
        if self.in_reglage and tag == "kbd":
            self._in_kbd = True

    def handle_endtag(self, tag):
        if self.in_reglage and tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.in_reglage = 0
        if tag == "kbd":
            self._in_kbd = False

    def handle_data(self, data):
        if self._in_kbd:
            self.kbd.append(data.strip())


def _parsed():
    p = _Buttons()
    p.feed(HTML)
    return p


def _registry(name):
    m = re.search(r"const " + name + r" = \{(.*?)\n  \};", JS, re.S)
    assert m, name
    return m.group(1)


def test_toggle_button_sits_next_to_view_switch():
    tools = HTML[HTML.index('class="hud-tools"'):HTML.index('class="clock"')]
    assert 'id="view-switch"' in tools
    assert 'id="reglage-btn"' in tools
    assert ">REGLAGE</button>" in tools
    assert 'aria-controls="reglage"' in tools
    assert tools.index('id="reglage-btn"') < tools.index('id="help-btn"')


def test_every_button_maps_to_a_registered_action_and_back():
    acts = {a for a, _ in _parsed().buttons}
    registered = set(re.findall(r'^\s+"([a-z0-9-]+)": \(\) =>', _registry("ACTIONS"), re.M))
    assert acts, "no buttons parsed"
    assert acts <= registered, acts - registered
    # v0.6.0: SENSORER moved out of REGLAGE; it stays on the top bar (#sensors-btn) and key N.
    assert "sensors" not in acts
    assert 'id="sensors-btn"' in HTML
    assert registered - {"sensors"} <= acts, registered - acts  # every action has a button


def test_keyboard_uses_the_same_registry():
    registered = set(re.findall(r'^\s+"([a-z0-9-]+)": \(\) =>', _registry("ACTIONS"), re.M))
    for name in ("KEYMAP", "PB_KEYMAP"):
        targets = set(re.findall(r':\s*"([a-z0-9-]+)"', _registry(name)))
        assert targets <= registered, (name, targets - registered)
    assert "runAction(id)" in JS
    # Both the keydown handler and the panel click go through runAction.
    assert JS.count("runAction(") >= 3


def test_panel_covers_every_key_from_help_modal():
    hints = set(_parsed().kbd)
    required = {
        "1", "2", "3", "4", "5", "+", "-", "H", "V", "Q", "F", "X", "R", "G", "L", "P", "K", "Shift+K",
        "Y", "Mellanslag", "M", ",", ".", "[", "]", "Home", "End", "Tab", "Shift+Tab", "Enter", "Esc",
        "E", "Shift+E", "T", "I", "?", "B", "W / Pil upp", "S / Pil ner", "D / Pil höger", "A / Pil vänster",
    }
    assert required <= hints, required - hints
    assert "<td>B</td>" in HTML and "REGLAGE" in HTML[HTML.index('id="help"'):]


def test_toggle_buttons_expose_pressed_state():
    pressed = {a for a, p in _parsed().buttons if p}
    for act in ("view-c2", "view-alt", "view-split", "zoom-3", "layer-aircraft", "layer-vessels", "layer-hex",
                "layer-rings", "layer-grid", "layer-alerts", "layer-spoof", "layer-heat", "pb-toggle", "pb-play",
                "trend", "help"):
        assert act in pressed, act
        assert f'case "{act}"' in JS or act.startswith("zoom-"), act


def test_open_state_and_position_are_remembered():
    assert '"stv.reglage.open"' in JS
    assert '"stv.reglage.pos"' in JS
    assert "clampControls" in JS and "setPointerCapture" in JS
    assert '"b": "controls"' in JS
    # G stays the grid layer.
    assert '"g": "layer-grid"' in JS


def test_panel_text_is_covered_by_the_bundled_font():
    tt = pytest.importorskip("fontTools.ttLib")
    cmap = tt.TTFont(str(STATIC / "fonts" / "IBMPlexMono-Regular.woff")).getBestCmap()
    start = HTML.index('id="reglage"')
    panel = HTML[start:HTML.index('id="trend-panel"')]
    text = re.sub(r"<[^>]+>", " ", panel)
    missing = {ch for ch in text if not ch.isspace() and ord(ch) not in cmap}
    assert not missing, missing


def test_keys_are_unique_and_wasd_pans():
    """Each key maps to one action; W A S D pan like the arrow keys (v0.3.1: A moved from aircraft to pan-left)."""
    body = _registry("KEYMAP")
    keys = re.findall(r'"([^"]+)":\s*"[a-z0-9-]+"', body)
    assert len(keys) == len(set(keys)), [k for k in keys if keys.count(k) > 1]
    km = dict(re.findall(r'"([^"]+)":\s*"([a-z0-9-]+)"', body))
    assert (km["w"], km["a"], km["s"], km["d"]) == ("pan-up", "pan-left", "pan-down", "pan-right")
    assert km["q"] == "layer-aircraft"
    # Shift variants resolved in keyAction must not collide with plain keys
    shifted = re.findall(r'if \(k === "([a-z])" && e\.shiftKey\) return "([a-z0-9-]+)"', JS)
    assert dict(shifted)["h"] == "home-set"
    pb = dict(re.findall(r'"([^"]+)":\s*"([a-z0-9-]+)"', _registry("PB_KEYMAP")))
    assert not (set(pb) & {"q", "a", "w", "s", "d"})
    assert "<td>Pilar / W A S D</td>" in HTML and "<td>Q</td><td>Lager: luftfartyg" in HTML
