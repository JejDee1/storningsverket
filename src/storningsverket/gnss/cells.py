"""Rectangular GNSS-interference cells in the gpsjam / Arvidsson style.

Ported (with adaptation to this codebase's observation records) from the
sibling dashboard originally developed in /workspace/ara-klone, later renamed
Störningsverket – Pejl m/26 in that tree. That project is MIT-licensed work
on the same platform; this module was copied and re-homed rather than imported
in place. The source tree of that sibling project was not modified.

Model (as in that dashboard and the public gpsjam.org methodology):
- Grid: lat step = cell_deg, lon step = cell_deg / cos(mid-latitude), so cells
  stay roughly square (~55 km at cell_deg=0.5).
- Ratio is unique aircraft per cell (flagged / all), not raw positions.
- Levels: låg < 2 %, medel 2–10 %, hög > 10 %.

This is intentionally different from the C2 view's H3 hexes, which use the
GPSJAM formula ``100 * max(0, n_bad - 1) / (n_good + n_bad)``.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable


def cell_key(lat: float, lon: float, cell_deg: float = 0.5) -> tuple[int, int]:
    i = math.floor(lat / cell_deg)
    mid = (i + 0.5) * cell_deg
    lon_step = cell_deg / max(math.cos(math.radians(mid)), 0.05)
    return i, math.floor(lon / lon_step)


def cell_bounds(key: tuple[int, int], cell_deg: float = 0.5) -> list:
    i, j = key
    mid = (i + 0.5) * cell_deg
    lon_step = cell_deg / max(math.cos(math.radians(mid)), 0.05)
    return [[i * cell_deg, j * lon_step], [(i + 1) * cell_deg, (j + 1) * lon_step]]


def level(ratio: float) -> str:
    if ratio > 0.10:
        return "hög"
    if ratio >= 0.02:
        return "medel"
    return "låg"


def aggregate(history: Iterable, cell_deg: float = 0.5, min_aircraft: int = 1) -> list[dict[str, Any]]:
    """history: iterable of (ts, icao, lat, lon, nic, nac_p, flagged, ...)."""
    pos_tot: dict[tuple[int, int], int] = defaultdict(int)
    pos_bad: dict[tuple[int, int], int] = defaultdict(int)
    ac_all: dict[tuple[int, int], set] = defaultdict(set)
    ac_bad: dict[tuple[int, int], set] = defaultdict(set)
    for h in history:
        _, hx, lat, lon, _, _, flagged = h[:7]
        if lat is None or lon is None or not hx:
            continue
        k = cell_key(float(lat), float(lon), cell_deg)
        pos_tot[k] += 1
        ac_all[k].add(hx)
        if flagged:
            pos_bad[k] += 1
            ac_bad[k].add(hx)
    out: list[dict[str, Any]] = []
    for k, tot in pos_tot.items():
        n = len(ac_all[k])
        if n < min_aircraft:
            continue
        bad = len(ac_bad[k])
        ratio = bad / n
        (s, w), (nn, e) = cell_bounds(k, cell_deg)
        out.append(
            {
                "id": f"{k[0]}:{k[1]}",
                "bounds": [[s, w], [nn, e]],
                "center": [(s + nn) / 2, (w + e) / 2],
                "aircraft": n,
                "aircraft_flagged": bad,
                "positions": tot,
                "positions_flagged": pos_bad[k],
                "ratio": round(ratio, 4),
                "level": level(ratio),
            }
        )
    out.sort(key=lambda c: (-c["ratio"], -c["aircraft"]))
    return out
