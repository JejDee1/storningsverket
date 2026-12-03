"""Minimal RINEX 3 observation parser for SNR (S-observations) only."""

from __future__ import annotations

import re
from typing import Any

# Observation type S + band + attribute, e.g. S1C, S2W, S5Q.
_SNR_RE = re.compile(r"^S([1-9])([A-Z])$")
_EPOCH_RE = re.compile(r"^>\s+(\d{4})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+(\d{1,2})\s+([0-9.]+)")

# Map first digit to a coarse band name.
_BAND = {"1": "L1", "2": "L2", "5": "L5", "6": "L6", "7": "L7", "8": "L8"}
_SYS = {"G": "GPS", "E": "Galileo", "R": "GLONASS", "C": "BeiDou", "J": "QZSS", "S": "SBAS"}


def _epoch_iso(y, mo, d, h, mi, s) -> str:
    sec = float(s)
    whole = int(sec)
    return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}T{int(h):02d}:{int(mi):02d}:{whole:02d}Z"


def parse_obs_types(header_lines: list[str]) -> dict[str, list[str]]:
    """sys -> ordered list of obs type codes (from SYS / # / OBS TYPES)."""
    types: dict[str, list[str]] = {}
    pending_sys = None
    pending_left = 0
    for line in header_lines:
        if "SYS / # / OBS TYPES" not in line and pending_sys is None:
            continue
        if "SYS / # / OBS TYPES" in line:
            sys = line[0].strip() or pending_sys
            try:
                n = int(line[1:6])
            except ValueError:
                n = 0
            codes = line[7:60].split()
            types.setdefault(sys, [])
            types[sys].extend(codes)
            pending_left = max(0, n - len(codes))
            pending_sys = sys if pending_left else None
        elif pending_sys:
            codes = line[7:60].split() if len(line) > 7 else line.split()
            types[pending_sys].extend(codes)
            pending_left = max(0, pending_left - len(codes))
            if pending_left == 0:
                pending_sys = None
    return types


def parse_snr(text: str, *, station: str = "") -> list[dict[str, Any]]:
    """Return per-satellite SNR samples: ts, sys, prn, band, snr, station."""
    if not text:
        return []
    lines = text.splitlines()
    try:
        end = next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln)
    except StopIteration:
        end = 0
    types = parse_obs_types(lines[:end])
    snr_idx: dict[str, list[tuple[int, str, str]]] = {}
    for sys, codes in types.items():
        snr_idx[sys] = []
        for i, code in enumerate(codes):
            m = _SNR_RE.match(code)
            if m:
                snr_idx[sys].append((i, _BAND.get(m.group(1), "L" + m.group(1)), code))
    out: list[dict[str, Any]] = []
    i = end + 1
    while i < len(lines):
        m = _EPOCH_RE.match(lines[i])
        if not m:
            i += 1
            continue
        ts = _epoch_iso(*m.groups())
        try:
            nsat = int(lines[i][32:35])
        except ValueError:
            nsat = 0
        i += 1
        for _ in range(nsat):
            if i >= len(lines):
                break
            line = lines[i]
            i += 1
            if not line or line[0] == ">":
                i -= 1
                break
            sys, prn = line[0], line[0:3].strip()
            idxs = snr_idx.get(sys) or []
            # RINEX 3 obs: each field is 16 chars starting at column 4 (index 3)
            for idx, band, code in idxs:
                start = 3 + idx * 16
                field = line[start:start + 14].strip() if start < len(line) else ""
                if not field or field.startswith("*"):
                    continue
                try:
                    snr = float(field)
                except ValueError:
                    continue
                if snr <= 0:
                    continue
                out.append({
                    "ts": ts,
                    "station": station,
                    "sys": sys,
                    "constellation": _SYS.get(sys, sys),
                    "prn": prn,
                    "band": band,
                    "obs": code,
                    "snr": snr,
                })
    return out
