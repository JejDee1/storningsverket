"""O5: RSS/Atom headlines matched to GNSS / disturbance keywords."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any

import httpx

from storningsverket.osint.keywords import NEWS_TERMS, matches

# Sweden and the surrounding area (free RSS; one fetch per feed per OSINT refresh).
DEFAULT_FEEDS = (
    "https://api.sr.se/api/rss/program/83",          # Sverige: Ekot (Sveriges Radio)
    "https://www.dn.se/rss/",                         # Sverige: DN
    "https://yle.fi/rss/t/18-34837/en",               # Finland: Yle News
    "https://yle.fi/rss/uutiset/tuoreimmat",          # Finland: Yle Uutiset
    "https://www.dr.dk/nyheder/service/feeds/senestenyt",  # Danmark: DR
    "https://news.err.ee/rss",                        # Estland: ERR News
    "https://eng.lsm.lv/rss/",                        # Lettland: LSM
    "https://notesfrompoland.com/feed/",              # Polen: Notes from Poland
)
TIP = "Tips från nyhetsflöde, inte faktum. Läs källan."


def _text(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return "".join(el.itertext()).strip()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_feed(xml_text: str, *, feed_url: str = "") -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom. Only items whose title/body hit a keyword are kept."""
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    items: list[ET.Element] = []
    for el in root.iter():
        if _local(el.tag) in ("item", "entry"):
            items.append(el)
    tips: list[dict[str, Any]] = []
    for el in items:
        fields: dict[str, str] = {}
        for c in el:
            fields[_local(c.tag)] = _text(c) or fields.get(_local(c.tag), "")
            if _local(c.tag) == "link":
                href = c.get("href") or _text(c)
                if href:
                    fields["link"] = href
        title = fields.get("title") or ""
        summary = fields.get("description") or fields.get("summary") or fields.get("content") or ""
        blob = f"{title}\n{summary}"
        hits = matches(blob, NEWS_TERMS)
        if not hits:
            continue
        link = fields.get("link") or feed_url
        ts = fields.get("pubdate") or fields.get("updated") or fields.get("published") or ""
        guid = fields.get("guid") or fields.get("id") or link or title
        tips.append({
            "id": f"rss-{abs(hash(guid)) & 0xFFFFFFFF:x}",
            "kind": "rss",
            "title": title or "Nyhet",
            "summary": summary[:400],
            "url": link,
            "source": feed_url or "RSS",
            "ts": ts,
            "tip": True,
            "disclaimer": TIP,
            "matches": hits,
        })
    return tips


def fetch_feeds(
    urls: list[str] | tuple[str, ...] | None = None,
    *,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    urls = list(urls or DEFAULT_FEEDS)
    own = client is None
    client = client or httpx.Client(timeout=15.0, headers={"User-Agent": "Storningsverket/Pejl-m26"}, follow_redirects=True)
    out: list[dict[str, Any]] = []
    try:
        for url in urls:
            try:
                r = client.get(url)
                r.raise_for_status()
                for tip in parse_feed(r.text, feed_url=url):
                    out.append(tip)
            except Exception:
                continue
    finally:
        if own:
            client.close()
    return out
