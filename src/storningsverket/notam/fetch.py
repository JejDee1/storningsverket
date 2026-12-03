"""Live NOTAM for every FIR around Sweden and the Baltic Sea (no key).

Uses the public FAA NOTAM Search (international NOTAMs, ICAO format). One request per
FIR, at most every 30 minutes (cached in the database). FIRs: Sverige ESAA, Norge ENOR,
Finland EFIN, Danmark EKDK, Estland EETT, Lettland EVRR, Litauen EYVL, Polen EPWW and
Kaliningrad UMKK.
"""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from storningsverket.notam.parse import parse_notam_text

SEARCH_URL = "https://notams.aim.faa.gov/notamSearch/search"
FIRS: dict[str, str] = {
    "ESAA": "Sverige", "ENOR": "Norge", "EFIN": "Finland", "EKDK": "Danmark",
    "EETT": "Estland", "EVRR": "Lettland", "EYVL": "Litauen", "EPWW": "Polen", "UMKK": "Kaliningrad",
}
MIN_INTERVAL_S = 1800
_last: dict[str, float] = {}


def _form(fir: str, offset: int) -> dict[str, str]:
    return {"searchType": "0", "designatorsForLocation": fir, "offset": str(offset), "notamsOnly": "false",
            "radius": "10", "sortColumns": "5 false", "sortDirection": "true", "latitudeDirection": "N",
            "longitudeDirection": "E", "flightPathResultsType": "All NOTAMs"}


def fetch_fir(fir: str, *, http: httpx.Client, max_pages: int = 4) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for page in range(max_pages):
        r = http.post(SEARCH_URL, data=_form(fir, page * 30))
        r.raise_for_status()
        data = r.json()
        items = data.get("notamList") or []
        for it in items:
            msg = (it.get("icaoMessage") or "").replace("\r\n", "\n").strip()
            if not msg:
                continue
            # FAA puts B) C) and E) on one line; the parser expects one item per line.
            msg = re.sub(r"\s+([A-G]\)) ", r"\n\1 ", msg)
            for n in parse_notam_text(msg, source=f"NOTAM {fir} ({FIRS.get(fir, fir)})"):
                n["location"] = n.get("location") or fir
                rows.append(n)
        total = int(data.get("totalNotamCount") or 0)
        if (page + 1) * 30 >= total or not items:
            break
        time.sleep(1.0)
    return rows


def fetch_all(firs: list[str] | None = None, *, http: httpx.Client | None = None, force: bool = False) -> dict[str, Any]:
    own = http is None
    http = http or httpx.Client(timeout=30.0, follow_redirects=True, headers={
        "User-Agent": "Mozilla/5.0 (compatible; Storningsverket/Pejl m/26)",
        "Referer": "https://notams.aim.faa.gov/notamSearch/nsapp.html",
        "X-Requested-With": "XMLHttpRequest",
    })
    out: list[dict[str, Any]] = []
    per: dict[str, Any] = {}
    try:
        for fir in firs or list(FIRS):
            if not force and time.time() - _last.get(fir, 0) < MIN_INTERVAL_S:
                per[fir] = "cache"
                continue
            try:
                rows = fetch_fir(fir, http=http)
                _last[fir] = time.time()
                out.extend(rows)
                per[fir] = len(rows)
            except Exception as exc:  # noqa: BLE001
                per[fir] = f"fel: {type(exc).__name__}"
            time.sleep(1.0)
    finally:
        if own:
            http.close()
    return {"notams": out, "per_fir": per}
