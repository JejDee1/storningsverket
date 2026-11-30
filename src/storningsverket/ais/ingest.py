"""AIS ingest: merge free sources, store latest snapshot in SQLite."""

from __future__ import annotations

import time
from typing import Any

from storningsverket.ais.aisstream import fetch_aisstream_window, get_collector, resolve_key
from storningsverket.ais.sources import fetch_digitraffic, fetch_kystverket
from storningsverket.config import Settings
from storningsverket.db import insert_ais_observations, record_ais_run, session, utcnow_iso
from storningsverket.geo import cell_to_h3


def _merge(batches: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Last source wins on MMSI only when the earlier record has no name and the new one does;
    otherwise first-seen keeps the position (Digitraffic first, then Kystverket, then aisstream).
    """
    by: dict[str, dict[str, Any]] = {}
    for batch in batches:
        for rec in batch:
            mmsi = rec.get("mmsi")
            if not mmsi:
                continue
            existing = by.get(mmsi)
            if existing is None:
                by[mmsi] = rec
                continue
            if not existing.get("name") and rec.get("name"):
                existing["name"] = rec["name"]
            if existing.get("ship_type") is None and rec.get("ship_type") is not None:
                existing["ship_type"] = rec["ship_type"]
    return list(by.values())


def ingest_ais_once(settings: Settings) -> dict[str, Any]:
    errors: list[str] = []
    batches: list[list[dict[str, Any]]] = []
    used: list[str] = []
    ais = settings.ais
    if ais.digitraffic:
        try:
            rows = fetch_digitraffic(settings)
            batches.append(rows)
            used.append(f"digitraffic:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"digitraffic: {exc}")
    if ais.kystverket:
        try:
            rows = fetch_kystverket(settings)
            batches.append(rows)
            used.append(f"kystverket:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"kystverket: {exc}")
    if resolve_key(settings):
        try:
            collector = get_collector()
            if collector is not None and collector.configured:
                rows = collector.snapshot()
                if not rows and collector.last_error:
                    errors.append(f"aisstream: {collector.last_error}")
            else:
                rows = fetch_aisstream_window(settings, seconds=settings.ais.aisstream_seconds)
            batches.append(rows)
            used.append(f"aisstream:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"aisstream: {type(exc).__name__}: {str(exc)[:160]}")
    merged = _merge(batches)
    ts = utcnow_iso()
    res = settings.aggregation.h3_resolution
    for rec in merged:
        rec["ts"] = ts
        rec["h3_cell"] = cell_to_h3(rec["lat"], rec["lon"], res) if rec.get("lat") is not None else None
    source = "+".join(used) if used else "none"
    ok = not errors or bool(merged)
    with session(settings.db_path) as conn:
        insert_ais_observations(conn, merged)
        record_ais_run(conn, source=source, n_vessels=len(merged), ok=ok, error="; ".join(errors) or None)
    result = {
        "ok": ok,
        "source": source,
        "n_vessels": len(merged),
        "used": used,
        "errors": errors,
        "ts": ts,
    }
    print(f"ais ingest {'ok' if ok else 'partial'} source={source} n={len(merged)}" + (f" errors={errors}" if errors else ""))
    return result


def ingest_ais_loop(settings: Settings, *, once: bool = False) -> None:
    if once:
        ingest_ais_once(settings)
        return
    interval = max(30, int(settings.ais.poll_seconds))
    while True:
        try:
            ingest_ais_once(settings)
        except Exception as exc:  # noqa: BLE001
            print(f"ais ingest failed: {exc}")
        time.sleep(interval)
