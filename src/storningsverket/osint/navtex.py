"""O3: maritime navigational warnings (NAVTEX / NAVAREA-style text) mentioning GNSS."""

from __future__ import annotations

import hashlib

import re
from typing import Any

import httpx

from storningsverket.osint.keywords import GNSS_TERMS, matches

# Free/public text sources. Fetch failures are ignored; tests inject payloads.
# Sjöfartsverket's public NAVTEX page carries the warnings for the whole Baltic Sea,
# Skagerrak/Kattegat and the Belts — Swedish, Danish, German, Polish, Finnish and the
# Baltic-wide "BALTIC SEA NAV WARN" (GNSS/AIS interference) — grouped by sea area.
SJV_NAVTEX = "https://navvarn.sjofartsverket.se/Navigationsvarningar/Navtex"
SJV_COASTAL = "https://navvarn.sjofartsverket.se/Navigationsvarningar/"
DEFAULT_URLS: tuple[str, ...] = (SJV_NAVTEX, SJV_COASTAL)
TIP = "Tips från sjövarning, inte faktum. Inte avsett för navigering."
_ZCZC = re.compile(r"ZCZC\s*([A-Z]\d{2})?(.*?)NNNN", re.S | re.I)


def parse_navtex(text: str, *, source: str = "") -> list[dict[str, Any]]:
    """Split NAVTEX ZCZC…NNNN messages, or treat the whole blob as one warning."""
    if not text or not text.strip():
        return []
    chunks: list[tuple[str, str]] = []
    for m in _ZCZC.finditer(text):
        ident = (m.group(1) or "").strip()
        body = (m.group(2) or "").strip()
        chunks.append((ident, body))
    if not chunks:
        chunks = [("", text.strip())]
    tips: list[dict[str, Any]] = []
    for ident, body in chunks:
        hits = matches(body, GNSS_TERMS)
        if not hits:
            continue
        title = f"NAVTEX {ident}".strip() if ident else "Sjövarning (GNSS)"
        first = next((ln.strip() for ln in body.splitlines() if ln.strip()), title)
        tips.append({
            "id": "navtex-" + hashlib.sha1((ident + body[:80]).encode("utf-8")).hexdigest()[:10],
            "kind": "navtex",
            "title": first[:120] if first != title else title,
            "summary": body[:500],
            "url": source or None,
            "source": source or "NAVTEX/NAVAREA",
            "tip": True,
            "disclaimer": TIP,
            "matches": hits,
        })
    return tips


# Warnings on the page are already maritime; keep GNSS/radio interference and firing/exercise areas.
NAVWARN_TERMS = GNSS_TERMS + (
    "gnss", " gps", "dgps", "interference", "störning", "military exercise", "firing", "skjutövning",
    "skjutning", "gunnery", "missile", "rocket", "övning",
)
_AREA = re.compile(r"<h5>(.*?)</h5>(.*?)(?=<h5>|<footer|$)", re.S)
_P = re.compile(r"<p>(.*?)</p>", re.S)


def parse_sjv_html(html_text: str, *, source: str = "") -> list[dict[str, Any]]:
    """Sjöfartsverket navigational-warning page: sea area headings with one <p> per warning."""
    import html as _html

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in _AREA.finditer(html_text or ""):
        area = _html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
        for p in _P.findall(m.group(2)):
            text = _html.unescape(re.sub(r"<[^>]+>", " ", p))
            text = re.sub(r"\s+", " ", text).strip()
            if not text or len(text) < 20:
                continue
            hits = matches(text, NAVWARN_TERMS)
            if not hits:
                continue
            key = text[:160]
            if key in seen:  # the Baltic-wide warning is repeated under every area
                for t in out:
                    if t["summary"][:160] == key and area not in t["areas"]:
                        t["areas"].append(area)
                continue
            seen.add(key)
            ident = re.search(r"((?:[A-ZÅÄÖ]+ ){1,3}(?:NAV WARN|NAV VARN) \d+/\d+)", re.sub(r"^\d{6} UTC [A-Z]{3}\s*", "", text))
            out.append({
                "id": "navtex-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10],
                "kind": "navtex",
                "title": (ident.group(1) if ident else "Sjövarning (GNSS)") + " · " + area,
                "summary": text[:600],
                "areas": [area],
                "url": source or SJV_NAVTEX,
                "source": "Sjöfartsverket navigationsvarningar",
                "tip": True,
                "disclaimer": TIP,
                "matches": hits,
            })
    for t in out:
        if len(t["areas"]) > 1:
            t["title"] = t["title"].split(" · ")[0] + " · " + ", ".join(t["areas"][:4]) + ("…" if len(t["areas"]) > 4 else "")
    return out


def fetch_warnings(
    urls: list[str] | tuple[str, ...] | None = None,
    *,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    urls = list(urls or DEFAULT_URLS)
    own = client is None
    client = client or httpx.Client(timeout=15.0, headers={"User-Agent": "Storningsverket/Pejl-m26"}, follow_redirects=True)
    out: list[dict[str, Any]] = []
    try:
        for url in urls:
            try:
                r = client.get(url)
                r.raise_for_status()
                if "<h5>" in r.text:
                    out.extend(parse_sjv_html(r.text, source=url))
                else:
                    out.extend(parse_navtex(r.text, source=url))
            except Exception:
                continue
    finally:
        if own:
            client.close()
    # The NAVTEX page and the coastal-warning page repeat some warnings: keep one per ident.
    seen: dict[str, dict[str, Any]] = {}
    uniq: list[dict[str, Any]] = []
    for w in out:
        key = str(w.get("summary") or "")[:160] or str(w.get("id") or "")
        if key and key in seen:
            prev = seen[key]
            areas = list(prev.get("areas") or [])
            for a in w.get("areas") or []:
                if a not in areas:
                    areas.append(a)
            if areas:
                prev["areas"] = areas
            continue
        if key:
            seen[key] = w
        uniq.append(w)
    return uniq
