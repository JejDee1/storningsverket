"""Event confidence in [0, 1]. The formula is ours; it is not from a paper.

See docs/confidence.md for the exact terms and caps.
"""

from __future__ import annotations

from typing import Any

from storningsverket.geo import haversine_m


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def score_confidence(
    *,
    n_degraded: int = 0,
    n_red_hex: int = 0,
    n_yellow_hex: int = 0,
    horizon: dict[str, Any] | None = None,
    nls: dict[str, Any] | None = None,
    n_notam_hits: int = 0,
    ew_confidence: float = 0.0,
    quiet_24h: bool = False,
    hours_since_alert: float | None = None,
    cross_source: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sample = _clip((n_degraded / 20.0) * 0.7 + (n_red_hex / 3.0) * 0.3 + (n_yellow_hex / 6.0) * 0.1)
    agree = 0.0
    agree_note = "Ingen lokalisering."
    if horizon and nls and horizon.get("lat") is not None and nls.get("lat") is not None:
        d_km = haversine_m(horizon["lat"], horizon["lon"], nls["lat"], nls["lon"]) / 1000.0
        if d_km <= 30:
            agree, agree_note = 1.0, f"Horisont och NLS inom {d_km:.1f} km."
        elif d_km <= 80:
            agree, agree_note = 0.5, f"Horisont och NLS {d_km:.1f} km isär."
        else:
            agree, agree_note = 0.1, f"Horisont och NLS avviker ({d_km:.1f} km)."
    elif horizon or nls:
        agree, agree_note = 0.35, "Bara en lokaliseringsmetod gav svar."

    notam = 1.0 if n_notam_hits else 0.0
    ew = _clip(float(ew_confidence))
    if quiet_24h:
        persist = 0.0
        persist_note = "Tyst minst 24 h — händelsekonfidens sänks."
    elif hours_since_alert is None:
        persist = 0.5 if (n_red_hex or n_degraded) else 0.0
        persist_note = "Ingen historik om varaktighet."
    else:
        persist = 0.0 if hours_since_alert >= 24 else _clip(1.0 - hours_since_alert / 24.0)
        persist_note = f"{hours_since_alert:.1f} h sedan senaste röda/gula hex."

    score = 0.25 * sample + 0.25 * agree + 0.20 * notam + 0.15 * ew + 0.15 * persist
    score = _clip(score)
    # A lone weak NIC without corroboration stays modest.
    if n_degraded < 3 and n_red_hex == 0 and n_notam_hits == 0:
        score = min(score, 0.25)
    # Cross-source validation (adsb.fi vs adsb.lol): multiplicative, so an
    # unchecked snapshot keeps its score and a disputed one is pulled down.
    xs_ratio = (cross_source or {}).get("ratio")
    xs_note = "Ingen korsvalidering i denna hämtning."
    xs_factor = 1.0
    if xs_ratio is not None:
        xs_factor = 0.5 + 0.5 * _clip(float(xs_ratio))
        score = _clip(score * xs_factor)
        xs_note = (
            f"Korsvalidering: {cross_source.get('n_confirmed')} av {cross_source.get('n_checked')} "
            f"degraderade bekräftade av andra källan (faktor {xs_factor:.2f})."
        )
    return {
        "confidence": round(score, 3),
        "terms": {
            "sample": round(sample, 3),
            "method_agreement": round(agree, 3),
            "notam": round(notam, 3),
            "ew": round(ew, 3),
            "persistence": round(persist, 3),
            "cross_source": round(float(xs_ratio), 3) if xs_ratio is not None else None,
        },
        "cross_source_factor": round(xs_factor, 3),
        "notes": [agree_note, persist_note, xs_note],
        "formula": (
            "(0.25*sample + 0.25*method_agreement + 0.20*notam + 0.15*ew + 0.15*persistence, clipped to [0,1])"
            " * (0.5 + 0.5*cross_source if cross-checked)"
        ),
    }
