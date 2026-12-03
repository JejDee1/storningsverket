"""Classify military / EW-ISR / authority aircraft and vessels for reports and statistics."""

from __future__ import annotations

from typing import Any

# ICAO type designators (and short prefixes) for specifically requested roles.
# Labels are Swedish; used in the daily report and LÄGESSTATISTIK.
SPECIFIC_TYPES: list[tuple[str, tuple[str, ...]]] = [
    ("P-3 Orion", ("P3", "P3C", "P3K", "P3W", "L188")),
    ("P-8 Poseidon", ("P8", "P8A")),
    ("RC-135", ("R135", "R135S", "R135W", "R135V")),
    ("E-3 Sentry", ("E3TF", "E3CF", "E3A", "E3B", "E3C", "E3D", "E3F")),
    ("E-7 Wedgetail", ("E7", "E7A", "E737")),
    ("Saab GlobalEye", ("S106", "GLEX-AEW", "GL6T")),  # S 106; Global 6000 AEW also tagged below via desc
    ("S 102B Korpen", ("S102",)),
    ("Gulfstream SIGINT/EW", ("GLEX", "GL5T", "GL7T", "GLF5", "GLF6", "GLF4")),
    ("ATR ISR", ("AT42", "AT43", "AT45", "AT46", "AT72", "AT73", "AT75", "AT76")),
    ("Beech ISR", ("B350", "B35T", "BE20", "BE30", "BE35", "B300")),
    ("MQ-9 Reaper", ("Q9", "MQ9", "MQ9A", "MQ9B", "REAP")),
    ("RQ-4 Global Hawk", ("Q4", "RQ4", "RQ4A", "RQ4B")),
]

# Phrases in type description / operator / flight that mark EW/ELINT/SIGINT/AEW.
_EW_WORDS = (
    "sigint", "elint", "comint", "aew", "aew&c", "awacs", "globaleye", "korpen",
    "rivet joint", "joint stars", "wedgetail", "sentry", "poseidon",
)

# Authority callsign prefixes and operator words (in addition to lookup.owner_category).
_KBV = ("KBV", "SWECG")
_POLIS = ("POLIS", "POL", "RIHP")
_SAR = ("SAR",)
_SJOFART = ("sjöfartsverket", "sjofartsverket", "rescue", "räddning", "jrcc")

# Swedish + regional navy / coast-guard MMSI MIDs used with AIS ship types.
# 265/266 Sweden; ship type 51 search & rescue, 52 tug, 53/54, 55 law, 58 medical...
NAVY_HINTS = ("navy", "marinen", "örlog", "korvett", "minjakt", "patrull", "hms ", "hswms")
KBV_NAME_HINTS = ("kustbevak", "kbv", "coast guard", "kystvakt")


def specific_aircraft_role(ac_type: str | None, desc: str | None = None, flight: str | None = None,
                           operator: str | None = None) -> str | None:
    """Return a specific role label (P-8 Poseidon, …) or None."""
    code = (ac_type or "").strip().upper()
    blob = " ".join(x for x in (desc, flight, operator) if x).lower()
    if "korpen" in blob or "s 102" in blob or "s102b" in blob or code in {"S102"}:
        return "S 102B Korpen"
    if "globaleye" in blob or "s 106" in blob or "s106" in blob or code in {"S106"}:
        return "Saab GlobalEye"
    # Exact / prefix type-code match, longest first.
    for label, codes in SPECIFIC_TYPES:
        for c in codes:
            if code == c or (len(c) >= 2 and code.startswith(c)):
                # ATR/Beech/Gulfstream are common civil types: only tag when mil/EW context exists.
                if label in ("ATR ISR", "Beech ISR", "Gulfstream SIGINT/EW", "Saab GlobalEye"):
                    if not _ew_context(blob, flight, operator, mil_hint=True):
                        continue
                return label
    if "globaleye" in blob or "s 106" in blob or "s106" in blob:
        return "Saab GlobalEye"
    if "korpen" in blob or "s 102" in blob or "s102b" in blob:
        return "S 102B Korpen"
    if any(w in blob for w in ("rivet joint", "rc-135", "rc135")):
        return "RC-135"
    if "poseidon" in blob or "p-8" in blob or "p8 " in blob:
        return "P-8 Poseidon"
    if "orion" in blob or "p-3" in blob:
        return "P-3 Orion"
    if "wedgetail" in blob or "e-7" in blob:
        return "E-7 Wedgetail"
    if "sentry" in blob or "awacs" in blob or "e-3" in blob:
        return "E-3 Sentry"
    if "reaper" in blob or "mq-9" in blob or "mq9" in blob:
        return "MQ-9 Reaper"
    if "global hawk" in blob or "rq-4" in blob:
        return "RQ-4 Global Hawk"
    if _ew_context(blob, flight, operator, mil_hint=False) and any(w in blob for w in _EW_WORDS):
        return "EW/ELINT/SIGINT"
    return None


