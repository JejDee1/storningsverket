"""Build data/airports_nordic.csv and data/airport_freqs.csv from OurAirports (public domain).

Keeps aerodromes with an ICAO-style ident in SE/NO/DK/FI/EE/LV/LT/PL/DE coastal area so the
FLYGPLATSER layer can place any station Flygradio Live lists, plus every airport in
storningsverket.radio.major (also outside that box, e.g. Warszawa, Kraków, Kaliningrad).
Frequencies are kept for those airports and the Flygradio Live ones. Run by hand:

    python scripts/build_airport_positions.py
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

import httpx

URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "storningsverket" / "data" / "airports_nordic.csv"
FREQ_URL = "https://davidmegginson.github.io/ourairports-data/airport-frequencies.csv"
FREQ_OUT = ROOT / "src" / "storningsverket" / "data" / "airport_freqs.csv"
sys.path.insert(0, str(ROOT / "src"))
from storningsverket.radio.major import MAJOR  # noqa: E402
COUNTRIES = {"SE", "NO", "DK", "FI", "EE", "LV", "LT", "PL", "DE"}
TYPES = {"small_airport", "medium_airport", "large_airport"}
MILITARY_WORDS = ("air base", "flygflottilj", "military", "flygbas", "airbase", "air station")


def main() -> int:
    text = httpx.get(URL, timeout=60, headers={"User-Agent": "Storningsverket/Pejl m/26"}, follow_redirects=True).text
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        ident = (r["icao_code"] or r["gps_code"] or r["ident"]).strip().upper()
        lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
        if ident not in MAJOR:
            if r["iso_country"] not in COUNTRIES or r["type"] not in TYPES:
                continue
            if not (53.0 <= lat <= 71.5 and 3.5 <= lon <= 33.0):
                continue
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
    missing = sorted(set(MAJOR) - {r["icao"] for r in rows})
    if missing:
        print("SAKNAS i OurAirports:", ", ".join(missing))
    # frequencies for the major airports (shown in the målruta when there is no stream)
    ftext = httpx.get(FREQ_URL, timeout=60, headers={"User-Agent": "Storningsverket/Pejl m/26"}, follow_redirects=True).text
    frows = []
    for r in csv.DictReader(io.StringIO(ftext)):
        ident = r["airport_ident"].strip().upper()
        if ident in MAJOR and r["frequency_mhz"]:
            try:
                mhz = float(r["frequency_mhz"])
            except ValueError:
                continue
            if 108.0 <= mhz <= 137.0:  # VHF air band only
                frows.append({"icao": ident, "type": r["type"].strip().upper(), "description": r["description"].strip(), "mhz": f"{mhz:.3f}"})
    frows.sort(key=lambda x: (x["icao"], x["type"], x["mhz"]))
    with FREQ_OUT.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["icao", "type", "description", "mhz"])
        w.writeheader()
        w.writerows(frows)
    print(f"{len(frows)} frekvenser -> {FREQ_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
