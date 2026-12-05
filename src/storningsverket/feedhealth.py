"""v0.5.0 per-feed health for the status bar: when did each source last deliver targets?

Ingest calls note(feed, n, error) every round. health() classifies each enabled feed:
  ok    – delivered targets within the last 5 min
  ansluter – started less than 3 min ago, nothing yet
  tyst  – connected/polled but nothing new for 5 min
  fel   – the last round failed
  av    – paused in REGLAGE
"""

from __future__ import annotations

import threading
import time
from typing import Any

QUIET_S = 300.0
_LOCK = threading.Lock()
_STATE: dict[str, dict[str, Any]] = {}


def note(feed: str, n: int, error: str | None = None) -> None:
    now = time.time()
    with _LOCK:
        s = _STATE.setdefault(feed, {"last_ok": None, "last_try": None, "first": now, "n": 0, "error": None})
        s["last_try"] = now
        s["n"] = int(n or 0)
        s["error"] = (error or None) and str(error)[:160]
        if n and not error:
            s["last_ok"] = now
        elif n:
            s["last_ok"] = now


def reset() -> None:
    with _LOCK:
        _STATE.clear()


def health(settings: Any, now: float | None = None) -> dict[str, Any]:
    from storningsverket.feeds import FEEDS, load

    now = now or time.time()
    on = load(settings)
    rows = []
    with _LOCK:
        snap = {k: dict(v) for k, v in _STATE.items()}
    for fid, label, _det in FEEDS:
        s = snap.get(fid)
        if not on.get(fid, True):
            st = "av"
        elif s is None:
            continue  # not configured / not used in this setup
        elif s["error"] and not (s["last_ok"] and now - s["last_ok"] < QUIET_S):
            st = "fel"
        elif s["last_ok"] and now - s["last_ok"] < QUIET_S:
            st = "ok"
        elif not s["last_ok"] and now - s.get("first", now) < 180:
            st = "ansluter"
        else:
            st = "tyst"
        age = round(now - s["last_ok"]) if s and s.get("last_ok") else None
        rows.append({"id": fid, "label": label, "state": st, "n": (s or {}).get("n", 0), "age_s": age,
                     "error": (s or {}).get("error")})
    active = [r for r in rows if r["state"] != "av"]
    n_ok = sum(1 for r in active if r["state"] == "ok")
    bad = [r["label"] + " " + r["state"].upper() for r in active if r["state"] != "ok"]
    return {"feeds": rows, "n_ok": n_ok, "n_active": len(active),
            "text": f"FLÖDEN {n_ok}/{len(active)}" + (" · " + ", ".join(bad) if bad else " · alla levererar")}
