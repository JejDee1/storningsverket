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

from storningsverket.radio import control as _control
from storningsverket.radio.major import MAJOR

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
           "CTL": "Kontroll", "AFIS": "AFIS", "INFO": "Info", "HANDLING": "Handling", "ACC": "Kontroll",
           "CLD": "Klarering", "DEL": "Klarering", "DIR": "Director", "DEP": "Utflygning", "ARR": "Ankomst",
           "APRON": "Platta", "RMP": "Platta", "MISC": "Övrigt", "PMSV": "Väder (mil)", "A/G": "Bas",
           "UNIC": "Unicom", "CTAF": "CTAF", "RDO": "Radio", "OPS": "Operativ", "MIL": "Militär", "FIS": "FIS"}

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
    ("stockholm_ctl", "Stockholm Control", "ACC", "ESSA", "123.750"),
]
# Control channels without an aerodrome in the built-in snapshot (key, name, tag, freq).
SNAPSHOT_CONTROL = [
    ("gbg_kontroll", "Göteborg Control", "South Sector", "124.675"),
    ("sweden_control_acc", "Sweden Control ACC", "ACC / EN-ROUTE", "124.405"),
    ("sweden_control", "Sweden Control", "ACC Sector", "128.625"),
    ("sweden_control_s9", "Sweden Control S9", "ACC Sector 9", "135.985"),
]
CONTROL_ROLES = ("ACC", "CTL")

_STREAM_URL = re.compile(r'mountKey:\s*"(?P<key>[^"]*)".*?name:\s*"(?P<name>[^"]*)".*?icao:\s*"(?P<icao>[^"]*)".*?freq:\s*"(?P<freq>[^"]*)".*?url:\s*"(?P<url>[^"]*)"', re.S)
_STREAM = re.compile(
    r'\{\s*id:\s*\d+\s*,.*?mountKey:\s*"(?P<key>[^"]*)".*?name:\s*"(?P<name>[^"]*)".*?'
    r'icao:\s*"(?P<icao>[^"]*)".*?freq:\s*"(?P<freq>[^"]*)"', re.S)
_ICAO = re.compile(r"\b([A-Z]{2,8})\s*/\s*(E[KSNFEVYP][A-Z]{2})\b")


# Station tags on the site that name the wrong aerodrome (checked against the live list 2026-12-04):
# "Skå-Edeby TWR" is tagged ESKS (that is Sälen/Scandinavian Mountains), Skå-Edeby is ESSE;
# "Karlstad TWR" is also tagged ESPE (Vidsel), Karlstad is ESOK.
CORRECT = {"ska_edeby_twr": "ESSE", "karlstad_twr": "ESOK"}


def parse_all(html: str) -> list[dict[str, str]]:
    """Every listenable entry on the page (also ACC/sector channels without an ICAO), minus TEST and marine."""
    i = html.find("const streams")
    j = html.find("];", i) if i >= 0 else -1
    block = html[i:j] if i >= 0 and j > i else ""
    out = []
    for m in _STREAM.finditer(block):
        tag = m.group("icao").strip()
        if tag.upper().startswith(("TEST", "MARIN")):
            continue
        out.append({"key": m.group("key"), "name": m.group("name"), "tag": tag, "freq": m.group("freq")})
    return out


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
        role, icao = im.group(1), CORRECT.get(m.group("key"), im.group(2))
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


def ourairports_freqs() -> dict[str, list[dict[str, str]]]:
    """VHF frequencies per ICAO from OurAirports airport-frequencies (public domain, may be dated)."""
    out: dict[str, list[dict[str, str]]] = {}
    path = _DATA / "airport_freqs.csv"
    if not path.is_file():
        return out
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            role = r["type"] or "INFO"
            out.setdefault(r["icao"], []).append({"role": role, "role_sv": ROLE_SV.get(role, role),
                                                  "name": r["description"], "freq": r["mhz"]})
    order = {"TWR": 0, "AFIS": 1, "APP": 2, "GND": 3, "ATIS": 4}
    for lst in out.values():
        lst.sort(key=lambda f: (order.get(f["role"], 9), f["freq"]))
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
        # caches from before v0.4.0 lack the full list ("all"): refresh them once
        fresh = cached and "all" in cached and (time.time() - float(cached.get("fetched", 0))) < REFRESH_S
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
            data = {"stations": lst, "all": parse_all(r.text), "source": SITE, "fetched": time.time()}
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


