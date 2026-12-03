"""Named coverage regions used in LÄGESSTATISTIK, reports and space weather.

Covers all of Sweden and the surrounding area: Norway, Finland, Denmark, the Baltic
states, the Polish coast, the Kaliningrad region and the whole Baltic Sea. Each region is
a sea area together with its coasts (aircraft over the coast count to the nearest sea).
"""

from __future__ import annotations

# (name, lat_min, lat_max, lon_min, lon_max) — first match wins.
_BOXES: tuple[tuple[str, float, float, float, float], ...] = (
    ("Finska viken", 59.2, 60.9, 22.5, 30.5),
    ("Ålands hav/Skärgårdshavet", 59.7, 60.5, 18.5, 22.5),
    ("Bottniska viken", 60.5, 66.0, 17.0, 25.5),
    ("Baltikum/Rigabukten", 55.6, 59.2, 20.8, 28.5),
    ("Kaliningrad/Gdańskbukten", 54.0, 55.6, 18.0, 22.9),
    ("Södra Östersjön/Polens kust", 53.8, 56.3, 12.8, 18.0),
    ("Gotland/Mellersta Östersjön", 56.3, 59.7, 16.3, 20.8),
    ("Skagerrak/Kattegat", 55.3, 59.5, 8.0, 12.8),
    ("Nordkalotten", 66.0, 71.5, 15.0, 32.0),
)

REGIONS = (
    "Skagerrak/Kattegat",
    "Södra Östersjön/Polens kust",
    "Kaliningrad/Gdańskbukten",
    "Gotland/Mellersta Östersjön",
    "Baltikum/Rigabukten",
    "Finska viken",
    "Ålands hav/Skärgårdshavet",
    "Bottniska viken",
    "Nordkalotten",
    "Norges kust",
    "Nordsjön",
    "Sverige (inland)",
    "Finland (inland)",
    "Danmark/Nordtyskland",
    "övrigt",
)


def region_of(lat: float, lon: float) -> str:
    if lat is None or lon is None:
        return "övrigt"
    lat, lon = float(lat), float(lon)
    if lat >= 63 and lon < 15 or (lat >= 59.5 and lon < 12) or (lat >= 58 and lon < 8):
        return "Norges kust"
    for name, a, b, c, d in _BOXES:
        if a <= lat < b and c <= lon < d:
            return name
    if lat < 58 and lon < 8.5:
        return "Nordsjön"
    if 53.0 <= lat < 55.3 and 8.0 <= lon < 12.8:
        return "Danmark/Nordtyskland"
    if 55.3 <= lat < 69.5 and 11.0 <= lon < 21.0:
        return "Sverige (inland)"
    if 60.9 <= lat < 70.5 and 21.0 <= lon < 32.0:
        return "Finland (inland)"
    return "övrigt"
