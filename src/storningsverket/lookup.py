"""Human-readable labels for aircraft and vessels (Swedish).

Bundled, hand-written open tables (CC0) in ``storningsverket/data``:
- ``aircraft_types.csv``: ICAO type designator -> manufacturer and model
- ``mid.csv``: ITU Maritime Identification Digits -> flag state

Anything not in the tables falls back to what the free feeds already send
(adsb.fi/adsb.lol ``desc``; AIS static data).
"""

from __future__ import annotations

import csv
from functools import lru_cache
from importlib import resources
from typing import Any


def _rows(name: str) -> list[list[str]]:
    text = (resources.files("storningsverket") / "data" / name).read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    return list(csv.reader(lines))[1:]


@lru_cache(maxsize=1)
def aircraft_types() -> dict[str, str]:
    return {r[0].strip().upper(): r[1].strip() for r in _rows("aircraft_types.csv") if len(r) >= 2}


@lru_cache(maxsize=1)
def mid_table() -> dict[str, str]:
    return {r[0].strip(): r[1].strip() for r in _rows("mid.csv") if len(r) >= 2}


def _title_desc(desc: str) -> str:
    """'AIRBUS A-320' -> 'Airbus A-320' (keep model tokens with digits as-is)."""
    out = []
    for tok in desc.split():
        out.append(tok if any(ch.isdigit() for ch in tok) or len(tok) <= 3 else tok.capitalize())
    return " ".join(out)


def aircraft_type_label(code: str | None, desc: str | None = None) -> str | None:
    """'A320' -> 'A320 – Airbus A320'. Falls back to the feed description."""
    code = (code or "").strip().upper() or None
    name = aircraft_types().get(code) if code else None
    if not name and desc:
        name = _title_desc(str(desc).strip())
    if code and name:
        return f"{code} – {name}"
    return code or name


SHIP_TYPES_SV: dict[int, str] = {
    30: "Fiskefartyg",
    31: "Bogsering",
    32: "Bogsering (lång eller bred)",
    33: "Muddring / undervattensarbete",
    34: "Dykeriverksamhet",
    35: "Militär verksamhet",
    36: "Segelfartyg",
    37: "Fritidsbåt",
    50: "Lotsfartyg",
    51: "Sjöräddning (SAR)",
    52: "Bogserbåt",
    53: "Hamnbåt / tender",
    54: "Miljöskyddsfartyg",
    55: "Polis- / myndighetsfartyg",
    56: "Lokalt fartyg",
    57: "Lokalt fartyg",
    58: "Sjuktransport",
    59: "Icke-stridande fartyg",
}
_SHIP_RANGES = (
    (20, 29, "Markeffektfarkost (WIG)"),
    (40, 49, "Höghastighetsfartyg"),
    (60, 69, "Passagerarfartyg"),
    (70, 79, "Lastfartyg"),
    (80, 89, "Tankfartyg"),
    (90, 99, "Övrigt fartyg"),
)
_CARGO = {1: "farligt gods kat. A", 2: "farligt gods kat. B", 3: "farligt gods kat. C", 4: "farligt gods kat. D"}


def ship_type_label(code: Any) -> str | None:
    try:
        n = int(code)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    if n in SHIP_TYPES_SV:
        return SHIP_TYPES_SV[n]
    for lo, hi, label in _SHIP_RANGES:
        if lo <= n <= hi:
            extra = _CARGO.get(n - lo)
            return f"{label} ({extra})" if extra else label
    return f"Okänd typ ({n})"


# ---- Vessel map symbol class (colour on the map) ----
VESSEL_CLASSES = ("cargo", "tanker", "passenger", "fishing", "tug", "hsc", "leisure", "authority", "military", "other", "unknown")
VESSEL_CLASS_LABELS_SV = {
    "cargo": "Last", "tanker": "Tank", "passenger": "Passagerare", "fishing": "Fiske", "tug": "Bogser / arbete",
    "hsc": "Snabbgående (HSC/WIG)", "leisure": "Segel / fritid", "authority": "Myndighet / SAR / lots", "military": "Militär",
    "other": "Övrigt", "unknown": "Okänd typ",
}


# Naval name prefixes in the region (AIS name field). A hint only: many warships sail without AIS.
_NAVY_PREFIX = ("HMS ", "HSWMS ", "KNM ", "HDMS ", "FGS ", "ORP ", "EML ", "LNS ", "LVNS ", "BNS ", "HNLMS ",
                "USNS ", "USS ", "FS ", "ESPS ", "ITS ", "NRP ", "TCG ", "HNOMS ", "FNS ", "SMS ")


