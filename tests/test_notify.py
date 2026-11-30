"""Windows P1 notifications near home; no-op on other platforms."""

import base64
import sys
from datetime import datetime, timedelta, timezone

from storningsverket.config import load_settings
from storningsverket.db import connect
from storningsverket.notify import (
    format_alert,
    notify_alerts,
    powershell_script,
    select_alerts,
    send_toast,
    toast_xml,
)


def _alerts():
    return [
        {"id": "h1", "kind": "hex", "priority": "P1", "h3_cell": "85aa", "range_km": 40.0, "bearing": 270.0,
         "title": "GNSS-degradering RED", "mgrs": "33V UF 1234 5678", "alert_class": "störning"},
        {"id": "h2", "kind": "hex", "priority": "P1", "h3_cell": "85bb", "range_km": 180.0, "bearing": 90.0,
         "title": "långt bort", "alert_class": "störning"},
        {"id": "h3", "kind": "hex", "priority": "P2", "h3_cell": "85cc", "range_km": 10.0, "title": "gul"},
        {"id": "s1", "kind": "spoof", "priority": "P1", "icao": "abc", "spoof_kind": "cluster", "range_km": 60.0,
         "bearing": 10.0, "title": "SPOOFING Gemensam falsk position · ABC", "alert_class": "spoofing"},
    ]


def test_select_respects_radius_priority_and_spoof_flag(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    assert s.notifications.radius_km == 100.0 and s.home.lat == 57.7
    assert [a["id"] for a in select_alerts(_alerts(), s)] == ["h1", "s1"]
    s.notifications.include_spoofing = False
    assert [a["id"] for a in select_alerts(_alerts(), s)] == ["h1"]
    s.notifications.min_priority = "P2"
    assert [a["id"] for a in select_alerts(_alerts(), s)] == ["h1", "h3"]


def test_cooldown_and_persistence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    conn = connect(tmp_path / "n.sqlite")
    shown = []
    sender = lambda t, b: shown.append((t, b)) or True  # noqa: E731
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    sent = notify_alerts(conn, _alerts(), s, sender=sender, now=now)
    assert len(sent) == 2 and len(shown) == 2
    assert "Fotskal" in shown[0][0] and shown[0][0].startswith("P1 STÖRNING")
    assert notify_alerts(conn, _alerts(), s, sender=sender, now=now + timedelta(minutes=10)) == []
    again = notify_alerts(conn, _alerts(), s, sender=sender, now=now + timedelta(minutes=31))
    assert len(again) == 2
    s.notifications.enabled = False
    assert notify_alerts(conn, _alerts(), s, sender=sender, now=now + timedelta(hours=5)) == []


def test_toast_payload_is_escaped_and_noop_off_windows(monkeypatch):
    xml = toast_xml("P1 <test>", "Bäring 090° & 'x'")
    assert "&lt;test&gt;" in xml and "&amp;" in xml
    script = powershell_script("t", "it's")
    assert "it''s" in script and "CreateToastNotifier" in script
    base64.b64encode(script.encode("utf-16-le"))
    if not sys.platform.startswith("win"):
        assert send_toast("t", "b") is False
    monkeypatch.setattr(sys, "platform", "linux")
    assert send_toast("t", "b") is False
    assert send_toast("t", "b", backend="none") is False


def test_format_alert(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = load_settings()
    title, body = format_alert(_alerts()[3], s)
    assert title.startswith("P1 SPOOFING") and "Bäring 010°" in body
