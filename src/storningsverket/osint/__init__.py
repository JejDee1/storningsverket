"""OSINT tips (v0.4.0): never shown as facts. Correlated with alarms by time and area.

O1 X keyword/account watch — optional, off by default, user's own bearer token.
O2 NOTAM / firing and danger areas (LFV WFS + existing NOTAM DB).
O3 NAVTEX / NAVAREA GNSS-related navigational warnings.
O4 NOAA SWPC Kp (also used by F2).
O5 RSS news matched to GNSS / disturbance keywords.
"""

from __future__ import annotations

from typing import Any

from storningsverket.osint.collect import collect_tips, correlate_tips

__all__ = ["collect_tips", "correlate_tips"]
