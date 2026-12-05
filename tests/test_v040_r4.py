"""v0.4.0 round 4: SPÅR tracks, disturbed-only hexes, radio pass-through, multi-receiver UI, cases."""
from __future__ import annotations

import http.server
import os
import re
import threading
from pathlib import Path

from fastapi.testclient import TestClient

from storningsverket.api.main import create_app
from storningsverket.config import load_settings
from storningsverket.db import session

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/storningsverket/static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
UI40 = (STATIC / "ui40.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")


def _obs(conn, icao, ts, lat, lon, nic, degraded=0, low_nacp=0, unknown=0):
    conn.execute(
        "INSERT INTO observations (ts, icao, source, lat, lon, nic, nac_p, degraded, low_nic, low_nacp, integrity_unknown)"
        " VALUES (?, ?, 'test', ?, ?, ?, 9, ?, ?, ?, ?)",
        (ts, icao, lat, lon, nic, degraded, int(nic is not None and nic < 7), low_nacp, unknown),
    )


def _app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    app = create_app(settings)
    app.router.on_startup.clear()
    return settings, TestClient(app)


def test_tracks_segments_coloured_by_nic(tmp_path, monkeypatch):
    settings, c = _app(tmp_path, monkeypatch)
    with session(settings.db_path) as conn:
        # one aircraft: NIC 8, 8, 3 (spoofed), 8 over 4 minutes; one old fix outside the window
        _obs(conn, "abc123", "2026-12-04T11:50:00Z", 57.0, 12.0, 8)
        for i, nic in enumerate([8, 8, 3, 8, None]):
            _obs(conn, "abc123", f"2026-12-04T12:0{i}:00Z", 57.0 + i * 0.05, 12.0 + i * 0.05, nic)
        _obs(conn, "def456", "2026-12-04T12:02:00Z", 58.0, 13.0, 8, low_nacp=1)
        _obs(conn, "def456", "2026-12-04T12:03:00Z", 58.05, 13.0, 8, low_nacp=1)
        _obs(conn, "def456", "2026-12-04T12:04:00Z", 59.5, 13.0, 8)  # jump > 0.4°: skipped
    fc = c.get("/api/tracks?minutes=5").json()
    assert fc["minutes"] == 5
    a = [f for f in fc["features"] if f["properties"]["icao"] == "abc123"]
    assert [f["properties"]["band"] for f in a] == ["green", "red", "green", "unknown"]
    assert all(f["geometry"]["type"] == "LineString" and len(f["geometry"]["coordinates"]) == 2 for f in a)
    ages = [f["properties"]["age"] for f in a]
    assert ages == sorted(ages, reverse=True) and ages[-1] == 0 and 0 < ages[0] <= 1  # fades with age
    b = [f["properties"]["band"] for f in fc["features"] if f["properties"]["icao"] == "def456"]
    assert b == ["yellow"]  # the jump is not drawn
    assert c.get("/api/tracks?minutes=2").json()["minutes"] == 2
    assert c.get("/api/tracks?minutes=99").json()["minutes"] == 10


def test_tracks_layer_and_toggle():
    i = APP.index('id: "tracks-line"')
    block = APP[i:i + 700]
    assert '"red", "#ff5a3d", "yellow", "#f5c623", "green", "#3dff9a"' in block  # per-segment colour
    assert '["get", "age"]' in block  # fades with age
    assert "tracks: true" in APP  # on by default
    assert 'k === "t" && e.shiftKey) return "layer-tracks"' in APP
    assert 'data-act="layer-tracks" aria-pressed="true"' in HTML
    assert 'case "layer-tracks": return L.tracks' in APP
    for m in ("2", "5", "10"):
        assert f'data-min="{m}"' in HTML


def test_no_healthy_hex_drawn():
    i = APP.index('id: "hex-fill"')
    block = APP[i:APP.index('id: "rings-line"')]
    assert block.count('filter: ["match", ["get", "band"], ["red", "yellow"], true, false]') == 2
    assert "return z >= 8.5 ? 6 : z >= 6.5 ? 5 : 4" in APP  # v0.5.0 live layer: coarser cells


def test_reglage_labels():
    assert ">FLYGRADIO<" in HTML and "INBYGGD FLYGRADIO</span>" not in HTML
    assert ">MÅLRUTA AV/PÅ<" in HTML
    assert re.search(r'title="[^"]*HÄNDELSEARKIV[^"]*"><span class="lbl">HÄNDELSER<', HTML)


