"""Parse ICAO-style NOTAM text (and a simple JSON list) from local files.

No live official NOTAM API is wired: FAA NMS is not a self-serve free
endpoint we can poll unattended, and ICAO/EAD access is not free/open
in the sense this project allows. Operators drop files in data/notam/.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# Q-line location like 5742N01224E or 5742N01224E005 (radius NM)
_Q_LOC = re.compile(
    r"(?P<lat>\d{4})(?P<ns>[NS])(?P<lon>\d{5})(?P<ew>[EW])(?P<rad>\d{3})?"
)
_ITEM = re.compile(r"^([A-GQ])\)\s*(.*)$")
_GNSS = re.compile(
    r"\b(GNSS|GPS|GBAS|SBAS|GLONASS|GALILEO|BDS|BEIDOU|JAMM(?:ING)?|INTERFERENCE|SPOOF(?:ING)?|RFI)\b",
    re.I,
)


def _coord(lat4: str, ns: str, lon5: str, ew: str) -> tuple[float, float]:
    lat = int(lat4[:2]) + int(lat4[2:]) / 60.0
    lon = int(lon5[:3]) + int(lon5[3:]) / 60.0
    if ns.upper() == "S":
        lat = -lat
    if ew.upper() == "W":
        lon = -lon
    return lat, lon


def _q_decode(q: str) -> dict[str, Any]:
    parts = [p.strip() for p in q.split("/")]
    info: dict[str, Any] = {"q": q, "fir": parts[0] if parts else ""}
    blob = "".join(parts)
    m = _Q_LOC.search(blob)
    if m:
        info["lat"], info["lon"] = _coord(m["lat"], m["ns"], m["lon"], m["ew"])
        if m["rad"]:
            info["radius_nm"] = int(m["rad"])
    return info


def parse_notam_text(text: str, *, source: str = "file") -> list[dict[str, Any]]:
    """Split a file into NOTAM items; each item starts at a line with a number/letter id."""
    chunks: list[str] = []
    buf: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"^[A-Z]?\d{3,5}/\d{2}\b", line.strip()) and buf:
            chunks.append("\n".join(buf))
            buf = [line]
        else:
            buf.append(line)
    if buf and any(s.strip() for s in buf):
        chunks.append("\n".join(buf))
    out: list[dict[str, Any]] = []
    for chunk in chunks:
        item = _parse_one(chunk, source=source)
        if item:
            out.append(item)
    return out


def _parse_one(chunk: str, *, source: str) -> dict[str, Any] | None:
    fields: dict[str, str] = {}
    header = ""
    for line in chunk.split("\n"):
        s = line.strip()
        m = _ITEM.match(s)
        if m:
            fields[m.group(1)] = m.group(2)
        elif not header and s:
            header = s
    if not fields and not header:
        return None
    qinfo = _q_decode(fields["Q"]) if "Q" in fields else {}
    text_e = fields.get("E") or ""
    ident = header.split()[0] if header else (fields.get("A") or "unknown")
    return {
        "notam_id": ident,
        "source": source,
        "location": ((fields.get("A") or "").split() or [qinfo.get("fir") or ""])[0],
        "start": _yyddhh(fields["B"]) if "B" in fields else None,
        "end": _yyddhh(fields["C"]) if "C" in fields else None,
        "text": text_e or chunk.strip(),
        "lat": qinfo.get("lat"),
        "lon": qinfo.get("lon"),
        "radius_nm": qinfo.get("radius_nm"),
        "gnss_related": bool(_GNSS.search(text_e) or _GNSS.search(chunk)),
        "raw": chunk.strip(),
    }


def _yyddhh(token: str) -> str | None:
    """B/C group like 2611302359 -> 2026-11-30T23:59:00Z (10-digit YYMMDDHHMM)."""
    t = re.sub(r"\s+", "", token)
    t = t.replace("PERM", "")
    digits = re.sub(r"\D", "", t)
    if len(digits) < 10:
        return None
    yy, mo, dd, hh, mi = digits[0:2], digits[2:4], digits[4:6], digits[6:8], digits[8:10]
    century = "20" if int(yy) < 80 else "19"
    return f"{century}{yy}-{mo}-{dd}T{hh}:{mi}:00Z"


def parse_notam_json(text: str, *, source: str = "file") -> list[dict[str, Any]]:
    data = json.loads(text)
    items = data if isinstance(data, list) else data.get("notams") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text_e = str(it.get("text") or it.get("E") or "")
        out.append(
            {
                "notam_id": str(it.get("notam_id") or it.get("id") or "unknown"),
                "source": source,
                "location": str(it.get("location") or it.get("A") or ""),
                "start": it.get("start") or it.get("B"),
                "end": it.get("end") or it.get("C"),
                "text": text_e,
                "lat": it.get("lat"),
                "lon": it.get("lon"),
                "radius_nm": it.get("radius_nm"),
                "gnss_related": bool(it.get("gnss_related", _GNSS.search(text_e))),
                "raw": json.dumps(it, ensure_ascii=False),
            }
        )
    return out


def load_notam_file(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return parse_notam_json(text, source=str(path.name))
    return parse_notam_text(text, source=str(path.name))


def load_notam_dir(folder: Path) -> list[dict[str, Any]]:
    if not folder.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in {".txt", ".notam", ".json"} and path.is_file():
            rows.extend(load_notam_file(path))
    return rows
