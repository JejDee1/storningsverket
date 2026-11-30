"""Coarse EW / jammer-class labels from observed ADS-B patterns.

This classifies *signatures in public surveillance data*, not a method
to design or operate a jammer. Labels are deliberately coarse.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def classify_ew(aircraft: list[dict[str, Any]]) -> dict[str, Any]:
    usable = [a for a in aircraft if a.get("icao") and a.get("nic") is not None and not a.get("excluded_reason")]
    n = len(usable)
    n_deg = sum(1 for a in usable if a.get("degraded"))
    if n < 5:
        return {"label": "insufficient_data", "confidence": 0.0, "reasons": ["För få observationer."], "n": n}

    by_icao: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in usable:
        by_icao[str(a["icao"])].append(a)

    flap = 0
    for rows in by_icao.values():
        rows = sorted(rows, key=lambda r: r.get("ts") or "")
        flips = 0
        prev = None
        for r in rows:
            bad = bool(r.get("degraded"))
            if prev is not None and bad != prev:
                flips += 1
            prev = bad
        if flips >= 2:
            flap += 1

    # crude jump: same ICAO, high NIC, large implied distance in one snapshot is not
    # available; we only see one row per icao in a snapshot. Use flagged field if present.
    n_inconsistent = sum(1 for a in usable if a.get("track_inconsistent") and not a.get("degraded"))

    reasons: list[str] = []
    if n_inconsistent >= 3:
        return {
            "label": "spoof_like",
            "confidence": min(0.5, 0.2 + 0.05 * n_inconsistent),
            "reasons": [
                "Flera spår med hög NIC men inkonsistent geometri. Spoofing-liknande signatur, inte en RF-klass."
            ],
            "n": n,
            "n_degraded": n_deg,
        }
    if flap >= 3 and n_deg:
        return {
            "label": "intermittent",
            "confidence": min(0.5, 0.2 + 0.05 * flap),
            "reasons": [
                "Samma luftfartyg växlar mellan degraderad och normal NIC flera gånger. "
                "Förenligt med intermittenta förhållanden eller rörelse i randzonen, inte en bevisad pulssignatur."
            ],
            "n": n,
            "n_degraded": n_deg,
        }
    frac = n_deg / n
    if n_deg >= 5 and frac >= 0.08:
        return {
            "label": "wide_area_degradation",
            "confidence": min(0.55, 0.25 + 0.4 * min(1.0, frac)),
            "reasons": [
                "Flera luftfartyg i området rapporterar samtidig låg NIC/NACp med i övrigt rimliga positioner. "
                "Förenligt med områdesstörning (jamming-liknande i ADS-B-data), inte en identifierad sändartyp."
            ],
            "n": n,
            "n_degraded": n_deg,
        }
    if n_deg:
        return {
            "label": "sparse_degradation",
            "confidence": 0.2,
            "reasons": ["Enstaka degraderade rapporter; för tunt för en klass."],
            "n": n,
            "n_degraded": n_deg,
        }
    reasons.append("Ingen NIC-degradering i snapshoten.")
    return {"label": "nominal", "confidence": 0.2, "reasons": reasons, "n": n, "n_degraded": 0}
