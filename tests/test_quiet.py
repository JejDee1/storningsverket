
from datetime import datetime, timedelta, timezone

from storningsverket.infer.quiet import quiet_status


def test_quiet_24_and_48():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    old = (now - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [{"band": "red", "bucket_start": old, "h3_cell": "x"}]
    r = quiet_status(rows, now=now)
    assert r["quiet_24h"] is True
    assert r["quiet_48h"] is False
    assert r["hours_since_alert"] == 30.0


def test_not_quiet_when_recent_red():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    recent = (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = quiet_status([{"band": "yellow", "bucket_start": recent}], now=now)
    assert r["quiet_24h"] is False
    assert r["quiet_48h"] is False


def test_no_alerts_is_quiet():
    now = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
    r = quiet_status([{"band": "green", "bucket_start": "2026-11-30T12:00:00Z"}], now=now)
    assert r["quiet_24h"] and r["quiet_48h"]