def _freq(s: dict[str, str]) -> dict[str, str]:
    return {"role": s["role"], "role_sv": ROLE_SV.get(s["role"], s["role"]), "name": s["name"], "freq": s["freq"], "key": s.get("key", "")}


def control_channels(st: dict[str, Any], pos: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """All control channels on Flygradio Live, each with the responsible airport (see radio/control.py).

    Channels without an aerodrome come from the full list ("all"); channels tagged with an aerodrome
    and the role ACC/CTL (e.g. "Stockholm Control ACC / ESSA", "Såtenäs F7 CTL") stay at that aerodrome
    unless the table names another one.
    """
    pos = pos if pos is not None else positions()
    big = {k: v for k, v in pos.items() if k in MAJOR or k in {s["icao"] for s in st.get("stations", [])}}
    allst = st.get("all")
    if allst is None:
        allst = [{"key": s["key"], "name": s["name"], "tag": s["role"] + " / " + s["icao"], "freq": s["freq"]} for s in st.get("stations", [])]
        if st.get("source") == "inbyggd lista":  # built-in snapshot: add its control channels
            allst += [{"key": k, "name": n, "tag": t, "freq": f} for k, n, t, f in SNAPSHOT_CONTROL]
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for x in allst:
        m = _ICAO.search(str(x.get("tag", "")).upper())
        if m and m.group(1) not in CONTROL_ROLES:
            continue
        if not _control.is_control(x):
            continue
        a = _control.assign(x, big) if not m else None
        if m and a is None:
            row = _control.assign(x)
            a = {"icao": CORRECT.get(x["key"], m.group(2)), "area": (row or {}).get("area") or f"{x['name']}: kontrollområdet runt flygplatsen",
                 "basis": "märkt med flygplatsen på Flygradio Live", "rule": "icao"}
            if row and row.get("rule") in ("0", "1"):
                a = row
        if not a or (x["name"].lower(), x["freq"]) in seen:
            continue
        seen.add((x["name"].lower(), x["freq"]))
        role = m.group(1) if m else "ACC"
        out.append({"role": role, "role_sv": "Kontroll", "name": x["name"], "freq": x["freq"], "key": x.get("key", ""),
                    "group": "kontroll", "icao": a["icao"], "area": a["area"], "basis": a["basis"],
                    "title": "Täcker ett större område än flygplatsen: " + a["area"] + "."})
    out.sort(key=lambda c: (c["icao"], c["freq"]))
    return out


def geojson(settings: Any, **kw: Any) -> dict[str, Any]:
    st = stations(settings, **kw)
    pos = positions()
    # The site sometimes lists one station under two ICAO codes (e.g. Karlstad TWR also as ESPE):
    # keep the code whose aerodrome name matches the station name.
    groups: dict[tuple[str, str], list[dict[str, str]]] = {}
    for s in st["stations"]:
        s = {**s, "icao": CORRECT.get(s.get("key", ""), s["icao"])}
        groups.setdefault((s["name"].lower(), s["freq"]), []).append(s)
    keep: list[dict[str, str]] = []
    for lst in groups.values():
        word = (lst[0]["name"].split() or [""])[0].lower()
        good = [s for s in lst if word and word in (pos.get(s["icao"], {}).get("name", "").lower())]
        keep += good if (len(lst) > 1 and good) else lst
    by: dict[str, list[dict[str, str]]] = {}
    for s in keep:
        by.setdefault(s["icao"], []).append(s)
    ctl = control_channels(st, pos)
    feats = []
    missing = []
    for icao, lst in sorted(by.items()):
        p = pos.get(icao)
        if not p:
            missing.append(icao)
            continue
        kind = MILITARY.get(icao) or ("militär" if p["military"] else "civil")
        freqs = [_freq(s) for s in sorted(lst, key=lambda s: (s["role"] != "TWR", s["freq"])) if s["role"] not in CONTROL_ROLES]
        freqs += [c for c in ctl if c["icao"] == icao]
        kind = MAJOR.get(icao) or kind
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
            "properties": {"icao": icao, "name": p["name"], "kind": kind, "country": p["country"],
                           "freqs": freqs, "stream": True, "listen_url": SITE, "label": icao,
                           "freq_source": "Flygradio Live", "rank": 0,
                           "n_control": sum(1 for f in freqs if f.get("group") == "kontroll")},
        })
    # The largest airports without a Flygradio Live stream: same symbols, no LYSSNA,
    # unless a control channel belongs to them (then only that channel is playable).
    have = {f["properties"]["icao"] for f in feats}
    oa = ourairports_freqs()
    for icao, kind in sorted(MAJOR.items()):
        p = pos.get(icao)
        if icao in have or not p:
            if not p:
                missing.append(icao)
            continue
        mine = [c for c in ctl if c["icao"] == icao]
        feats.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
            "properties": {"icao": icao, "name": p["name"], "kind": kind, "country": p["country"],
                           "freqs": oa.get(icao, []) + mine, "stream": bool(mine), "listen_url": SITE if mine else "",
                           "label": icao, "freq_source": "OurAirports" + (" + Flygradio Live (kontroll)" if mine else ""),
                           "rank": 0 if mine else 1, "n_control": len(mine)},
        })
    have = {f["properties"]["icao"] for f in feats}
    missing += sorted({c["icao"] for c in ctl if c["icao"] not in have})
    return {"type": "FeatureCollection", "features": feats, "source": st.get("source"),
            "fetched": st.get("fetched"), "missing": missing,
            "n_stream": sum(1 for f in feats if f["properties"]["stream"]), "n_total": len(feats),
            "control": [{k: c[k] for k in ("key", "name", "freq", "icao", "area", "basis")} for c in ctl],
            "note": "Flygplatser med ström: stationslista från Flygradio Live (bara namn och frekvenser). Övriga "
                    "flygplatser: frekvenser från OurAirports (public domain), kan vara inaktuella. Positioner från "
                    "OurAirports. Inte för navigering."}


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


