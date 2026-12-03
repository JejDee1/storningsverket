from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

_CSV = Path(__file__).resolve().parent.parent / "data" / "rinex_stations.csv"


def load_stations(path: Path | None = None) -> list[dict[str, Any]]:
    """Public IGS/EUREF stations in or near the coverage area (published coordinates)."""
    p = path or _CSV
    out: list[dict[str, Any]] = []
    with p.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out.append({
                "id": row["id"].strip(),
                "name": row["name"].strip(),
                "network": row.get("network") or "IGS",
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "country": (row.get("country") or "").strip(),
                "nrt": (row.get("nrt") or "").strip(),
                "region": (row.get("region") or "").strip(),
            })
    return out