def _ew_context(blob: str, flight: str | None, operator: str | None, *, mil_hint: bool) -> bool:
    if any(w in blob for w in _EW_WORDS):
        return True
    if mil_hint:
        from storningsverket.lookup import owner_category
        return owner_category(None, flight, operator) == "mil"
    return False


def aircraft_role(obs: dict[str, Any]) -> dict[str, Any]:
    """Attach role fields used by reports and the UI."""
    ac_type = obs.get("ac_type") or obs.get("t")
    desc = obs.get("ac_desc") or obs.get("type_label") or obs.get("desc")
    flight = obs.get("flight")
    operator = obs.get("operator") or obs.get("ownOp")
    from storningsverket.lookup import owner_category

    owner = obs.get("owner") or owner_category(obs.get("db_flags"), flight, operator)
    specific = specific_aircraft_role(ac_type, desc, flight, operator)
    gov_kind = None
    cs = str(flight or "").strip().upper()
    op = str(operator or "").lower()
    if owner == "gov" or any(cs.startswith(p) for p in _KBV + _POLIS + _SAR):
        if any(cs.startswith(p) for p in _KBV) or "kustbevak" in op or "coast guard" in op:
            gov_kind = "Kustbevakningen"
        elif any(cs.startswith(p) for p in _POLIS) or "polis" in op or "police" in op:
            gov_kind = "Polisen"
        elif any(w in op for w in _SJOFART) or cs.startswith("SAR"):
            gov_kind = "Sjöfartsverket / SAR"
        else:
            gov_kind = "Myndighet"
    return {
        "owner": owner,
        "specific": specific,
        "gov_kind": gov_kind,
        "is_mil": owner == "mil" or bool(specific),
        "is_authority": owner == "gov" or bool(gov_kind),
    }


def vessel_role(obs: dict[str, Any]) -> dict[str, Any]:
    """Classify a vessel as navy, coast guard, pilot, SAR, or other."""
    name = str(obs.get("name") or "").lower()
    call = str(obs.get("callsign") or "").upper()
    typ = int(obs.get("ship_type") or 0)
    # AIS ship type 55 = law enforcement, 51 = SAR, 50 = pilot, 58 = medical.
    kind = None
    if typ == 55 or any(h in name for h in KBV_NAME_HINTS) or call.startswith("KBV") or call.startswith("SWECG"):
        kind = "Kustbevakningen"
    elif typ == 51 or "rescue" in name or "räddning" in name or call.startswith("SAR"):
        kind = "SAR / räddning"
    elif typ == 50 or "pilot" in name or "lots" in name:
        kind = "Lots"
    elif any(h in name for h in NAVY_HINTS) or call.startswith("HMS") or call.startswith("HSWMS"):
        kind = "Marinen"
    return {"authority_kind": kind, "is_authority": kind is not None}


# Broader military categories for LÄGESSTATISTIK (G3).
_TRANSPORT = {
    "C17", "C130", "C30J", "C5M", "A400", "A124", "A225", "IL76", "AN12", "AN26", "AN32",
    "C27J", "C295", "CN35", "Y8", "Y9", "A400M",
}
_TANKER = {
    "K35R", "K35E", "KC10", "KC46", "KC30", "K46A", "A332", "A333", "A339", "MRTT", "T328", "DC10",
}
_FIGHTER = {
    "EUFI", "F16", "F35", "F18", "F15", "F22", "F14", "A10", "TOR", "HAWK", "M346", "L39", "T38",
    "JAS3", "JS39", "JAS39", "JA39", "F4", "M2000", "MIR2", "GR4", "HAR", "A4", "FA18", "F18E", "F18F",
}


def military_category(obs: dict) -> str | None:
    """transport / tanker / isr_ew / fighter, or None if not military."""
    role = aircraft_role(obs)
    if role.get("specific"):
        return "isr_ew"
    if not role.get("is_mil"):
        return None
    code = str(obs.get("ac_type") or obs.get("t") or "").upper()
    if code in _TANKER or code.startswith("KC") or "mrtt" in str(obs.get("ac_desc") or "").lower() or "tanker" in str(obs.get("ac_desc") or "").lower():
        return "tanker"
    if code in _TRANSPORT or code.startswith("C13") or code.startswith("C17"):
        return "transport"
    if code in _FIGHTER or code.startswith("F16") or code.startswith("F35") or code.startswith("JAS") or code.startswith("FA18"):
        return "fighter"
    # default remaining military (trainers, helo, unknown mil)
    return "ovrigt_mil"


MIL_CATEGORY_LABELS = {
    "transport": "Transport",
    "tanker": "Tanker",
    "isr_ew": "ISR/EW",
    "fighter": "Jakt/attack",
    "ovrigt_mil": "Övrig militär",
}
