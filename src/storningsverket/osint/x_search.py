"""O1: optional recent-search on X. Off unless the user stores their own bearer
and enables the toggle. The token is read from the keystore and never logged.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from storningsverket.osint.keywords import matches

DEFAULT_QUERY = (
    '("GPS-störning" OR "GPS jamming" OR "GNSS interference" OR "GPS interference" '
    'OR störsändare OR "GNSS-störning" OR "GPS jammer" OR ("NOTAM" GNSS) '
    'OR ("Kustbevakningen" GPS) OR ("Försvarsmakten" GPS))'
)
SEARCH_URL = "https://api.x.com/2/tweets/search/recent"
TIP = "Tips från X, inte faktum. Källan är ett inlägg, inte en bekräftad händelse."


def _redact(text: str, token: str) -> str:
    if not token or not text:
        return text
    return text.replace(token, "•••")


def search_recent(
    token: str,
    *,
    query: str = DEFAULT_QUERY,
    max_results: int = 20,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Return tip dicts. Raises ValueError with a redacted message on API errors."""
    token = (token or "").strip()
    if not token:
        return []
    params = {
        "query": query,
        "max_results": str(max(10, min(int(max_results), 100))),
        "tweet.fields": "created_at,author_id,lang,text",
        "expansions": "author_id",
        "user.fields": "username,name",
    }
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "Storningsverket/Pejl-m26"}
    own = client is None
    client = client or httpx.Client(timeout=20.0, follow_redirects=True)
    try:
        r = client.get(SEARCH_URL, params=params, headers=headers)
        if r.status_code >= 400:
            raise ValueError(_redact(f"X API {r.status_code}: {r.text[:200]}", token))
        data = r.json()
    except httpx.HTTPError as exc:
        raise ValueError(_redact(f"X API: {exc}", token)) from exc
    finally:
        if own:
            client.close()
    users = {u.get("id"): u for u in (data.get("includes") or {}).get("users") or [] if u.get("id")}
    tips: list[dict[str, Any]] = []
    for tw in data.get("data") or []:
        text = tw.get("text") or ""
        hits = matches(text)
        if not hits:
            continue
        uid = tw.get("author_id")
        user = users.get(uid) or {}
        uname = user.get("username") or uid or ""
        tid = tw.get("id") or ""
        url = f"https://x.com/{uname}/status/{tid}" if tid else "https://x.com/"
        tips.append({
            "id": f"x-{tid}",
            "kind": "x",
            "title": f"X @{uname}" if uname else "X-inlägg",
            "summary": text,
            "url": url,
            "source": f"X / @{uname}" if uname else "X",
            "ts": tw.get("created_at"),
            "tip": True,
            "disclaimer": TIP,
            "matches": hits,
        })
    return tips
