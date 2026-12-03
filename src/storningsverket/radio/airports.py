"""FLYGPLATSER (RADIO): aerodromes whose radio can be heard on flygradiolive.se.

Only public metadata is used: station name, role (TWR/APP/ATIS …), ICAO and frequency, read
from the Flygradio Live start page at most once a day and cached in the data folder. STV never
embeds, proxies or plays their audio streams; LYSSNA opens flygradiolive.se in the browser.

Positions come from OurAirports (public domain), bundled as data/airports_nordic.csv.
"""

from __future__ import annotations

import csv
import json
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

SITE = "https://flygradiolive.se/"
UA = "Storningsverket/Pejl m/26 (stationslista, inget ljud)"
REFRESH_S = 24 * 3600
_DATA = Path(__file__).resolve().parent.parent / "data"
_LOCK = threading.Lock()

# Military and joint civil/military aerodromes (Försvarsmakten flottiljer and bases).
MILITARY = {
    "ESIB": "militär",   # Såtenäs, F 7
    "ESCM": "militär",   # Uppsala/Ärna
    "ESDF": "gemensam",  # Ronneby, F 17
    "ESPA": "gemensam",  # Luleå/Kallax, F 21
    "ESNU": "civil",
    "ESOW": "civil",
    "ESKS": "civil",
}
ROLE_SV = {"TWR": "Torn", "APP": "Inflygning", "ATIS": "ATIS", "GND": "Mark", "CLR": "Klarering",
           "CTL": "Kontroll", "AFIS": "AFIS", "INFO": "Info", "HANDLING": "Handling", "ACC": "Kontroll"}

# Built-in snapshot (used when the site cannot be reached and nothing is cached yet).
SNAPSHOT = [
    ("landvetter_twr", "Göteborg Landvetter", "TWR", "ESGG", "118.600"),
    ("alingsas_119_055", "Göteborg TWR", "TWR", "ESGG", "119.055"),
    ("alingsas_118_375", "Landvetter ATIS", "ATIS", "ESGG", "118.375"),
    ("save_twr", "Göteborg Säve", "TWR", "ESGP", "123.600"),
    ("trollhattan_info", "Trollhättan Info", "INFO", "ESGT", "122.725"),
    ("falkoping", "Falköpings Flygplats", "TWR", "ESGK", "123.350"),
    ("satenas_twr", "Såtenäs F7 TWR", "TWR", "ESIB", "128.200"),
    ("satenas_ctl", "Såtenäs F7 CTL", "CTL", "ESIB", "134.550"),
    ("lidkoping_twr", "Lidköping TWR", "TWR", "ESGL", "118.400"),
    ("karlstad_twr", "Karlstad TWR", "TWR", "ESOK", "119.450"),
    ("bromma_twr", "Bromma Tower", "TWR", "ESSB", "118.105"),
    ("bromma_app", "Bromma Approach", "APP", "ESSB", "119.405"),
    ("bromma_gnd", "Bromma Ground", "GND", "ESSB", "121.605"),
    ("arlanda_twr", "Arlanda Tower", "TWR", "ESSA", "118.500"),
    ("arlanda_atis", "Arlanda ATIS", "ATIS", "ESSA", "119.000"),
    ("arlanda_gnd", "Arlanda Ground", "GND", "ESSA", "121.700"),
    ("arlanda_clr", "Arlanda Clearance", "CLR", "ESSA", "121.825"),
    ("skovde_118_25", "Jönköping TWR", "TWR", "ESGJ", "118.250"),
    ("skovde_118_805", "Linköping TWR", "TWR", "ESSL", "118.805"),
    ("skovde_120_275", "Örebro TWR", "TWR", "ESOE", "120.275"),
    ("skovde_120_35", "Norrköping TWR", "TWR", "ESSP", "120.350"),
    ("ska_edeby_twr", "Skå-Edeby TWR", "TWR", "ESKS", "123.200"),
    ("alingsas_118_75", "Sindal AFIS", "AFIS", "EKSN", "118.750"),
]

_STREAM_URL = re.compile(r'mountKey:\s*"(?P<key>[^"]*)".*?name:\s*"(?P<name>[^"]*)".*?icao:\s*"(?P<icao>[^"]*)".*?freq:\s*"(?P<freq>[^"]*)".*?url:\s*"(?P<url>[^"]*)"', re.S)
_STREAM = re.compile(
    r'\{\s*id:\s*\d+\s*,.*?mountKey:\s*"(?P<key>[^"]*)".*?name:\s*"(?P<name>[^"]*)".*?'
    r'icao:\s*"(?P<icao>[^"]*)".*?freq:\s*"(?P<freq>[^"]*)"', re.S)
_ICAO = re.compile(r"\b([A-Z]{2,8})\s*/\s*(E[KSNFEVYP][A-Z]{2})\b")


def parse_streams(html: str) -> list[dict[str, str]]:
    """Station list from the Flygradio Live page (`const streams = [...]`): only entries with an ICAO."""
    i = html.find("const streams")
    j = html.find("];", i) if i >= 0 else -1
    block = html[i:j] if i >= 0 and j > i else ""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for m in _STREAM.finditer(block):
        im = _ICAO.search(m.group("icao").upper())
        if not im:
            continue
        role, icao = im.group(1), im.group(2)
        if role == "TEST":
            continue
        k = (icao, m.group("freq"))
        if k in seen:
            continue
        seen.add(k)
        out.append({"key": m.group("key"), "name": m.group("name"), "role": role, "icao": icao, "freq": m.group("freq")})
    return out


