"""Software-only GNSS-band inference from ADS-B/AIS patterns.

This cannot observe the RF spectrum. ADS-B position quality is typically
tied to the GNSS service the transponder uses for NIC — in civil aviation
that is almost always GPS L1 C/A (sometimes with SBAS on L1). L2, L5,
E5a and other bands are not visible in public ADS-B or AIS fields. See
docs/papers.md.
"""

from __future__ import annotations

from typing import Any


def infer_bands(
    *,
    n_adsb: int,
    n_adsb_degraded: int,
    n_ais: int = 0,
    n_ais_same_cells: int = 0,
    track_inconsistent: int = 0,
    n_high_nic_inconsistent: int = 0,
) -> dict[str, Any]:
    """Return a coarse band/spoofing hypothesis and a low-to-moderate confidence.

    Confidence is capped well below 1.0 because the data are not RF measurements.
    """
    reasons: list[str] = []
    label = "unknown"
    confidence = 0.0

    if n_adsb < 5:
        return {
            "label": "insufficient_data",
            "bands": [],
            "confidence": 0.0,
            "reasons": ["Färre än fem ADS-B-observationer; ingen bandhypotes."],
        }

    deg_frac = n_adsb_degraded / n_adsb
    if n_high_nic_inconsistent >= 3 or (track_inconsistent and n_adsb_degraded == 0):
        label = "spoofing_like"
        confidence = min(0.45, 0.2 + 0.05 * n_high_nic_inconsistent)
        reasons.append(
            "Positionsgeometri är inkonsistent medan NIC är hög eller inte degraderad. "
            "Det passar spoofing bättre än bredbandig jamming, men är inte ett RF-bevis."
        )
        return {"label": label, "bands": [], "confidence": round(confidence, 3), "reasons": reasons}

    if deg_frac >= 0.05 and n_adsb_degraded >= 3:
        label = "l1_likely"
        bands = ["L1"]
        # Base confidence from fraction, hard cap: we cannot see other bands.
        confidence = min(0.55, 0.25 + 0.5 * min(1.0, deg_frac))
        reasons.append(
            "Degraderad NIC/NACp i ADS-B är förenligt med störning på den tjänst transpondern "
            "använder för position — i civilt ADS-B i praktiken GPS L1 C/A (ev. SBAS på L1). "
            "L2/L5/E5 kan inte uteslutas eller bekräftas från dessa fält."
        )
        if n_ais_same_cells >= 3:
            confidence = min(0.58, confidence + 0.08)
            reasons.append(
                "AIS-rapporter i samma område samtidigt ger svagt stöd för ett geografiskt "
                "område med L1-typisk påverkan (civil AIS är typiskt GPS L1), men mottagare och "
                "täckning skiljer sig från ADS-B."
            )
        elif n_ais >= 10 and n_ais_same_cells == 0:
            reasons.append(
                "AIS i närområdet saknar motsvarande anomali. Det sänker inte L1-hypotesen "
                "särskilt — täckning och uppdatering skiljer sig — och ger inte heller en annan bandslutsats."
            )
            confidence = max(0.2, confidence - 0.05)
        return {"label": label, "bands": bands, "confidence": round(confidence, 3), "reasons": reasons}

    reasons.append("Ingen tydlig NIC-degradering i underlaget.")
    return {"label": "no_degradation", "bands": [], "confidence": 0.15, "reasons": reasons}
