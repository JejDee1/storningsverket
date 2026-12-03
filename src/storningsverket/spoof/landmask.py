"""Coarse land/water test for the Nordic–Baltic coverage area (F1 vessel-on-land).

Water is modelled as generous polygons (sea + the large lakes) so a ship in a
harbour or archipelago is not flagged. A point is treated as on land only when
it is clearly inland — not inside a water polygon (including a ~2 km fringe).
This is a spoofing hint, not a nautical chart.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

# Rings are (lat, lon). They need not be closed.
# Slightly oversized on purpose so coastal AIS (ports, skerries) stays "water".

_BALTIC = [  # Baltic + Gulf of Finland/Riga + Bothnian Sea/Bay + Øresund.
    # Western edge follows the Swedish south and east coasts (not across inland Sweden).
    (55.38, 12.65),  # Falsterbo
    (55.42, 13.82),  # Ystad
    (55.55, 14.35),  # Simrishamn
    (56.00, 14.70), (56.16, 15.00), (56.16, 15.60),  # Blekinge / Karlskrona
    (56.40, 16.00), (56.66, 16.30),  # Kalmar sound (mainland shore)
    (57.00, 16.45), (57.26, 16.45), (57.76, 16.64),  # Oskarshamn, Västervik
    (58.20, 16.90), (58.67, 17.05),  # Oxelösund
    (58.90, 17.90), (59.15, 18.05), (59.32, 18.02),  # Nynäshamn – Stockholm inlet
    (59.45, 18.40), (59.76, 18.70),  # Vaxholm, Norrtälje
    (60.15, 18.65), (60.35, 18.45), (60.68, 17.20),  # Öregrund, Gävle
    (61.20, 17.15), (62.39, 17.35), (62.90, 17.95),  # Sundsvall, Härnösand
    (63.30, 19.20), (63.83, 20.25), (64.50, 21.30),  # Umeå
    (64.75, 21.15), (65.20, 21.50), (65.58, 22.15), (65.83, 24.13),  # Luleå, Haparanda
    (65.80, 24.20), (65.70, 25.20), (65.40, 25.40), (65.00, 24.80),
    (64.20, 23.60), (63.50, 22.40), (62.80, 21.20), (62.20, 21.20),
    (61.60, 21.40), (61.00, 21.20), (60.40, 21.80), (60.20, 22.40),
    (60.00, 22.80), (59.80, 22.90), (60.20, 24.80), (60.40, 26.40),
    (60.50, 27.80), (60.40, 28.60), (60.10, 29.40), (59.80, 30.20),
    (59.40, 29.00), (59.20, 27.80), (59.40, 27.00), (59.50, 25.40),
    (59.40, 24.00), (59.20, 23.40), (58.80, 23.20), (58.20, 24.20),
    (57.60, 24.20), (57.20, 24.00), (56.80, 23.20), (56.40, 21.00),
    (56.00, 21.00), (55.70, 20.80), (55.30, 20.40), (54.80, 19.80),
    (54.40, 19.40), (54.20, 18.80), (54.30, 18.00), (54.20, 16.80),
    (54.20, 15.20), (54.00, 14.20), (53.80, 14.20), (53.70, 13.20),
    (54.00, 12.20), (54.20, 12.00), (54.50, 12.20), (54.80, 12.55),
    (55.00, 12.55), (55.20, 12.60),  # south of Skåne / south Øresund (Danish side)
    (55.40, 12.60), (55.60, 12.65), (55.85, 12.60), (56.05, 12.55),  # Øresund
    (56.05, 12.75),  # Helsingborg side, then south to Falsterbo along Swedish Øresund
    (55.85, 12.85), (55.70, 13.05), (55.60, 13.08), (55.55, 12.90), (55.38, 12.65),
]

_SKAGERRAK_KATTEGAT_NORTHSEA = [
    (53.20, 4.00), (53.40, 4.80), (53.80, 6.20), (54.20, 7.40),
    (54.80, 7.80), (55.40, 7.60), (56.20, 7.20), (57.00, 6.80),
    (57.80, 6.50), (58.40, 5.80), (58.90, 5.20), (59.40, 4.80),
    (60.00, 4.60), (60.60, 4.80), (61.20, 4.70), (62.00, 5.00),
    (62.80, 6.00), (63.50, 7.20), (64.20, 8.80), (64.80, 10.20),
    (65.40, 11.60), (66.00, 12.60), (66.40, 13.40), (67.00, 14.20),
    (68.00, 14.80), (69.00, 16.20), (69.60, 18.00), (70.20, 19.70),
    (71.00, 23.00), (71.20, 25.50), (71.10, 28.00), (70.70, 30.50),
    (70.20, 31.50), (69.80, 30.80), (69.50, 29.50),
    # return along a modest inner-fjord margin (not across Sweden)
    (69.70, 23.00), (69.20, 20.20), (68.70, 17.80), (68.10, 16.20),
    (67.40, 15.40), (66.70, 13.80), (66.00, 12.80), (65.30, 12.10),
    (64.50, 11.00), (63.70, 10.20), (62.90, 9.60), (62.20, 8.80),
    (61.50, 7.80), (60.80, 7.40), (60.20, 6.80), (59.70, 7.20),
    (59.30, 8.40), (59.10, 9.40), (59.00, 10.20),  # approach Oslofjord
    (59.95, 10.45), (59.95, 10.80), (59.70, 10.70), (59.40, 10.55),  # Oslofjord
    (59.10, 11.05), (58.90, 11.15),  # Strömstad
    (58.50, 11.25), (58.35, 11.40),  # Bohuslän
    (57.85, 11.55), (57.72, 11.85), (57.68, 12.02),  # Göteborg harbour / älv
    (57.45, 12.10), (57.10, 12.22),  # Onsala, Varberg (Fotskäl 12.48 stays inland)
    (56.65, 12.80), (56.30, 12.85), (56.05, 12.70),  # Halmstad, Båstad, Helsingborg
    (55.85, 12.70), (55.70, 13.05), (55.60, 13.10),  # Øresund / Malmö roadstead
    (55.50, 12.60), (55.20, 12.40), (54.80, 12.30), (54.40, 11.80),
    (54.00, 10.80), (53.60, 9.80), (53.30, 8.50), (53.10, 7.00),
    (53.20, 5.50), (53.20, 4.00),
]

# Large lakes (AIS on these is legitimate).
_VANERN = [
    (58.30, 12.35), (58.50, 12.40), (58.75, 12.55), (59.05, 12.70),
    (59.25, 13.05), (59.40, 13.40), (59.45, 13.80), (59.20, 14.15),
    (58.90, 14.20), (58.65, 13.95), (58.40, 13.70), (58.25, 13.20),
    (58.22, 12.70), (58.30, 12.35),
]
_VATTERN = [
    (57.75, 14.10), (57.72, 14.20), (58.05, 14.25), (58.40, 14.40), (58.75, 14.55),
    (58.90, 14.70), (58.85, 15.05), (58.50, 15.05), (58.10, 14.85),
    (57.80, 14.55), (57.70, 14.30), (57.72, 14.20),
]
_MALAREN = [
    (59.25, 16.00), (59.45, 16.05), (59.60, 16.40), (59.62, 16.90),
    (59.58, 17.30), (59.50, 17.70), (59.40, 18.15), (59.28, 18.20),
    (59.22, 17.80), (59.28, 17.30), (59.25, 16.70), (59.22, 16.20),
    (59.25, 16.00),
]
_HJALMAREN = [
    (59.10, 15.35), (59.28, 15.45), (59.32, 15.85), (59.22, 16.00),
    (59.10, 15.85), (59.05, 15.50), (59.10, 15.35),
]
_STORSJON = [
    (62.85, 14.20), (63.25, 14.30), (63.35, 14.70), (63.15, 14.85),
    (62.90, 14.65), (62.80, 14.35), (62.85, 14.20),
]
_SILJAN = [
    (60.75, 14.70), (61.10, 14.60), (61.15, 14.95), (60.90, 15.15),
    (60.70, 14.95), (60.75, 14.70),
]
# Rough Saimaa / Päijänne / Inari so Finnish lake traffic is not "on land".
_SAIMAA = [
    (61.05, 27.60), (61.40, 27.70), (62.00, 28.40), (62.50, 29.20),
    (62.80, 29.80), (62.60, 30.20), (62.10, 29.80), (61.50, 29.20),
    (61.15, 28.40), (61.00, 28.00), (61.05, 27.60),
]
_PAIJANNE = [
    (61.00, 25.30), (61.40, 25.30), (61.80, 25.40), (62.10, 25.60),
    (62.15, 25.90), (61.70, 25.85), (61.20, 25.70), (60.95, 25.50),
    (61.00, 25.30),
]
_INARI = [
    (68.70, 26.80), (69.20, 27.00), (69.40, 27.80), (69.10, 28.40),
    (68.75, 28.10), (68.60, 27.40), (68.70, 26.80),
]

WATER: tuple[list[tuple[float, float]], ...] = (
    _BALTIC,
    _SKAGERRAK_KATTEGAT_NORTHSEA,
    _VANERN,
    _VATTERN,
    _MALAREN,
    _HJALMAREN,
    _STORSJON,
    _SILJAN,
    _SAIMAA,
    _PAIJANNE,
    _INARI,
)

# Degrees of fringe counted as water / coast (~2 km at 60 N is ~0.036° lon, 0.018° lat).
DEFAULT_FRINGE_KM = 2.0


def _in_ring(lat: float, lon: float, ring: Sequence[tuple[float, float]]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        y1, x1 = ring[i]
        y2, x2 = ring[(i + 1) % n]
        if (x1 > lon) == (x2 > lon):
            continue
        denom = x2 - x1
        if denom == 0:
            continue
        y_at = y1 + (lon - x1) * (y2 - y1) / denom
        if y_at > lat:
            inside = not inside
    return inside


def in_water(lat: float, lon: float, *, fringe_km: float = DEFAULT_FRINGE_KM) -> bool:
    """True if the point is at sea, in a listed lake, or within ``fringe_km`` of one."""
    if any(_in_ring(lat, lon, ring) for ring in WATER):
        return True
    if fringe_km and fringe_km > 0:
        # Four-point sample around the position (cheap fringe).
        dlat = fringe_km / 110.574
        dlon = fringe_km / (111.320 * max(0.2, math.cos(math.radians(lat))))
        for dya, dxa in ((dlat, 0.0), (-dlat, 0.0), (0.0, dlon), (0.0, -dlon)):
            if any(_in_ring(lat + dya, lon + dxa, ring) for ring in WATER):
                return True
    return False


def on_land(lat: float, lon: float, *, fringe_km: float = DEFAULT_FRINGE_KM) -> bool:
    """True when the position is clearly inland in the coverage area."""
    if lat < 53.0 or lat > 72.0 or lon < 4.0 or lon > 32.5:
        # Outside the modelled area: do not claim "on land".
        return False
    return not in_water(lat, lon, fringe_km=fringe_km)
