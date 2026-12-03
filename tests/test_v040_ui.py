from pathlib import Path

from storningsverket.ui_strings import CLOSE_ALL_CARDS, STATS_PANEL
from storningsverket.wizard import AISSTREAM_SHUTDOWN, WIZARD_FACTS, is_fresh_profile, needed

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "storningsverket" / "static"


def test_central_strings_everywhere():
    assert CLOSE_ALL_CARDS == "STÄNG MÅLRUTOR"
    assert STATS_PANEL == "LÄGESSTATISTIK"
    terms = (STATIC / "terms.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    ui = (STATIC / "ui40.js").read_text(encoding="utf-8")
    assert 'closeAllCards: "STÄNG MÅLRUTOR"' in terms
    assert 'statsPanel: "LÄGESSTATISTIK"' in terms
    assert "STÄNG MÅLRUTOR" in html and "STÄNG MÅLRUTOR" in ui
    assert "LÄGESSTATISTIK" in html
    assert "STÄNG ALLA" not in html and "STÄNG ALLA" not in ui and "STÄNG ALLA" not in terms


def test_close_buttons_and_sensors_page():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="sn-dlg"' in html and "LÄGG TILL SENSOR" in html
    assert 'id="sensors-btn"' in html
    # sensors no longer live under INSTÄLLNINGAR
    # sensor editor lives in its own dialog, not inside INSTÄLLNINGAR
    set_card = html[html.find('id="set-dlg"'):html.find('id="help"')]
    # The help dialog after settings may mention the add-sensor button; the settings form itself must not contain the list.
    form = html[html.find('id="set-form"'):html.find('id="help"')]
    assert 'id="sn-list"' not in form and 'id="sn-add"' not in form
    assert 'id="sn-list"' in html and 'id="sn-add"' in html
    for dlg in ("help-close", "home-close", "set-close", "sn-close"):
        assert dlg in html
    assert html.count("title=\"Stäng (Esc)\">✕") >= 6
    assert 'id="debug-dlg"' in html and 'id="wiz-dlg"' in html and 'id="rep-dlg"' in html
    assert "aisstream.io stängs 31 december 2026" in html


def test_playback_uses_wall_clock_anchor():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "anchorWall" in js and "pbFmtFull" in js
    assert "clock-pb-tag" in js or "UPPSPELNING" in js
    assert "performance.now()" in js


def test_logo_is_larger():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "height: 53px" in css and "grid-template-rows: 64px" in css  # midway between v0.3.2 (32/44) and early v0.4.0 (74/84)
    assert 'height="53"' in html


def test_wizard_facts():
    assert AISSTREAM_SHUTDOWN.startswith("2026-12-31")
    ids = [x["id"] for x in WIZARD_FACTS["ais"]] + [x["id"] for x in WIZARD_FACTS["adsb"]]
    assert "aisstream" in ids and "aishub" in ids and "digitraffic" in ids and "kystverket" in ids
    warn = next(x for x in WIZARD_FACTS["ais"] if x["id"] == "aisstream")
    assert warn["warning"] and "31 december 2026" in warn["detail"]
    assert "RTL-SDR" in WIZARD_FACTS["station"]["body"]
    # not in the first-run path
    blob = str(WIZARD_FACTS)
    assert "Sjöfartsverket" not in blob and "DMA" not in blob


def test_help_mentions_new_keys():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # may still be updated; at least REGLAGE buttons exist
    assert "ATC-SEKTORER" in html and "DEBUG" in html and "RAPPORTARKIV" in html


def test_map_views_grouped_under_kartlage():
    from pathlib import Path

    static = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    terms = (static / "terms.js").read_text(encoding="utf-8")
    css = (static / "style.css").read_text(encoding="utf-8")
    assert 'mapViews: "KARTLÄGE"' in terms
    i = html.index('<div class="map-views"')
    j = html.index('id="settings-btn"', i)
    block = html[i:j]
    assert 'data-t="mapViews"' in block
    for v in ('data-view="c2"', 'data-view="alt"', 'data-view="split"'):
        assert v in block
    assert "border: 1px solid" in css.split(".map-views {")[1].split("}")[0]
    label = css.split(".map-views-label {")[1].split("}")[0]
    assert "position: absolute" in label and "font-weight: 600" in label and "transform: none" in label


def test_thin_banner_only_during_active_event(tmp_path):
    """The 'Underlaget är tunt' banner is hidden on an empty map / without an active estimate."""
    from fastapi.testclient import TestClient

    from storningsverket.api.main import create_app
    from storningsverket.config import Settings

    s = Settings()
    s.data_dir = tmp_path
    s.database = tmp_path / "stv.sqlite"
    q = TestClient(create_app(s)).get("/api/quality").json()["quality"]
    assert q["active_event"] is False and q["show_banner"] is False
    js = (Path(__file__).resolve().parents[1] / "src/storningsverket/static/ui40.js").read_text(encoding="utf-8")
    assert "if (q.show_banner)" in js


def test_help_covers_v040_features():
    html = (Path(__file__).resolve().parents[1] / "src/storningsverket/static/index.html").read_text(encoding="utf-8")
    i = html.index('id="help"')
    help_html = html[i:html.index('id="reglage"') if html.index('id="reglage"') > i else len(html)]
    for needle in ("KARTLÄGE", "SENSORER (N)", "KÄLLOR", "Lokalisering (Shift+L)", "Shift+S", "Shift+F", "OSINT (Å)",
                   "Inbyggd flygradio", "RAPPORTARKIV", "HÄNDELSEARKIV", "LÄGESSTATISTIK", "DEBUG (U)", "STARTGUIDE", "Bottenlisten"):
        assert needle in help_html, needle


def test_wizard_fresh_decided_at_start(tmp_path):
    from storningsverket.config import Settings
    from storningsverket import wizard

    s = Settings()
    s.data_dir = tmp_path
    s.database = tmp_path / "stv.sqlite"
    s.sensors = []
    wizard.remember_start(s)
    assert wizard.needed(s)
    (tmp_path / "stv.sqlite").write_bytes(b"x" * 20000)  # first ingest grows the db
    assert wizard.needed(s)
    wizard.mark_done(s)
    assert not wizard.needed(s)
