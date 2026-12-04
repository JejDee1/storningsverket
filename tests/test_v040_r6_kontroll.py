"""Round 6: Flygradio Live control channels under the responsible airport (KONTROLL)."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

from storningsverket.radio import airports as A
from storningsverket.radio import control as C

ROOT = Path(__file__).resolve().parents[1]

# Excerpt of the live page's `const streams` block (2026-12-04), incl. non-ATC entries that must stay out.
_E = [
    ("landvetter_twr", "Göteborg Landvetter", "TWR / ESGG", "118.600"),
    ("alingsas_119_055", "Göteborg TWR", "TWR / ESGG", "119.055"),
    ("alingsas_118_375", "Landvetter ATIS", "ATIS / ESGG", "118.375"),
    ("gbg_kontroll", "Göteborg Control", "South Sector", "124.675"),
    ("sweden_control_acc", "Sweden Control ACC", "ACC / EN-ROUTE", "124.405"),
    ("sar_rescue", "SAR Search & Rescue", "SAR / 123.100", "123.100"),
    ("luft_luft", "Luft-Luft", "AIR-AIR / VHF", "123.450"),
    ("sweden_control", "Sweden Control", "ACC Sector", "128.625"),
    ("satenas_twr", "Såtenäs F7 TWR", "TWR / ESIB", "128.200"),
    ("satenas_ctl", "Såtenäs F7 CTL", "CTL / ESIB", "134.550"),
    ("sweden_control_s9", "Sweden Control S9", "ACC Sector 9", "135.985"),
    ("riksfrekvens", "Riksfrekvens", "BRAND / SEGEL", "123.525"),
    ("bromma_app", "Bromma Approach", "APP / ESSB", "119.405"),
    ("arlanda_twr", "Arlanda Tower", "TWR / ESSA", "118.500"),
    ("stockholm_ctl", "Stockholm Control", "ACC / ESSA", "123.750"),
    ("emergency_guard", "Emergency Guard", "EMERG / VHF", "121.500"),
    ("alingsas_2m_v40", "2m Anrop", "ANROP / 145.500", "145.500"),
]
HTML = "const streams = [\n" + ",\n".join(
    f'{{ id: {i}, mountKey: "{k}", name: "{n}", icao: "{t}", freq: "{f}", url: "/live/{k}.mp3" }}' for i, (k, n, t, f) in enumerate(_E)) + "\n];"
WANT = {"gbg_kontroll": "ESGG", "stockholm_ctl": "ESSA", "sweden_control": "ESMS", "sweden_control_acc": "ESMS",
        "sweden_control_s9": "ESMS", "satenas_ctl": "ESIB"}


def _st():
    return {"stations": A.parse_streams(HTML), "all": A.parse_all(HTML), "source": A.SITE, "fetched": time.time()}


def test_all_control_channels_mapped():
    got = {c["key"]: c["icao"] for c in A.control_channels(_st())}
    assert got == WANT  # SAR, Luft-Luft, Riks, Emergency, 2 m and Bromma Approach (APP, stays APP) are not KONTROLL


def test_sector_rules_north_east_south_west():
    assert C.assign({"name": "Sweden Control", "tag": "North Sector", "freq": "132.150"})["icao"] == "ESSA"
    assert C.assign({"name": "Sweden Control", "tag": "East", "freq": "126.650"})["icao"] == "ESSA"
    assert C.assign({"name": "Sweden Control", "tag": "West Sector", "freq": "133.800"})["icao"] == "ESMS"
    assert C.assign({"name": "Malmö Control", "tag": "", "freq": "128.050"})["icao"] == "ESMS"
    # other control/approach channel -> airport named in it, else nearest responsible
    pos = A.positions()
    assert C.assign({"name": "Kalmar Approach", "tag": "APP", "freq": "120.000"}, pos)["icao"] == "ESMQ"
    assert C.is_control({"name": "Göteborg Control", "tag": "South Sector", "freq": "124.675"})
    assert not C.is_control({"name": "SAR Search & Rescue", "tag": "SAR / 123.100", "freq": "123.100"})
    assert not C.is_control({"name": "2m Anrop", "tag": "ANROP", "freq": "145.500"})


def test_table_is_data_and_documented():
    rows = C.mapping_table()
    assert all({"icao", "area", "basis"} <= set(r) for r in rows)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    help_ = (ROOT / "src/storningsverket/static/index.html").read_text(encoding="utf-8")
    assert "CONTROL_TABLE" in readme and "Göteborg Control" in readme and "KONTROLL" in help_


def _geo(monkeypatch, st):
    monkeypatch.setattr(A, "stations", lambda settings, **kw: st)
    return {f["properties"]["icao"]: f["properties"] for f in A.geojson(None)["features"]}


def test_geojson_kontroll_under_airport(monkeypatch):
    g = _geo(monkeypatch, _st())
    esgg = g["ESGG"]
    roles = [(f.get("group"), f["name"]) for f in esgg["freqs"]]
    assert roles[-1] == ("kontroll", "Göteborg Control") and all(r[0] is None for r in roles[:-1])
    ctl = esgg["freqs"][-1]
    assert ctl["key"] == "gbg_kontroll" and "större område" in ctl["title"] and esgg["n_control"] == 1
    # Stockholm Control moved from the plain list to KONTROLL at ESSA; Bromma Approach stays APP
    assert [f["name"] for f in g["ESSA"]["freqs"] if f.get("group") == "kontroll"] == ["Stockholm Control"]
    assert any(f["role"] == "APP" and not f.get("group") for f in g["ESSB"]["freqs"])
    # ESMS has no own stream but gets the Malmö ACC channels and becomes playable for them only
    esms = g["ESMS"]
    assert esms["stream"] and esms["n_control"] == 3
    assert sorted(f["freq"] for f in esms["freqs"] if f.get("group") == "kontroll") == ["124.405", "128.625", "135.985"]
    assert all(f.get("key") for f in esms["freqs"] if f.get("group") == "kontroll")
    assert g["ESSB"]["n_control"] == 0


def test_offline_snapshot_has_control(monkeypatch):
    g = _geo(monkeypatch, {"stations": A._snapshot(), "source": "inbyggd lista", "fetched": 0})
    assert g["ESGG"]["n_control"] == 1 and g["ESMS"]["n_control"] == 3 and g["ESSA"]["n_control"] == 1


def test_ui_has_kontroll_heading_badge_and_mark():
    js = (ROOT / "src/storningsverket/static/ui40.js").read_text(encoding="utf-8")
    assert "rad-ctl-head" in js and "KONTROLL" in js and "rad-ctl-badge" in js and 'id: "radio-ctl"' in js
    assert "stream && f.key && radioPrefs.radio_player" in js  # ▶ only for channels that have a stream


def test_browser_kontroll_plays_under_landvetter(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg saknas")
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            p.firefox.launch().close()
    except Exception:  # noqa: BLE001
        pytest.skip("playwright firefox saknas")
    import json

    d = tempfile.mkdtemp()
    (Path(d) / "radio_stations.json").write_text(json.dumps(_st(), ensure_ascii=False), encoding="utf-8")  # no network
    cfg = Path(d) / "config.yaml"
    cfg.write_text(f"data_dir: {d}\ndatabase: {d}/stv.sqlite\n", encoding="utf-8")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {k: v for k, v in os.environ.items() if not k.startswith("AISSTREAM")}
    srv = subprocess.Popen([sys.executable, "-m", "storningsverket", "--config", str(cfg), "serve", "--host", "127.0.0.1", "--port", str(port), "--no-pid"],
                           cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(1)
        r = subprocess.run([sys.executable, str(ROOT / "scripts/check_kontroll.py"), f"http://127.0.0.1:{port}/", "--engine", "firefox", "--mock", "--secs", "8"],
                           capture_output=True, text=True, timeout=240)
        assert r.returncode == 0, r.stdout[-2500:] + r.stderr[-1000:]
        assert "KONTROLL" in r.stdout and "gbg_kontroll" in r.stdout
    finally:
        srv.terminate()
        srv.wait(10)
