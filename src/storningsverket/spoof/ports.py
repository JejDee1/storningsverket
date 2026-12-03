"""Ports and anchorages in the Nordic/Baltic area (F1 false-alarm filter).

Ships at quay or at anchor legitimately sit close together, and the coarse
landmask cannot resolve quays, so vessel-spoof checks ignore positions inside
these circles. Radii are generous on purpose: the cost of missing a spoof
inside a harbour is lower than flooding LARM with moored ships.
"""

from __future__ import annotations

from storningsverket.geo import haversine_m

# name, lat, lon, radius_km
PORTS: tuple[tuple[str, float, float, float], ...] = (
    # Sverige
    ("Göteborg", 57.69, 11.86, 9.0),
    ("Göteborg ankring Vinga", 57.63, 11.62, 5.0),
    ("Varberg", 57.11, 12.24, 3.0),
    ("Halmstad", 56.66, 12.84, 3.0),
    ("Helsingborg", 56.04, 12.69, 4.0),
    ("Landskrona", 55.87, 12.82, 3.0),
    ("Malmö", 55.62, 12.98, 6.0),
    ("Trelleborg", 55.37, 13.15, 3.0),
    ("Ystad", 55.43, 13.83, 3.0),
    ("Karlshamn", 56.16, 14.86, 3.0),
    ("Karlskrona", 56.16, 15.59, 5.0),
    ("Kalmar", 56.66, 16.37, 3.0),
    ("Oskarshamn", 57.26, 16.47, 3.0),
    ("Visby", 57.64, 18.29, 3.0),
    ("Slite", 57.70, 18.81, 3.0),
    ("Norrköping", 58.61, 16.25, 6.0),
    ("Oxelösund", 58.66, 17.11, 4.0),
    ("Nynäshamn", 58.90, 17.95, 4.0),
    ("Södertälje", 59.19, 17.63, 4.0),
    ("Stockholm", 59.33, 18.09, 9.0),
    ("Kapellskär", 59.72, 19.07, 3.0),
    ("Hargshamn", 60.17, 18.47, 3.0),
    ("Gävle", 60.69, 17.21, 5.0),
    ("Söderhamn", 61.30, 17.10, 4.0),
    ("Hudiksvall", 61.73, 17.13, 4.0),
    ("Sundsvall", 62.39, 17.32, 6.0),
    ("Härnösand", 62.63, 17.94, 3.0),
    ("Örnsköldsvik", 63.28, 18.72, 4.0),
    ("Umeå/Holmsund", 63.69, 20.34, 5.0),
    ("Skellefteå", 64.68, 21.25, 4.0),
    ("Piteå", 65.31, 21.49, 4.0),
    ("Luleå", 65.58, 22.18, 6.0),
    ("Uddevalla", 58.35, 11.92, 3.0),
    ("Lysekil", 58.27, 11.43, 3.0),
    ("Strömstad", 58.94, 11.17, 3.0),
    ("Vänersborg/Trollhättan", 58.38, 12.32, 4.0),
    ("Lidköping", 58.51, 13.16, 3.0),
    ("Karlstad", 59.37, 13.50, 4.0),
    # Norge
    ("Oslo", 59.90, 10.74, 7.0),
    ("Moss", 59.43, 10.66, 3.0),
    ("Fredrikstad", 59.21, 10.94, 4.0),
    ("Larvik", 59.04, 10.04, 3.0),
    ("Kristiansand", 58.14, 7.99, 4.0),
    ("Stavanger", 58.97, 5.73, 6.0),
    ("Bergen", 60.40, 5.31, 7.0),
    ("Ålesund", 62.47, 6.15, 4.0),
    ("Trondheim", 63.44, 10.40, 5.0),
    ("Bodø", 67.29, 14.39, 4.0),
    ("Narvik", 68.43, 17.41, 4.0),
    ("Tromsø", 69.65, 18.96, 5.0),
    ("Hammerfest", 70.66, 23.68, 4.0),
    ("Kirkenes", 69.73, 30.05, 4.0),
    # Danmark
    ("København", 55.69, 12.60, 7.0),
    ("Aarhus", 56.15, 10.23, 5.0),
    ("Frederikshavn", 57.44, 10.55, 4.0),
    ("Skagen", 57.72, 10.59, 3.0),
    ("Esbjerg", 55.47, 8.44, 4.0),
    ("Fredericia", 55.56, 9.75, 4.0),
    ("Rønne", 55.10, 14.69, 3.0),
    ("Skagen ankring", 57.80, 10.75, 8.0),
    ("Køge Bugt ankring", 55.45, 12.30, 6.0),
    # Finland, Baltikum, Polen, Tyskland, Ryssland
    ("Helsingfors", 60.16, 24.95, 7.0),
    ("Kotka/Hamina", 60.50, 27.05, 6.0),
    ("Åbo", 60.44, 22.22, 5.0),
    ("Mariehamn", 60.09, 19.93, 3.0),
    ("Raumo", 61.13, 21.46, 3.0),
    ("Uleåborg", 65.01, 25.42, 5.0),
    ("Vasa", 63.08, 21.57, 4.0),
    ("Tallinn", 59.45, 24.75, 7.0),
    ("Muuga", 59.50, 25.00, 4.0),
    ("Riga", 57.00, 24.08, 7.0),
    ("Ventspils", 57.40, 21.55, 4.0),
    ("Liepāja", 56.52, 21.00, 4.0),
    ("Klaipėda", 55.70, 21.12, 6.0),
    ("Gdańsk/Gdynia", 54.47, 18.65, 10.0),
    ("Szczecin/Świnoujście", 53.90, 14.27, 8.0),
    ("Rostock", 54.15, 12.10, 5.0),
    ("Kiel", 54.35, 10.17, 6.0),
    ("Lübeck/Travemünde", 53.95, 10.87, 5.0),
    ("Sankt Petersburg", 59.90, 30.15, 15.0),
    ("Ust-Luga/Primorsk", 59.85, 28.35, 15.0),
    ("Kaliningrad/Baltijsk", 54.65, 20.10, 12.0),
    ("Sankt Petersburg hamn", 59.88, 30.21, 8.0),
    ("Kronstadt", 59.99, 29.77, 6.0),
    ("Primorsk", 60.35, 28.67, 4.0),
    ("Vysotsk", 60.62, 28.57, 4.0),
    ("Hamina", 60.55, 27.20, 4.0),
    ("Kotka Mussalo", 60.44, 26.90, 4.0),
    ("Paldiski", 59.35, 24.06, 4.0),
    ("Sillamäe", 59.42, 27.73, 3.0),
    ("Kunda", 59.52, 26.53, 3.0),
    ("Hallstavik", 60.06, 18.60, 3.0),
    ("Öregrund", 60.34, 18.44, 2.0),
    ("Norrtälje", 59.76, 18.70, 3.0),
    ("Iggesund", 61.64, 17.08, 3.0),
    ("Skutskär", 60.64, 17.42, 3.0),
    ("Västerås", 59.60, 16.53, 4.0),
    ("Köping", 59.50, 16.00, 3.0),
    ("Wallhamn", 58.01, 11.70, 2.0),
    ("Stenungsund", 58.07, 11.82, 3.0),
    ("Husum", 63.33, 19.16, 3.0),
)


def port_at(lat: float, lon: float, *, margin_km: float = 0.0) -> str | None:
    """Name of the port/anchorage whose circle contains (lat, lon), else None."""
    for name, plat, plon, r in PORTS:
        if abs(lat - plat) > 0.4 or abs(lon - plon) > 0.8:
            continue
        if haversine_m(lat, lon, plat, plon) <= (r + margin_km) * 1000.0:
            return name
    return None


def in_port(lat: float, lon: float) -> bool:
    return port_at(lat, lon) is not None


# AIS navigational status codes for ships that are expected to sit still.
STATIONARY_NAV_STAT = {1, 5, 6}  # at anchor, moored, aground


def is_ship_mmsi(mmsi: str | int | None) -> bool:
    """True for ordinary ship station MMSIs (MID 2xx–7xx, nine digits).

    Excludes coast/base stations (00…), group calls (0…), SAR aircraft (111…),
    AtoN (99…), craft associated with a parent ship (98…) and SART/MOB/EPIRB (97…).
    """
    s = str(mmsi or "").strip()
    if len(s) != 9 or not s.isdigit():
        return False
    return s[0] in "234567"
