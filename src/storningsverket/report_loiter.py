"""v0.6.0 daily-report section: military aircraft that stay in one area for more than 30 minutes
doing air-to-air refuelling, EW/SIGINT, AEW, ASW/maritime patrol or similar ISR.

Every activity is a *bedömning* (assessment) from two things only: the aircraft type / military
flag and the flight pattern (racetrack, orbit, low search pattern over sea). No other sources.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone
from typing import Any

MIN_LOITER_S = 30 * 60
RADIUS_KM = 150.0       # an episode stays within this distance of its centre (RC-135 legs are long)
GAP_S = 15 * 60         # a gap this long (out of coverage) ends a track piece
MIN_DT_S = 20.0         # thin duplicate rows from several feeds
LOW_FT = 5000.0         # "low" for a sea search pattern

# Activity labels (Swedish). The key is used in tests and JSON.
ACTIVITY_SV = {
    "aar": "Lufttankning (AAR)",
    "sigint": "Signalspaning/telekrig (SIGINT/EW)",
    "aew": "Luftburen radarspaning (AEW&C)",
    "mpa": "Havsövervakning/ubåtsjakt (MPA/ASW)",
    "uav": "Obemannad spaning (UAV-ISR)",
    "isr": "Spaning/ISR (oklassad)",
    "aar_or_isr": "Möjlig lufttankning eller spaning",
}
PATTERN_SV = {
    "racetrack": "racetrack (fram-och-tillbaka-ben)",
    "orbit": "orbit (cirkelflygning)",
    "sea_search": "lågt sökmönster över hav",
    "loiter": "oregelbunden kringflygning",
}

# ICAO type designators -> activity class. "mil_only": only when the aircraft is military
# (these types also fly as airliners / business jets).
_TYPES: dict[str, tuple[str, bool]] = {}
for _codes, _act, _mil_only in (
    (("K35R", "K35E", "KC35", "KC46", "K46", "KC10", "KC30", "MRTT", "A33M"), "aar", False),
    (("A332", "B762", "B763", "DC10", "A400", "C30J", "KC13"), "aar", True),
    (("R135", "RC35", "E6", "EP3"), "sigint", False),
    (("GLF4", "GLF5", "GLF6", "GLEX", "GL5T", "GL6T", "GL7T", "CL60", "F900", "FA7X", "C750"), "sigint", True),
    (("E3TF", "E3CF", "E3A", "E737", "E7", "E7A", "S106", "E2C", "E2D", "SF34", "SB20"), "aew", False),
    (("P8", "P8A", "P3", "P3C", "ATL2", "ATL", "C295", "CN35", "DH8C", "DH8D", "F27", "NH90", "H60",
      "S70", "EH10", "MRH9", "LYNX", "A189", "A139"), "mpa", False),
    (("Q4", "RQ4", "GLHK", "Q9", "MQ9", "HRON", "TRIT", "UAV", "PRED", "HERM"), "uav", False),
    (("B350", "BE20", "BE30", "B300", "PC12", "AT72", "AT76", "AT45", "AT46", "C208", "DA42", "DA62"), "isr", True),
):
    for _c in _codes:
        _TYPES[_c] = (_act, _mil_only)
_MPA_ONLY_MIL = {"C295", "CN35", "DH8C", "DH8D", "F27", "NH90", "H60", "S70", "EH10", "MRH9", "LYNX", "A189", "A139"}
# Fast jets and trainers: their 30+ min patterns are exercises / air policing, not this section.
_FAST_JETS = {"EUFI", "F16", "F35", "F18", "FA18", "F15", "F22", "A10", "TOR", "HAWK", "M346", "L39", "T38",
              "JAS39", "GRIF", "SB39", "MIR2", "RFAL", "SU27", "SU30", "SU35", "MG29", "MG31", "PC21", "PC9", "PC7",
              "B52", "B1", "B2", "TU95", "T160", "TU22"}
_SPECIFIC_ACT = {
    "P-3 Orion": "mpa", "P-8 Poseidon": "mpa", "RC-135": "sigint", "Gulfstream SIGINT/EW": "sigint",
    "S 102B Korpen": "sigint", "EW/ELINT/SIGINT": "sigint", "E-3 Sentry": "aew", "E-7 Wedgetail": "aew",
    "Saab GlobalEye": "aew", "ATR ISR": "isr", "Beech ISR": "isr", "MQ-9 Reaper": "uav", "RQ-4 Global Hawk": "uav",
}


def _epoch(ts: str) -> float:
    return datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def type_activity(ac_type: Any, *, is_mil: bool, specific: str | None = None) -> str | None:
    """Activity class from the type alone (None = type says nothing / not a candidate by type)."""
    if specific and specific in _SPECIFIC_ACT:
        return _SPECIFIC_ACT[specific]
    t = str(ac_type or "").strip().upper()
    hit = _TYPES.get(t)
    if not hit:
        return None
    act, mil_only = hit
    if (mil_only or t in _MPA_ONLY_MIL) and not is_mil:
        return None
    return act


def _xy(pts: list[tuple], lat0: float, lon0: float) -> list[tuple[float, float]]:
    kx = 111.32 * math.cos(math.radians(lat0))
    return [((p[2] - lon0) * kx, (p[1] - lat0) * 110.57) for p in pts]


def _hdg(dx: float, dy: float) -> float:
    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def _dh(a: float, b: float) -> float:
    """Signed smallest turn from heading a to b (-180..180)."""
    return (b - a + 540.0) % 360.0 - 180.0


def pattern_of(pts: list[tuple]) -> dict[str, Any]:
    """pts: (t, lat, lon, alt_ft). -> pattern key + measures used as the basis of the assessment."""
    lat0 = sum(p[1] for p in pts) / len(pts)
    lon0 = sum(p[2] for p in pts) / len(pts)
    xy = _xy(pts, lat0, lon0)
    path = 0.0
    segs: list[tuple[float, float, float]] = []  # (t, heading, length)
    lx, ly, lt = xy[0][0], xy[0][1], pts[0][0]
    for (x, y), p in zip(xy[1:], pts[1:]):
        d = math.hypot(x - lx, y - ly)
        if d >= 2.0:
            segs.append((p[0], _hdg(x - lx, y - ly), d))
            path += d
            lx, ly, lt = x, y, p[0]
    extent = 2.0 * max(math.hypot(x, y) for x, y in xy) or 1.0
    turn = sum(_dh(a[1], b[1]) for a, b in zip(segs, segs[1:]) if b[0] - a[0] <= 600)
    abs_turn = sum(abs(_dh(a[1], b[1])) for a, b in zip(segs, segs[1:]) if b[0] - a[0] <= 600)
    # straight legs: heading stays within 35° of the leg's first heading for >= 3 min
    legs: list[tuple[float, float]] = []  # (heading, duration s)
    i = 0
    while i < len(segs):
        j = i
        while j + 1 < len(segs) and abs(_dh(segs[i][1], segs[j + 1][1])) <= 35.0:
            j += 1
        dur = segs[j][0] - (segs[i - 1][0] if i > 0 else pts[0][0])
        if dur >= 180:
            legs.append((segs[i][1], dur))
        i = j + 1
    reversals = sum(1 for a, b in zip(legs, legs[1:]) if abs(_dh(a[0], b[0])) >= 140.0)
    alts = sorted(p[3] for p in pts if p[3] is not None)
    alt_med = alts[len(alts) // 2] if alts else None
    span = pts[-1][0] - pts[0][0]
    leg_share = sum(d for _, d in legs) / span if span > 0 else 0.0
    ratio = path / extent
    from storningsverket.regions import region_of

    region = region_of(lat0, lon0)
    over_sea = "inland" not in region and region != "övrigt"
    if reversals >= 2 and leg_share >= 0.4 and ratio >= 1.8:
        kind = "racetrack"
    elif abs(turn) >= 720.0 and ratio >= 2.0:
        kind = "orbit"
    elif alt_med is not None and alt_med <= LOW_FT and over_sea and abs_turn >= 720.0 and ratio >= 2.0:
        kind = "sea_search"
    elif ratio >= 2.5 and abs_turn >= 540.0:
        kind = "loiter"
    else:
        kind = None
    if kind in ("racetrack", "orbit") and alt_med is not None and alt_med <= LOW_FT and over_sea and abs_turn >= 1080.0:
        kind = "sea_search"  # many tight turns low over water: a search pattern, not a high orbit
    return {"pattern": kind, "lat": round(lat0, 3), "lon": round(lon0, 3), "region": region, "over_sea": over_sea,
            "alt_ft": round(alt_med) if alt_med is not None else None, "path_km": round(path), "extent_km": round(extent),
            "turn_deg": round(turn), "reversals": reversals}


def _pieces(pts: list[tuple]) -> list[list[tuple]]:
    out, cur = [], []
    for p in pts:
        if cur and p[0] - cur[-1][0] > GAP_S:
            out.append(cur)
            cur = []
        if not cur or p[0] - cur[-1][0] >= MIN_DT_S:
            cur.append(p)
    if cur:
        out.append(cur)
    return out


def episodes(pts: list[tuple]) -> list[dict[str, Any]]:
    """Loiter episodes (>= 30 min within RADIUS_KM of their centre with a loiter pattern)."""
    found: list[dict[str, Any]] = []
    for piece in _pieces(pts):
        n = len(piece)
        i = 0
        while i < n and piece[-1][0] - piece[i][0] >= MIN_LOITER_S:
            sl = sx = 0.0
            j = i
            sl, sx = piece[i][1], piece[i][2]
            cnt = 1
            while j + 1 < n:
                la, lo = (sl + piece[j + 1][1]) / (cnt + 1), (sx + piece[j + 1][2]) / (cnt + 1)
                kx = 111.32 * math.cos(math.radians(la))
                if math.hypot((piece[j + 1][2] - lo) * kx, (piece[j + 1][1] - la) * 110.57) > RADIUS_KM:
                    break
                sl += piece[j + 1][1]
                sx += piece[j + 1][2]
                cnt += 1
                j += 1
            seg = piece[i:j + 1]
            if seg[-1][0] - seg[0][0] >= MIN_LOITER_S:
                pat = pattern_of(seg)
                if pat["pattern"]:
                    pat.update(start=seg[0][0], end=seg[-1][0])
                    found.append(pat)
                    i = j + 1
                    continue
            i += max(1, (j - i) // 4)
    merged: list[dict[str, Any]] = []
    for e in found:
        if merged and e["start"] - merged[-1]["end"] <= 20 * 60:
            m = merged[-1]
            kx = 111.32 * math.cos(math.radians(m["lat"]))
            if math.hypot((e["lon"] - m["lon"]) * kx, (e["lat"] - m["lat"]) * 110.57) <= 100.0:
                m["end"] = e["end"]
                continue
        merged.append(e)
    return merged


def _assess(type_act: str | None, pattern: str, alt_ft: float | None, over_sea: bool) -> str | None:
    if type_act:
        return type_act
    # Unlisted military type: judge by the pattern alone (always a weaker assessment).
    if pattern == "sea_search":
        return "mpa"
    if pattern == "racetrack" and (alt_ft or 0) >= 15000:
        return "aar_or_isr"
    if pattern in ("racetrack", "orbit"):
        return "isr"
    return None


_AIRFIELDS: list[tuple[float, float]] | None = None


def near_airfield(lat: float, lon: float, km: float = 20.0) -> bool:
    """Low circling next to an airfield is circuit training / approaches, not a sea search."""
    global _AIRFIELDS
    if _AIRFIELDS is None:
        import csv
        from pathlib import Path

        _AIRFIELDS = []
        try:
            with open(Path(__file__).resolve().parent / "data" / "airports_nordic.csv", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    _AIRFIELDS.append((float(r["lat"]), float(r["lon"])))
        except (OSError, ValueError, KeyError):
            pass
    kx = 111.32 * math.cos(math.radians(lat))
    return any(math.hypot((lo - lon) * kx, (la - lat) * 110.57) <= km for la, lo in _AIRFIELDS)


def _dur_sv(s: float) -> str:
    m = int(round(s / 60.0))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def loitering(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """All loiter episodes in [start, end) for military / ISR-type aircraft, sorted by start time."""
    from storningsverket.lookup import owner_category
    from storningsverket.places import place_phrase
    from storningsverket.roles import specific_aircraft_role

    cand = conn.execute(
        """SELECT icao, MAX(flight) AS flight, MAX(ac_type) AS ac_type, MAX(ac_desc) AS ac_desc,
                  MAX(operator) AS operator, MAX(db_flags) AS db_flags, MIN(ts) AS t0, MAX(ts) AS t1
             FROM observations
            WHERE ts >= ? AND ts < ? AND lat IS NOT NULL AND excluded_reason IS NULL
            GROUP BY icao""",
        (start, end),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for a in cand:
        a = dict(a)
        if _epoch(a["t1"]) - _epoch(a["t0"]) < MIN_LOITER_S:
            continue
        t = str(a.get("ac_type") or "").strip().upper()
        is_mil = owner_category(a.get("db_flags"), a.get("flight"), a.get("operator")) == "mil"
        specific = specific_aircraft_role(t, a.get("ac_desc"), a.get("flight"), a.get("operator"))
        tact = type_activity(t, is_mil=is_mil, specific=specific)
        if t in _FAST_JETS and not tact:
            continue
        if not is_mil and not tact:
            continue
        rows = conn.execute(
            "SELECT ts, lat, lon, alt_baro FROM observations WHERE icao = ? AND ts >= ? AND ts < ? "
            "AND lat IS NOT NULL AND excluded_reason IS NULL ORDER BY ts",
            (a["icao"], start, end),
        ).fetchall()
        pts = [(_epoch(r["ts"]), float(r["lat"]), float(r["lon"]),
                float(r["alt_baro"]) if r["alt_baro"] is not None else None) for r in rows]
        for e in episodes(pts):
            if e["alt_ft"] is not None and e["alt_ft"] < 3000 and near_airfield(e["lat"], e["lon"]):
                continue
            act = _assess(tact, e["pattern"], e["alt_ft"], e["over_sea"])
            if not act:
                continue
            alt = f"FL{int(round(e['alt_ft'] / 100.0)):03d}" if e["alt_ft"] and e["alt_ft"] >= 5000 else (
                f"{int(round(e['alt_ft'] / 100.0) * 100)} ft" if e["alt_ft"] is not None else "okänd höjd")
            type_txt = f"typ {t}" + (f" ({specific})" if specific else "") if t else "okänd typ"
            if tact:
                basis = f"{type_txt} + {PATTERN_SV[e['pattern']]} på {alt} i {_dur_sv(e['end'] - e['start'])}"
            else:
                basis = (f"militär (flagga/anropssignal), {type_txt}, typen ger ingen roll; bedömt enbart på "
                         f"{PATTERN_SV[e['pattern']]} på {alt} i {_dur_sv(e['end'] - e['start'])}")
            out.append({
                "icao": a["icao"], "flight": (a.get("flight") or "").strip() or None, "type": t or None,
                "specific": specific, "military": is_mil,
                "lat": e["lat"], "lon": e["lon"], "region": e["region"], "place": place_phrase(e["lat"], e["lon"], max_km=150.0),
                "start": _iso(e["start"]), "end": _iso(e["end"]), "duration_min": int(round((e["end"] - e["start"]) / 60.0)),
                "pattern": e["pattern"], "pattern_sv": PATTERN_SV[e["pattern"]], "alt_ft": e["alt_ft"],
                "activity": act, "activity_sv": ACTIVITY_SV[act], "basis": basis, "by_type": bool(tact),
                "measures": {k: e[k] for k in ("path_km", "extent_km", "turn_deg", "reversals")},
            })
    out.sort(key=lambda r: r["start"])
    return out


def summary_lines(items: list[dict[str, Any]]) -> list[str]:
    """Plain-text lines for the summary / TXT report."""
    lines = ["", "Militär uppehållsflygning > 30 min (tankning, signalspaning, havsövervakning, spaning) – BEDÖMNING:"]
    if not items:
        lines.append("- Ingen militär uppehållsflygning över 30 min i området.")
        return lines
    for r in items:
        who = " / ".join(x for x in (r.get("flight"), (r.get("icao") or "").upper(), r.get("type")) if x)
        lines.append(
            f"- {r['start'][11:16]}–{r['end'][11:16]} UTC ({r['duration_min']} min) {who}: {r['region']}, "
            f"{r['place']} ({r['lat']:.2f}N {r['lon']:.2f}E). Bedömning: {r['activity_sv']}. Grund: {r['basis']}."
        )
    lines.append("  Bedömningen bygger enbart på typkod/militärflagga och flygmönster; inte bekräftad.")
    return lines