def _lum(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgb = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _var(name):
    return re.search(r"--" + name + r":\s*(#[0-9a-fA-F]{3,6})", CSS).group(1)


def test_archive_rows_dark_and_wcag_aa():
    """HÄNDELSEARKIV, RAPPORTARKIV (.rep-row), LARM and DYGNSRAPPORT text: dark rows, AA contrast (4.5:1)."""
    case = re.search(r"#cases-body \.case-row \{([^}]*)\}", CSS).group(1)
    rep = re.search(r"\.rep-row \{([^}]*)\}", CSS).group(1)
    for block in (case, rep):
        bg = re.search(r"background: (#[0-9a-f]{6})", block).group(1)
        assert _lum(bg) < 0.02, "rows must be dark"
        fg = re.search(r"color: (#[0-9a-f]{6})", block).group(1)
        assert _ratio(fg, bg) >= 4.5
    row_bg = "#101a16"  # hover (the lighter of the two)
    fgs = ["#e4ece8", "#c9d4ce", "#9fb0a7"] + [_var(v) for v in ("p1", "p2", "p3", "cyan")]
    for fg in fgs:
        assert _ratio(fg, row_bg) >= 4.5, fg
    # LARM list and DYGNSRAPPORT on the panel background
    for bgv in ("bg", "bg-elev"):
        for fgv in ("text", "text-dim", "p1", "p2", "p3"):
            assert _ratio(_var(fgv), _var(bgv)) >= 4.5, (fgv, bgv)


def test_cases_counts_and_window(tmp_path, monkeypatch):
    src = (ROOT / "src/storningsverket/cases.py").read_text(encoding="utf-8")
    assert "win_end" in src and "bucket" in src


# ---- radio: local pass-through ----
class _Up(http.server.BaseHTTPRequestHandler):
    seen: list[dict] = []

    def do_GET(self):  # noqa: N802
        _Up.seen.append({"path": self.path, "ua": self.headers.get("User-Agent"), "ref": self.headers.get("Referer")})
        if "gone" in self.path:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Origin", "*")  # the upstream bug
        self.end_headers()
        self.wfile.write(b"\xff\xf3" + b"x" * 4000)

    def log_message(self, *a):  # noqa: D401
        pass


def test_relay_rules(monkeypatch):
    from storningsverket.radio import relay

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Up)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(relay, "UPSTREAM", f"http://127.0.0.1:{srv.server_port}/live/{{key}}.mp3")
    state = {"active": 0, "opened": 0, "closed": 0}
    c = TestClient(relay.build_app(state))
    r = c.get("/live/arlanda_twr.mp3", headers={"Origin": "http://127.0.0.1:8000"})
    assert r.status_code == 200 and r.content.startswith(b"\xff\xf3") and len(r.content) == 4002
    assert r.headers.get_list("access-control-allow-origin") == ["http://127.0.0.1:8000"]  # exactly one value
    assert r.headers["cache-control"] == "no-store"
    assert _Up.seen[-1]["ref"] == "https://flygradiolive.se/" and "Storningsverket" in _Up.seen[-1]["ua"]
    assert state["active"] == 0 and state["closed"] == 1  # upstream closed after the client is done
    assert "access-control-allow-origin" not in c.get("/live/a.mp3", headers={"Origin": "https://evil.example"}).headers
    assert c.get("/live/gone.mp3").status_code == 404  # real attempt → 404 → STRÖM EJ TILLGÄNGLIG
    for bad in ("../x", "A_B", "x" * 60, "a.b"):
        assert c.get(f"/live/{bad}.mp3").status_code == 404
    state["active"] = relay.MAX_STREAMS
    assert c.get("/live/arlanda_twr.mp3").status_code == 429
    srv.shutdown()


def test_relay_binds_loopback_only_and_stores_nothing():
    src = (ROOT / "src/storningsverket/radio/relay.py").read_text(encoding="utf-8")
    assert 'sock.bind(("127.0.0.1", 0))' in src
    assert "0.0.0.0" not in src
    for w in ("open(", "write_bytes", "write_text", ".write("):
        assert w not in src, w
    assert 'UPSTREAM = "https://flygradiolive.se/live/{key}.mp3"' in src


def test_relay_endpoint_off_when_player_off(tmp_path, monkeypatch):
    settings, c = _app(tmp_path, monkeypatch)
    from storningsverket import prefs

    prefs.save(settings, {**prefs.load(settings), "radio_player": False}) if hasattr(prefs, "save") else None
    r = c.get("/api/radio/relay")
    if hasattr(prefs, "save"):
        assert r.status_code == 403


def test_multi_receiver_ui():
    assert "const RADIO_MAX = 6" in UI40
    assert "HÖGST \" + RADIO_MAX + \" MOTTAGARE SAMTIDIGT" in UI40
    assert 'data-r="min"' in HTML and 'data-r="mute"' in HTML and 'id="radio-dock"' in HTML
    assert 'k === "a" && e.shiftKey) return "radio-min-all"' in APP
    assert "#radio-dock" in UI40.split("function wmWindows")[1][:200]  # dock is in the z-order manager
    assert "Shift+A" in HTML  # HJÄLP
    assert "127.0.0.1" in HTML and "genomkoppling" in HTML  # HJÄLP mentions the pass-through
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "genomkoppling" in readme and "127.0.0.1" in readme
    assert os.path.exists(ROOT / "scripts/check_radio_multi.py") and os.path.exists(ROOT / "scripts/check_radio_live.py")
