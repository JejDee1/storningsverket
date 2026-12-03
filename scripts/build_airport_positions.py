"""Build data/airports_nordic.csv from OurAirports (public domain).

Keeps aerodromes with an ICAO-style ident in SE/NO/DK/FI/EE/LV/LT/PL/DE coastal area so the
FLYGPLATSER (RADIO) layer can place any station Flygradio Live lists. Run by hand:

    python scripts/build_airport_positions.py
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import httpx

URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
OUT = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "data" / "airports_nordic.csv"
COUNTRIES = {"SE", "NO", "DK", "FI", "EE", "LV", "LT", "PL", "DE"}
TYPES = {"small_airport", "medium_airport", "large_airport"}
MILITARY_WORDS = ("air base", "flygflottilj", "military", "flygbas", "airbase", "air station")


def main() -> int:
    text = httpx.get(URL, timeout=60, headers={"User-Agent": "Storningsverket/Pejl m/26"}, follow_redirects=True).text
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        if r["iso_country"] not in COUNTRIES or r["type"] not in TYPES:
            continue
        lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
        if not (53.0 <= lat <= 71.5 and 3.5 <= lon <= 33.0):
            continue
        ident = (r["icao_code"] or r["gps_code"] or r["ident"]).strip().upper()
        if len(ident) != 4:
            continue
        name = r["name"].strip()
        mil = any(w in name.lower() for w in MILITARY_WORDS)
        rows.append({"icao": ident, "name": name, "lat": f"{lat:.5f}", "lon": f"{lon:.5f}",
                     "country": r["iso_country"], "type": r["type"].replace("_airport", ""), "military": "1" if mil else "0"})
    rows.sort(key=lambda x: x["icao"])
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} flygplatser -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
