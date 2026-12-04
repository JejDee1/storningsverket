"""Airports always shown on the base map besides the Flygradio Live stations.

Sweden: every airport with scheduled traffic plus the main military bases. Surroundings: the
main airports in Norway, Finland, Denmark, the Baltics, Poland, Kaliningrad and Åland.
Positions/names come from OurAirports (public domain), see data/airports_nordic.csv; frequencies
for airports without a stream come from OurAirports airport-frequencies (data/airport_freqs.csv).
Kinds: civil, militär (military only) or gemensam (joint civil/military).
"""
from __future__ import annotations

SWEDEN = {
    # scheduled traffic
    "ESSA": "civil", "ESSB": "civil", "ESGG": "civil", "ESMS": "civil", "ESSV": "civil", "ESPA": "gemensam",
    "ESNU": "civil", "ESNQ": "civil", "ESNO": "civil", "ESNS": "civil", "ESNN": "civil", "ESOE": "civil",
    "ESOW": "civil", "ESKN": "civil", "ESSP": "civil", "ESMQ": "civil", "ESMX": "civil", "ESMK": "civil",
    "ESDF": "gemensam", "ESGJ": "civil", "ESGT": "civil", "ESOK": "civil", "ESSD": "civil", "ESKM": "civil",
    "ESUP": "civil", "ESNG": "civil", "ESNZ": "civil", "ESNK": "civil", "ESNV": "civil", "ESNX": "civil",
    "ESUT": "civil", "ESNL": "civil", "ESND": "civil", "ESMT": "civil", "ESTA": "civil", "ESKS": "civil",
    "ESOH": "civil", "ESST": "civil", "ESSL": "civil",
    # military
    "ESIB": "militär", "ESCF": "militär", "ESIA": "militär", "ESCM": "militär", "ESPE": "militär", "ESNJ": "militär",
}
REGION = {
    # Norway
    "ENGM": "civil", "ENBR": "civil", "ENZV": "civil", "ENVA": "gemensam", "ENTC": "civil", "ENBO": "gemensam",
    "ENKR": "civil", "ENAT": "civil", "ENEV": "gemensam", "ENTO": "civil", "ENCN": "civil", "ENHD": "civil",
    "ENAL": "civil", "ENML": "civil", "ENKB": "civil", "ENRY": "gemensam", "ENAN": "militär", "ENDU": "gemensam",
    "ENOL": "militär",
    # Finland incl. Åland
    "EFHK": "civil", "EFTP": "gemensam", "EFOU": "civil", "EFRO": "gemensam", "EFTU": "civil", "EFMA": "civil",
    "EFKU": "gemensam", "EFJY": "gemensam", "EFVA": "civil", "EFKT": "civil", "EFIV": "civil", "EFKS": "civil",
    "EFJO": "civil", "EFLP": "civil", "EFPO": "civil", "EFKK": "civil", "EFHA": "militär",
    # Denmark
    "EKCH": "civil", "EKBI": "civil", "EKAH": "civil", "EKYT": "gemensam", "EKRN": "civil", "EKKA": "gemensam",
    "EKSP": "militär", "EKOD": "civil", "EKEB": "civil",
    # Baltics
    "EETN": "civil", "EETU": "civil", "EEEI": "militär", "EVRA": "civil", "EVLA": "civil", "EVGA": "militär",
    "EYVI": "civil", "EYKA": "civil", "EYPA": "civil", "EYSA": "gemensam",
    # Poland
    "EPWA": "civil", "EPGD": "civil", "EPKK": "civil", "EPSC": "civil", "EPPO": "civil", "EPWR": "civil",
    "EPKT": "civil", "EPMO": "civil", "EPBY": "civil", "EPSY": "civil", "EPRZ": "civil", "EPLB": "civil",
    "EPLL": "civil", "EPMM": "militär", "EPMB": "militär", "EPKS": "militär", "EPLK": "militär",
    # Kaliningrad
    "UMKK": "civil",
}
MAJOR: dict[str, str] = {**SWEDEN, **REGION}
