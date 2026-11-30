"""Spoofing detection, kept separate from jamming (NIC/NACp) flagging."""

from storningsverket.spoof.detect import SPOOF_LABELS, detect_spoofing

__all__ = ["SPOOF_LABELS", "detect_spoofing"]
