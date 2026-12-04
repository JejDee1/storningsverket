"""KONTROLL: Flygradio Live's en-route/control channels, each placed under the airport responsible for it.

Flygradio Live lists some channels without an aerodrome (e.g. "Göteborg Control", "Sweden Control ACC").
STV shows them in the radio list of the airport that is responsible, under the heading KONTROLL, with a
note that they cover a larger area than the airport. The mapping is data: edit CONTROL_TABLE below.

Rules are tried top to bottom; the first match wins. A rule matches on the Flygradio Live mount key,
on the frequency, or on a regular expression over "name tag". Sources for the Sweden Control
frequencies: VATSIM Scandinavia LoP (ESMM_CTR 128.625 all Malmö sectors below FL245, ESMM_4_CTR
124.405 Malmö above FL245) and FrequentieNet (135.985 "Sweden Control (ESMM sector 9)"). Stockholm
ACC and Malmö ACC share the call sign "Sweden Control"; north/east sectors -> Stockholm ACC (ESSA),
south/west -> Malmö ACC (ESMS).
"""

from __future__ import annotations

import re
from typing import Any

ACC_STOCKHOLM = "Stockholm ACC (Sweden Control, norra och östra Sverige)"
ACC_MALMO = "Malmö ACC (Sweden Control, södra och västra Sverige)"

# (match, icao, area shown in the tooltip, basis for the choice)
CONTROL_TABLE: list[dict[str, str]] = [
    {"key": "gbg_kontroll", "icao": "ESGG", "area": "Göteborg Control: in- och utflygning runt Göteborg och västkusten",
     "basis": "namnet Göteborg -> Landvetter (ESGG)"},
    {"key": "stockholm_ctl", "icao": "ESSA", "area": "Stockholm Control: Stockholms terminalområde (TMA)",
     "basis": "namnet Stockholm -> Arlanda (ESSA)"},
    {"freq": "128.625", "icao": "ESMS", "area": ACC_MALMO + ", alla Malmö-sektorer under FL245",
     "basis": "Malmö ACC huvudfrekvens"},
    {"freq": "124.405", "icao": "ESMS", "area": ACC_MALMO + ", Malmö-sektorer över FL245",
     "basis": "Malmö ACC övre luftrum"},
    {"freq": "135.985", "icao": "ESMS", "area": ACC_MALMO + ", sektor 9", "basis": "ESMM sektor 9"},
    {"re": r"\b(göteborg|goteborg|gothenburg)\b", "icao": "ESGG", "area": "Göteborgsområdet", "basis": "namnet Göteborg"},
    {"re": r"\bstockholm\b", "icao": "ESSA", "area": "Stockholmsområdet", "basis": "namnet Stockholm"},
    {"re": r"\bmalmö\b|\bmalmo\b", "icao": "ESMS", "area": ACC_MALMO, "basis": "namnet Malmö"},
    {"re": r"\b(north|nord|norra|east|öst|östra|ost)\b", "icao": "ESSA", "area": ACC_STOCKHOLM, "basis": "sektor i norr/öster"},
    {"re": r"\b(south|syd|södra|west|väst|västra)\b", "icao": "ESMS", "area": ACC_MALMO, "basis": "sektor i söder/väster"},
    # Unknown Sweden Control sector: Flygradio Live's receivers are in Västsverige (Alingsås/Skövde),
    # i.e. inside the Malmö ACC area, so that is the responsible centre for what they can hear.
    {"re": r"sweden control|\bacc\b|en-route", "icao": "ESMS", "area": ACC_MALMO,
     "basis": "okänd sektor; mottagarna står i Västsverige (Malmö ACC-området)"},
]

# Fallback for other control/approach channels: the airport whose name starts the channel name
# (e.g. "Kalmar Control" -> the airport with "Kalmar" in its name); otherwise the airport nearest to
# Flygradio Live's receivers (Alingsås), which is the one that can actually be heard.
RECEIVER = (57.93, 12.53)  # Alingsås

_CONTROL_RE = re.compile(r"\b(control|kontroll|ctl|acc|approach|app|radar|director|en-route)\b", re.I)
_NOT_ATC = re.compile(r"\b(sar|rescue|luft-luft|air-air|riks|brand|emerg|guard|aprs|simplex|repeater|segel|klubb)\b", re.I)


def is_control(entry: dict[str, Any]) -> bool:
    """A Flygradio Live entry that is an ATC control/approach channel on the aviation band."""
    text = f"{entry.get('name', '')} {entry.get('tag', '') or entry.get('role', '')}"
    try:
        f = float(entry.get("freq") or 0)
    except ValueError:
        f = 0.0
    return bool(_CONTROL_RE.search(text)) and not _NOT_ATC.search(text) and 118.0 <= f < 137.0


def assign(entry: dict[str, Any], positions: dict[str, dict[str, Any]] | None = None) -> dict[str, str] | None:
    """Responsible airport for a control channel: {icao, area, basis, rule} (first matching table row)."""
    text = f"{entry.get('name', '')} {entry.get('tag', '')}".lower()
    for i, row in enumerate(CONTROL_TABLE):
        if ("key" in row and row["key"] == entry.get("key")) or ("freq" in row and row["freq"] == entry.get("freq")) \
                or ("re" in row and re.search(row["re"], text)):
            return {"icao": row["icao"], "area": row["area"], "basis": row["basis"], "rule": str(i)}
    if positions:
        word = (str(entry.get("name") or "").split() or [""])[0].lower()
        for icao, p in positions.items():
            if word and len(word) > 3 and p.get("country") == "SE" and word in p["name"].lower():
                return {"icao": icao, "area": f"{entry.get('name')}: området runt {p['name']}", "basis": "namnet", "rule": "namn"}
        se = [(icao, p) for icao, p in positions.items() if p.get("country") == "SE" and not p.get("military")]
        if se:
            icao, p = min(se, key=lambda kv: (kv[1]["lat"] - RECEIVER[0]) ** 2 + ((kv[1]["lon"] - RECEIVER[1]) * 0.55) ** 2)
            return {"icao": icao, "area": f"{entry.get('name')}: större område", "basis": "närmast mottagaren", "rule": "närmast"}
    return None


def mapping_table() -> list[dict[str, str]]:
    """For docs/tests: the table as plain rows."""
    return [{**r} for r in CONTROL_TABLE]
