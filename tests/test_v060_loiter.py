"""v0.6.0 daily report: military loiter > 30 min (tanker / SIGINT / MPA / ISR) with an assessment."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from loiter_synth import DAY, scenario  # noqa: E402

from storningsverket.config import load_settings
from storningsverket.db import insert_observations, session
from storningsverket.report_loiter import loitering, summary_lines


def _seeded(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    with session(s.db_path) as conn:
        insert_observations(conn, scenario())
    return s


def test_detects_tanker_sigint_mpa_and_unlisted(tmp_path, monkeypatch):
    s = _seeded(tmp_path, monkeypatch)
    with session(s.db_path) as conn:
        items = loitering(conn, "2026-12-02T21:00:00Z", "2026-12-03T21:00:00Z")
    by = {r["icao"]: r for r in items}
    assert set(by) == {"ae01a1", "ae01b2", "ae01c3", "ae01d4"}, [(r["icao"], r["pattern"]) for r in items]
    kc, rc, p8, c17 = by["ae01a1"], by["ae01b2"], by["ae01c3"], by["ae01d4"]
    assert kc["activity"] == "aar" and kc["pattern"] == "racetrack" and kc["region"].startswith("Gotland")
    assert 110 <= kc["duration_min"] <= 120 and kc["start"].startswith("2026-12-03T08:0")
    assert rc["activity"] == "sigint" and rc["pattern"] == "orbit" and rc["region"].startswith("Kaliningrad")
    assert p8["activity"] == "mpa" and p8["pattern"] == "sea_search"
    assert c17["activity"] == "aar_or_isr" and not c17["by_type"] and "enbart" in c17["basis"]
    for r in items:
        assert r["basis"] and r["activity_sv"] and r["place"] and r["duration_min"] >= 30
        assert abs(r["lat"]) > 50 and r["end"] > r["start"]


def test_summary_and_pdf_and_report(tmp_path, monkeypatch):
    from storningsverket.report import write_daily_report

    s = _seeded(tmp_path, monkeypatch)
    meta = write_daily_report(s, DAY)
    assert len(meta["loiter"]) == 4 and "pdf" in meta["files"]
    txt = meta["summary"]
    assert "Militär uppehållsflygning > 30 min" in txt and "Bedömning: Lufttankning (AAR)" in txt
    assert "LAGR223" in txt and "Grund: typ K35R" in txt
    pdf = (s.resolved_data_dir / "reports" / DAY / f"rapport-{DAY}.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000


def test_empty_section_says_so():
    lines = summary_lines([])
    assert any("Ingen militär uppehållsflygning" in x for x in lines)


def test_ui_renders_section():
    from pathlib import Path

    ui = (Path(__file__).resolve().parents[1] / "src/storningsverket/static/ui40.js").read_text(encoding="utf-8")
    assert "MILITÄR UPPEHÅLLSFLYGNING &gt; 30 MIN · BEDÖMNING" in ui and "m.loiter" in ui and "BEDÖMNING: " in ui