def _snapshot() -> list[dict[str, str]]:
    return [{"key": k, "name": n, "role": r, "icao": i, "freq": f} for k, n, r, i, f in SNAPSHOT]


def positions() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with (_DATA / "airports_nordic.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[r["icao"]] = {"name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                              "country": r["country"], "military": r["military"] == "1"}
    return out


def _cache_path(settings: Any) -> Path:
    base = Path(getattr(settings, "resolved_data_dir", None) or getattr(settings, "data_dir", "data"))
    return base / "radio_stations.json"


def stations(settings: Any, *, http: httpx.Client | None = None, force: bool = False, offline: bool = False) -> dict[str, Any]:
    """Cached station list; refreshed from the site at most once per day."""
    path = _cache_path(settings)
    with _LOCK:
        cached = None
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = None
        fresh = cached and (time.time() - float(cached.get("fetched", 0))) < REFRESH_S
        if (fresh and not force) or offline:
            if cached:
                return cached
            return {"stations": _snapshot(), "source": "inbyggd lista", "fetched": 0}
        try:
            own = http is None
            http = http or httpx.Client(timeout=15.0, headers={"User-Agent": UA}, follow_redirects=True)
            try:
                r = http.get(SITE)
                r.raise_for_status()
                lst = parse_streams(r.text)
            finally:
                if own:
                    http.close()
            if not lst:
                raise ValueError("ingen stationslista på sidan")
            data = {"stations": lst, "source": SITE, "fetched": time.time()}
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            return data
        except Exception:  # noqa: BLE001
            if cached:
                return cached
            return {"stations": _snapshot(), "source": "inbyggd lista", "fetched": 0}


def geojson(settings: Any, **kw: Any) -> dict[str, Any]:
    st = stations(settings, **kw)
    pos = positions()
    # The site sometimes lists one station under two ICAO codes (e.g. Karlstad TWR also as ESPE):
    # keep the code whose aerodrome name matches the station name.
    groups: dict[tuple[str, str], list[dict[str, str]]] = {}
    for s in st["stations"]:
        groups.setdefault((s["name"].lower(), s["freq"]), []).append(s)
    keep: list[dict[str, str]] = []
    for lst in groups.values():
        word = (lst[0]["name"].split() or [""])[0].lower()
        good = [s for s in lst if word and word in (pos.get(s["icao"], {}).get("name", "").lower())]
        keep += good if (len(lst) > 1 and good) else lst
    by: dict[str, list[dict[str, str]]] = {}
    for s in keep:
        by.setdefault(s["icao"], []).append(s)
    feats = []
    missing = []
    for icao, lst in sorted(by.items()):
        p = pos.get(icao)
        if not p:
            missing.append(icao)
            continue
        kind = MILITARY.get(icao) or ("militär" if p["military"] else "civil")
        freqs = [{"role": s["role"], "role_sv": ROLE_SV.get(s["role"], s["role"]), "name": s["name"], "freq": s["freq"]}
                 for s in sorted(lst, key=lambda s: (s["role"] != "TWR", s["freq"]))]
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
            "properties": {"icao": icao, "name": p["name"], "kind": kind, "country": p["country"],
                           "freqs": freqs, "listen_url": SITE, "label": icao},
        })
    return {"type": "FeatureCollection", "features": feats, "source": st.get("source"),
            "fetched": st.get("fetched"), "missing": missing,
            "note": "Stationslista från Flygradio Live (bara namn och frekvenser), positioner från OurAirports. "
                    "LYSSNA öppnar flygradiolive.se i webbläsaren; STV spelar inte upp ljud."}


def resolve_stream(*, key: str = "", icao: str = "", freq: str = "", http: httpx.Client | None = None) -> dict[str, Any]:
    """Look up the public stream address for one station on the Flygradio Live page, at click time.

    Nothing is cached or stored: the page is read once per LYSSNA click and only the address of
    the matching station is returned. The browser then plays it directly from their server.
    """
    own = http is None
    http = http or httpx.Client(timeout=10.0, headers={"User-Agent": UA}, follow_redirects=True)
    try:
        r = http.get(SITE)
        r.raise_for_status()
        page = r.text
    finally:
        if own:
            http.close()
    i = page.find("const streams")
    j = page.find("];", i) if i >= 0 else -1
    block = page[i:j] if i >= 0 and j > i else ""
    best = None
    for m in _STREAM_URL.finditer(block):
        tag = m.group("icao").upper()
        if tag.startswith("TEST"):
            continue
        if key and m.group("key") == key:
            best = m
            break
        if freq and m.group("freq") == freq and (not icao or icao.upper() in tag) and best is None:
            best = m
    if best is None and freq:
        for m in _STREAM_URL.finditer(block):
            if m.group("freq") == freq and not m.group("icao").upper().startswith("TEST"):
                best = m
                break
    if best is None:
        return {"ok": False, "error": "Stationen finns inte på Flygradio Live just nu."}
    url = best.group("url")
    if url.startswith("/"):
        url = SITE.rstrip("/") + url
    if not url.startswith(SITE):
        return {"ok": False, "error": "Oväntad strömadress."}
    return {"ok": True, "url": url, "name": best.group("name"), "freq": best.group("freq"),
            "tag": best.group("icao"), "key": best.group("key"), "source": SITE}