def atc_streams(settings: Any, rows: list[dict[str, Any]], *, offline: bool = False) -> list[dict[str, Any]]:
    """Attach the Flygradio Live channels that really exist to ATC radio rows (by ICAO, call or frequency).

    TWR/APP rows match streams tagged with the same ICAO, ACC rows match the en-route channels
    ("Sweden Control", "Stockholm Control", "Göteborg Control") on a listed frequency or call.
    listen is True only when at least one channel exists on the site.
    """
    st = stations(settings, offline=offline)
    allst = st.get("all") or [{"key": x.get("key", ""), "name": x["name"], "tag": x["role"] + " / " + x["icao"], "freq": x["freq"]}
                               for x in st.get("stations", [])]
    out = []
    for r in rows:
        icao = (r.get("icao") or "").upper()
        call = (r.get("call") or "").lower()
        freqs = set(r.get("freqs") or [])
        found = []
        for x in allst:
            tag = x["tag"].upper()
            m = _ICAO.search(tag)
            x_icao = CORRECT.get(x["key"], m.group(2)) if m else ""
            same_icao = bool(x_icao) and x_icao == icao and r.get("role") in ("TWR", "APP", "AFIS", "INFO", "GND", "ATIS", "CLR")
            if r.get("role") == "ACC":
                hit = not x_icao or x_icao == icao
                hit = hit and (x["freq"] in freqs or ("control" in x["name"].lower() and x["name"].lower().split()[0] in call)) and "control" in x["name"].lower()
            elif r.get("role") == "APP":
                hit = (x["freq"] in freqs) or (same_icao and x["tag"].upper().startswith(("APP", "ACC")))
                hit = hit or ("control" in x["name"].lower() and x["name"].lower().split()[0] in call)
            else:
                hit = same_icao and x["tag"].upper().split()[0] in ("TWR", "AFIS", "INFO")
            if hit and not any(f["key"] == x["key"] or (f["freq"] == x["freq"] and f["name"] == x["name"]) for f in found):
                found.append({"key": x["key"], "name": x["name"], "freq": x["freq"]})
        out.append({**r, "streams": found, "listen": bool(found)})
    return out