def vessel_class(code: Any, mmsi: Any = None, name: Any = None) -> str:
    """AIS ship type -> map colour class (v0.5.0: military is its own class)."""
    try:
        if int(code) == 35:
            return "military"
    except (TypeError, ValueError):
        pass
    nm = " ".join(str(name or "").upper().split()) + " "
    if any(nm.startswith(p) for p in _NAVY_PREFIX) or nm.startswith("WARSHIP "):
        return "military"
    if str(mmsi or "").startswith("111"):
        return "authority"  # SAR aircraft
    try:
        n = int(code)
    except (TypeError, ValueError):
        return "unknown"
    if 70 <= n <= 79:
        return "cargo"
    if 80 <= n <= 89:
        return "tanker"
    if 60 <= n <= 69:
        return "passenger"
    if n == 30:
        return "fishing"
    if n in (31, 32, 33, 34, 52, 53, 54):
        return "tug"
    if 40 <= n <= 49 or 20 <= n <= 29:
        return "hsc"
    if n in (36, 37):
        return "leisure"
    if n in (50, 51, 55, 58):
        return "authority"
    if n <= 0:
        return "unknown"
    return "other"


def vessel_course(heading: Any, cog: Any, sog: Any) -> tuple[float | None, bool]:
    """Symbol rotation: true heading, else COG. ``moving`` is False when stopped (< 0.5 kn) or no course."""

    def ok(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if 0.0 <= f < 360.0 else None

    rot = ok(heading)
    if rot is None:
        rot = ok(cog)
    try:
        speed = float(sog)
    except (TypeError, ValueError):
        speed = None
    moving = rot is not None and speed is not None and 0.5 <= speed < 1023.0
    return rot, moving


def flag_from_mmsi(mmsi: Any) -> str | None:
    s = str(mmsi or "").strip()
    if len(s) != 9 or not s.isdigit():
        return None
    if s.startswith(("00", "111")):
        return None  # coast station / SAR aircraft
    mid = s[1:4] if s[0] in "089" else s[:3]
    if s.startswith("98") or s.startswith("99"):
        mid = s[2:5]
    return mid_table().get(mid)


def enrich_aircraft(props: dict[str, Any]) -> dict[str, Any]:
    props["type_label"] = aircraft_type_label(props.get("ac_type"), props.get("ac_desc"))
    props["icon"] = aircraft_icon(props.get("ac_type"), props.get("category"), props.get("ac_desc"))
    props["owner"] = owner_category(props.get("db_flags"), props.get("flight"), props.get("operator"))
    props["owner_label"] = OWNER_LABELS_SV[props["owner"]]
    return props


# ---- Civil / military / government (state) operators ----
OWNER_LABELS_SV = {"civ": "Civil", "mil": "Militär", "gov": "Statlig"}
# Words in the operator name (feed field ownOp). Lower case, matched as substrings.
_MIL_OPERATOR = (
    "air force", "flygvapnet", "försvarsmakt", "forsvarsmakt", "navy", "marinen", "army", "armée", "luftwaffe",
    "ilmavoimat", "puolustusvoimat", "luftforsvaret", "forsvaret", "flyvevåbnet", "flyvevabnet", "nato",
    "military", "militär", "wojsk", "siły powietrzne", "karinės", "gaisa spēki", "õhuvägi", " raf ", "royal air",
)
_GOV_OPERATOR = (
    "kustbevakning", "coast guard", "coastguard", "kystvakt", "rajavartio", "grenzschutz", "bundespolizei", "polis",
    "police", "politi", "poliisi", "sjöfartsverket", "sjofartsverket", "rescue", "räddning", "redning",
    "border guard", "straż graniczna", "government", "regering", "statens", "luftfartsverket", "transportstyrelsen",
    "civil aviation authority", "fire service",
)
# ICAO 3-letter telephony prefixes of state (non-military) operators in the region
_GOV_CALLSIGN = ("KBV", "POLIS", "SWECG", "SAR")
_MIL_CALLSIGN = ("SVF", "SWAF", "NATO", "RRR", "RCH", "CFC", "GAF", "NAF", "FAF", "BAF", "PLF", "HKY", "IAM", "LAGR", "ASCOT")


def owner_category(db_flags: Any, flight: Any = None, operator: Any = None) -> str:
    """'mil' (feed flag bit 0 or a military operator/callsign), 'gov' (police, coast guard,
    rescue, authorities) or 'civ'. The feed flag is authoritative; names are a fallback."""
    try:
        if db_flags is not None and int(db_flags) & 1:
            return "mil"
    except (TypeError, ValueError):
        pass
    op = f" {str(operator or '').lower()} "
    cs = str(flight or "").strip().upper()
    if any(w in op for w in _MIL_OPERATOR) or any(cs.startswith(p) for p in _MIL_CALLSIGN):
        return "mil"
    if any(w in op for w in _GOV_OPERATOR) or any(cs.startswith(p) for p in _GOV_CALLSIGN):
        return "gov"
    return "civ"


def enrich_vessel(props: dict[str, Any]) -> dict[str, Any]:
    props["ship_type_label"] = ship_type_label(props.get("ship_type"))
    props["flag"] = flag_from_mmsi(props.get("mmsi"))
    props["vclass"] = vessel_class(props.get("ship_type"), props.get("mmsi"), props.get("name"))
    rot, moving = vessel_course(props.get("heading"), props.get("cog"), props.get("sog"))
    props["rot"] = rot
    props["moving"] = moving
    return props


# ---- Map icon class (like ADSBexchange silhouettes) ----
ICON_CLASSES = ("heavy", "jet", "bizjet", "prop", "heli", "glider", "uav", "mil", "ground", "unknown")
ICON_LABELS_SV = {
    "heavy": "Tungt jetflyg (widebody)",
    "jet": "Jetflyg (narrowbody/regional)",
    "bizjet": "Affärsjet",
    "prop": "Propellerflyg (turboprop/kolv)",
    "heli": "Helikopter",
    "glider": "Segelflyg / ballong",
    "uav": "Drönare (UAV)",
    "mil": "Militärt / snabbt",
    "ground": "Markfordon",
    "unknown": "Okänd typ",
}

_HEAVY = {
    "A332", "A333", "A338", "A339", "A342", "A343", "A346", "A359", "A35K", "A388", "A400", "A124", "A225",
    "B744", "B748", "B762", "B763", "B764", "B772", "B77L", "B77W", "B773", "B778", "B779", "B788", "B789",
    "B78X", "MD11", "DC10", "IL76", "IL96", "C17", "C5M", "K35R", "E3TF", "E3CF", "R135", "E6", "A3ST",
    "A337", "A30B", "A306", "A310",
}
_HELI = {"A109", "A139", "A169", "A189", "S76", "S92", "H60", "NH90", "B06", "B407", "B412", "R22", "R44", "R66"}
_HELI_PREFIX = ("EC", "AS3", "AS5", "H1", "MI8", "MI17", "MI24")
_BIZ = {
    "C25A", "C25B", "C25C", "C510", "C525", "C550", "C560", "C56X", "C68A", "C700", "C750", "F2TH", "F900",
    "FA7X", "FA8X", "LJ45", "LJ60", "E50P", "E55P", "E35L", "E545", "E550", "PC24", "SF50", "CL30", "CL35",
    "CL60", "GL5T", "GLEX", "GL7T", "GLF4", "GLF5", "GLF6",
}
_PROP_PREFIX = (
    "AT4", "AT7", "DH8", "DHC", "SF34", "SB20", "JS", "D328", "F50", "AN2", "AN3", "C1", "C2", "P28", "PA",
    "SR2", "DA4", "DA6", "TBM", "BE", "B350", "PC12", "PC7", "PC9", "PC21", "BN2", "C295", "CN35", "L410",
    "C130", "C30J", "P3", "AN12", "AN26", "AN28", "ULAC",
)
_MIL = {"EUFI", "F16", "F35", "F18", "F15", "F22", "A10", "TOR", "HAWK", "M346", "L39", "T38", "B52", "B1", "B2"}
_GLIDER = {"GLID", "BALL"}
_UAV = {"UAV", "Q4", "Q9", "HRON"}


def aircraft_icon(ac_type: str | None, category: str | None = None, desc: str | None = None) -> str:
    """Icon class from the ICAO type code first, then the ADS-B emitter category, then the description."""
    t = (ac_type or "").strip().upper()
    if t:
        if t in _HEAVY:
            return "heavy"
        if t in _HELI or t.startswith(_HELI_PREFIX):
            return "heli"
        if t in _BIZ:
            return "bizjet"
        if t in _MIL:
            return "mil"
        if t in _GLIDER:
            return "glider"
        if t in _UAV:
            return "uav"
        if t.startswith(_PROP_PREFIX):
            return "prop"
        if t.startswith(("A3", "B7", "BCS", "CRJ", "E1", "E2", "E7", "E9", "MD8", "MD9", "B46", "RJ", "F70", "F100", "SU95", "C919", "T154", "T204", "A2")):
            return "jet"
    c = (category or "").strip().upper()
    by_cat = {
        "A1": "prop", "A2": "bizjet", "A3": "jet", "A4": "jet", "A5": "heavy", "A6": "mil", "A7": "heli",
        "B1": "glider", "B2": "glider", "B3": "glider", "B4": "prop", "B6": "uav",
        "C1": "ground", "C2": "ground", "C3": "ground",
    }
    if c in by_cat:
        return by_cat[c]
    d = (desc or "").upper()
    if "HELICOPTER" in d or "COPTER" in d:
        return "heli"
    if "GLIDER" in d or "BALLOON" in d:
        return "glider"
    return "unknown"
