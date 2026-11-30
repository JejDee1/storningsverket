"""Learned NIC baseline per transponder (ICAO hex) and per aircraft type.

Some airframes always report a low NIC (old GPS, avionics quirks). A fixed
"NIC < 7" rule then flags them on every pass. Instead we learn, per ICAO hex and
per type designator (e.g. ``A20N``), the NIC that the airframe reaches at
least 75 % of the time (the 25th percentile, the "normal floor").

Rule (see docs/confidence.md → NIC-baslinje):

    low_nic  ⇔  NIC < min(fixed threshold, learned floor)

So an aircraft that always reports NIC 6 is only flagged below 6, while a
normal aircraft (floor 8) still uses the fixed threshold 7. Until a baseline is
mature (enough samples) the fixed threshold is used. The ICAO baseline wins
over the type baseline.

Baselines are only updated from observations inside H3 cells that are green
with enough samples in the same snapshot. Red/yellow cells (ongoing jamming)
and sparse cells (too few aircraft to tell) never teach the system that low
NIC is normal.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

N_LEVELS = 12  # NIC 0..11


def floor_from_hist(hist: list[int], quantile: float = 0.25) -> int | None:
    total = sum(hist)
    if total <= 0:
        return None
    target = quantile * total
    acc = 0
    for level, count in enumerate(hist):
        acc += count
        if acc > target:
            return level
    return N_LEVELS - 1


def _empty() -> list[int]:
    return [0] * N_LEVELS


def update_baselines(
    conn: sqlite3.Connection,
    observations: list[dict[str, Any]],
    *,
    skip_cells: set[str] | None = None,
    allow_cells: set[str] | None = None,
    ts: str | None = None,
) -> int:
    """Add NIC samples to per-ICAO and per-type histograms. Returns samples added.

    ``allow_cells``: if given, only observations inside these H3 cells are used
    (ingest passes the cells that are *green with enough samples*, so sparse
    or jammed areas never teach the baseline). ``skip_cells`` is excluded.
    """
    skip_cells = skip_cells or set()
    add: dict[tuple[str, str], list[int]] = {}
    n = 0
    for o in observations:
        nic = o.get("nic")
        if nic is None or o.get("excluded_reason") or not o.get("icao"):
            continue
        if o.get("h3_cell") and o["h3_cell"] in skip_cells:
            continue
        if allow_cells is not None and o.get("h3_cell") not in allow_cells:
            continue
        lvl = max(0, min(N_LEVELS - 1, int(nic)))
        keys = [("icao", str(o["icao"]).lower())]
        if o.get("ac_type"):
            keys.append(("type", str(o["ac_type"]).upper()))
        for key in keys:
            add.setdefault(key, _empty())[lvl] += 1
        n += 1
    if not add:
        return 0
    existing: dict[tuple[str, str], list[int]] = {}
    for kind in ("icao", "type"):
        keys = [k for (kd, k) in add if kd == kind]
        for i in range(0, len(keys), 500):
            chunk = keys[i : i + 500]
            rows = conn.execute(
                f"SELECT kind, key, hist FROM nic_baseline WHERE kind = ? AND key IN ({', '.join('?' for _ in chunk)})",
                [kind, *chunk],
            ).fetchall()
            for r in rows:
                try:
                    existing[(r["kind"], r["key"])] = list(json.loads(r["hist"]))
                except (ValueError, TypeError):
                    pass
    rows_out = []
    for key, delta in add.items():
        hist = existing.get(key) or _empty()
        hist = [a + b for a, b in zip(hist + _empty()[len(hist):], delta)]
        rows_out.append(
            {
                "kind": key[0],
                "key": key[1],
                "n": sum(hist),
                "hist": json.dumps(hist),
                "floor": floor_from_hist(hist),
                "updated": ts,
            }
        )
    conn.executemany(
        """
        INSERT INTO nic_baseline (kind, key, n, hist, floor, updated)
        VALUES (:kind, :key, :n, :hist, :floor, :updated)
        ON CONFLICT(kind, key) DO UPDATE SET
            n = excluded.n, hist = excluded.hist, floor = excluded.floor, updated = excluded.updated
        """,
        rows_out,
    )
    return n


def load_baselines(conn: sqlite3.Connection, *, min_icao: int, min_type: int) -> dict[str, dict[str, int]]:
    """Mature baselines only: {"icao": {hex: floor}, "type": {code: floor}}."""
    out: dict[str, dict[str, int]] = {"icao": {}, "type": {}}
    for kind, minimum in (("icao", min_icao), ("type", min_type)):
        for r in conn.execute(
            "SELECT key, floor FROM nic_baseline WHERE kind = ? AND n >= ? AND floor IS NOT NULL", (kind, int(minimum))
        ).fetchall():
            out[kind][r["key"]] = int(r["floor"])
    return out


def lookup(baselines: dict[str, dict[str, int]] | None, obs: dict[str, Any]) -> tuple[str, int] | None:
    if not baselines:
        return None
    icao = str(obs.get("icao") or "").lower()
    if icao and icao in baselines.get("icao", {}):
        return "icao", baselines["icao"][icao]
    typ = str(obs.get("ac_type") or "").upper()
    if typ and typ in baselines.get("type", {}):
        return "type", baselines["type"][typ]
    return None


def baseline_stats(conn: sqlite3.Connection, *, min_icao: int, min_type: int) -> dict[str, Any]:
    def one(kind: str, minimum: int) -> dict[str, Any]:
        r = conn.execute(
            "SELECT COUNT(*) AS n, SUM(CASE WHEN n >= ? THEN 1 ELSE 0 END) AS mature, "
            "SUM(CASE WHEN n >= ? AND floor < 7 THEN 1 ELSE 0 END) AS low_floor FROM nic_baseline WHERE kind = ?",
            (minimum, minimum, kind),
        ).fetchone()
        return {"total": r["n"] or 0, "mature": r["mature"] or 0, "low_floor": r["low_floor"] or 0, "min_samples": minimum}

    return {"icao": one("icao", min_icao), "type": one("type", min_type)}
