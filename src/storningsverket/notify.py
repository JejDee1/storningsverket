"""Windows desktop notifications for P1 alerts near home (default Fotskäl).

Free and local only: on Windows we show a native toast through the built-in
Windows PowerShell 5.1 and the WinRT ToastNotificationManager (no extra
install, no cloud). If the optional ``plyer`` package is installed and
``backend: plyer`` is chosen, it is used instead. On Linux/macOS, or when
disabled, every call is a silent no-op.

Each alert source is only announced once per ``cooldown_minutes`` (the same
H3 cell, or the same aircraft + spoofing type), tracked in SQLite table
``notifications_sent`` so restarts do not re-announce.
"""

from __future__ import annotations

import base64
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from xml.sax.saxutils import escape

from storningsverket.config import Settings

PRIORITY_RANK = {"P1": 1, "P2": 2, "P3": 3}
# AppUserModelID of Windows PowerShell; lets an unpackaged script raise a toast.
POWERSHELL_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def alert_key(alert: dict[str, Any]) -> str:
    if alert.get("kind") == "hex":
        return f"hex:{alert.get('h3_cell')}"
    if alert.get("kind") == "spoof":
        return f"spoof:{alert.get('icao')}:{alert.get('spoof_kind')}"
    return f"{alert.get('kind')}:{alert.get('icao') or alert.get('id')}"


def select_alerts(alerts: list[dict[str, Any]], settings: Settings) -> list[dict[str, Any]]:
    cfg = settings.notifications
    limit = PRIORITY_RANK.get(cfg.min_priority.upper(), 1)
    out = []
    for a in alerts:
        if PRIORITY_RANK.get(a.get("priority"), 9) > limit:
            continue
        if a.get("kind") == "spoof" and not cfg.include_spoofing:
            continue
        rng = a.get("range_km")
        if rng is None or float(rng) > cfg.radius_km:
            continue
        out.append(a)
    return out


def toast_xml(title: str, body: str) -> str:
    return (
        '<toast><visual><binding template="ToastGeneric">'
        f"<text>{escape(title)}</text><text>{escape(body)}</text>"
        "</binding></visual></toast>"
    )


def powershell_script(title: str, body: str) -> str:
    xml = toast_xml(title, body).replace("'", "''")
    return (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('{xml}');"
        "$t = [Windows.UI.Notifications.ToastNotification]::new($x);"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{POWERSHELL_APP_ID}').Show($t)"
    )


def send_toast(title: str, body: str, *, backend: str = "auto") -> bool:
    """Show a desktop notification. Returns False (no-op) when not possible."""
    if backend == "none" or not sys.platform.startswith("win"):
        return False
    if backend in ("plyer",):
        try:
            from plyer import notification  # type: ignore[import-not-found]

            notification.notify(title=title, message=body, app_name="Störningsverket", timeout=10)
            return True
        except Exception:  # noqa: BLE001
            return False
    encoded = base64.b64encode(powershell_script(title, body).encode("utf-16-le")).decode("ascii")
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            capture_output=True,
            timeout=15,
            creationflags=flags,
        )
        return res.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def format_alert(alert: dict[str, Any], settings: Settings) -> tuple[str, str]:
    cls = "SPOOFING" if alert.get("alert_class") == "spoofing" else "STÖRNING"
    title = f"{alert.get('priority')} {cls} · {alert.get('range_km')} km från {settings.home.name}"
    brg = alert.get("bearing")
    where = f"Bäring {int(round(brg)):03d}°" if brg is not None else ""
    body = f"{alert.get('title')}. {where} {alert.get('mgrs') or ''}".strip()
    return title[:120], body[:240]


def _recently_sent(conn: sqlite3.Connection, key: str, now: datetime, cooldown_min: float) -> bool:
    row = conn.execute("SELECT ts FROM notifications_sent WHERE key = ?", (key,)).fetchone()
    if not row:
        return False
    last = datetime.strptime(row["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return now - last < timedelta(minutes=cooldown_min)


def notify_alerts(
    conn: sqlite3.Connection,
    alerts: list[dict[str, Any]],
    settings: Settings,
    *,
    sender: Callable[[str, str], bool] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Notify qualifying alerts not announced within the cooldown. Returns what was sent."""
    cfg = settings.notifications
    if not cfg.enabled:
        return []
    now = now or datetime.now(timezone.utc)
    sender = sender or (lambda t, b: send_toast(t, b, backend=cfg.backend))
    sent = []
    for a in select_alerts(alerts, settings)[: max(1, cfg.max_per_run)]:
        key = alert_key(a)
        if _recently_sent(conn, key, now, cfg.cooldown_minutes):
            continue
        title, body = format_alert(a, settings)
        ok = bool(sender(title, body))
        conn.execute(
            "INSERT INTO notifications_sent (key, ts, title, ok) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET ts = excluded.ts, title = excluded.title, ok = excluded.ok",
            (key, now.strftime("%Y-%m-%dT%H:%M:%SZ"), title, 1 if ok else 0),
        )
        sent.append({"key": key, "title": title, "body": body, "shown": ok})
    return sent


def notify_from_db(settings: Settings) -> list[dict[str, Any]]:
    """Build current alerts from SQLite and notify. Called after each ingest."""
    if not settings.notifications.enabled:
        return []
    from storningsverket.alerts import build_alerts, recent_spoof_events
    from storningsverket.db import latest_hexes, latest_observations, session

    with session(settings.db_path) as conn:
        alerts = build_alerts(latest_hexes(conn), latest_observations(conn), settings, recent_spoof_events(conn, settings))
        return notify_alerts(conn, alerts, settings)
