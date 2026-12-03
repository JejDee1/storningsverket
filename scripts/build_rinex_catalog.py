"""Build data/rinex_stations.csv: every EUREF/IGS NRT hourly station (BKG) in the
Nordic/Baltic box, coordinates from each file header (HTTP Range, first 6 kB only).

    python scripts/build_rinex_catalog.py [--hour-dir URL]
"""
from __future__ import annotations

import csv
import math
import re
import sys
import time
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

BASE = "https://igs.bkg.bund.de/root_ftp/EUREF/nrt"
BOX = (53.0, 71.5, 3.5, 33.0)  # lat min/max, lon min/max
OUT = Path(__file__).resolve().parents[1] / "src" / "storningsverket" / "data" / "rinex_stations.csv"
COUNTRY = {"SWE": ("SE", "Sverige"), "NOR": ("NO", "Norge"), "FIN": ("FI", "Finland"), "DNK": ("DK", "Danmark"),
           "EST": ("EE", "Estland"), "LVA": ("LV", "Lettland"), "LTU": ("LT", "Litauen"), "POL": ("PL", "Polen"),
           "RUS": ("RU", "Ryssland"), "DEU": ("DE", "Tyskland"), "NLD": ("NL", "Nederländerna"), "GBR": ("GB", "Storbritannien"),
           "FRO": ("FO", "Färöarna"), "BLR": ("BY", "Belarus"), "ISL": ("IS", "Island"), "SJM": ("SJ", "Svalbard")}


def ecef_to_geo(x: float, y: float, z: float) -> tuple[float, float, float]:
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(6):
        n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - e2 * n / (n + h)))
    return math.degrees(lat), math.degrees(lon), h


def main() -> int:
    http = httpx.Client(timeout=30, headers={"User-Agent": "Storningsverket/Pejl m/26 (EUREF NRT SNR)"})
    now = datetime.now(timezone.utc)
    names: list[str] = []
    hour_url = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--hour-dir" else ""
    for back in range(1, 4):
        if hour_url:
            break
        h = now - timedelta(hours=back)
        hour_url = f"{BASE}/{h:%j}/{h:%H}/"
        names = re.findall(r'href="([A-Z0-9]{9}_[RSU]_\d{11}_01H_30S_MO\.crx\.gz)"', http.get(hour_url).text)
        if len(names) > 100:
            break
        hour_url = ""
    if not names:
        names = re.findall(r'href="([A-Z0-9]{9}_[RSU]_\d{11}_01H_30S_MO\.crx\.gz)"', http.get(hour_url).text)
    old = {}
    if OUT.exists():
        with OUT.open(encoding="utf-8") as fh:
            old = {r["id"]: r for r in csv.DictReader(fh)}
    rows = []
    for name in names:
        try:
            r = http.get(hour_url + name, headers={"Range": "bytes=0-6000"})
            txt = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(r.content).decode("ascii", "replace")
        except Exception as exc:  # noqa: BLE001
            print("skip", name, type(exc).__name__)
            continue
        xyz = next((ln for ln in txt.splitlines() if "APPROX POSITION XYZ" in ln), None)
        if not xyz:
            continue
        x, y, z = (float(v) for v in xyz[:60].split()[:3])
        if not (x or y or z):
            continue
        lat, lon, hgt = ecef_to_geo(x, y, z)
        if not (BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]):
            continue
        sid, ccc = name[:4], name[6:9]
        cc, cname = COUNTRY.get(ccc, (ccc[:2], ccc))
        prev = old.get(sid) or {}
        rows.append({"id": sid, "name": prev.get("name") or sid, "network": "EUREF", "lat": f"{lat:.4f}", "lon": f"{lon:.4f}",
                     "country": cc, "nrt": name[:9], "region": cname, "height_m": f"{hgt:.0f}"})
        time.sleep(0.15)  # polite
    seen = {r["id"] for r in rows}
    for sid, r in old.items():  # keep stations missing from this one hour
        if sid not in seen:
            rows.append({k: r.get(k, "") for k in ("id", "name", "network", "lat", "lon", "country", "nrt", "region", "height_m")})
    rows.sort(key=lambda r: (r["country"], r["id"]))
    with OUT.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["id", "name", "network", "lat", "lon", "country", "nrt", "region", "height_m"])
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "stationer i rutan av", len(names), "->", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
