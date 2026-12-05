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
    """Dedupe on MMSI. First-seen keeps the position (own receiver first, then Digitraffic,
    Kystverket, BarentsWatch, AISHub, aisstream); later sources only fill missing static fields.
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
            for k in ("ship_type", "callsign", "imo", "destination"):
                if existing.get(k) is None and rec.get(k) is not None:
                    existing[k] = rec[k]
    return list(by.values())


def ingest_ais_once(settings: Settings) -> dict[str, Any]:
    errors: list[str] = []
    batches: list[list[dict[str, Any]]] = []
    used: list[str] = []
    ais = settings.ais
    from storningsverket.feeds import is_on as feed_on

    try:
        from storningsverket.receivers.manager import get_manager

        mgr = get_manager()
        if mgr is not None and mgr.by_family("ais") and feed_on(settings, "egna"):
            rows = mgr.vessels()
            batches.append(rows)
            used.append(f"egen:{len(rows)}")
            errs = mgr.errors("ais")
            if errs:
                errors.append("egen mottagare: " + ", ".join(errs))
    except Exception as exc:  # noqa: BLE001 - own receiver is optional
        errors.append(f"egen mottagare: {type(exc).__name__}")
    if ais.digitraffic and feed_on(settings, "digitraffic"):
        try:
            rows = fetch_digitraffic(settings)
            batches.append(rows)
            used.append(f"digitraffic:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"digitraffic: {exc}")
    if ais.kystverket and feed_on(settings, "kystverket"):
        from storningsverket.ais.kystverket import get_collector as kv_collector

        kv = kv_collector()
        try:
            if kv is not None:  # the app keeps a live connection (see ais/kystverket.py)
                rows = kv.snapshot()
                if not rows and kv.last_error:
                    errors.append(f"kystverket: {kv.last_error}")
            else:  # CLI `stv ingest-ais --once`: short sample
                rows = fetch_kystverket(settings)
            batches.append(rows)
            used.append(f"kystverket:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"kystverket: {exc}")
    from storningsverket.ais.keyed import aishub_configured, barentswatch_configured, fetch_aishub, fetch_barentswatch

    if barentswatch_configured(settings) and feed_on(settings, "barentswatch"):
        try:
            rows = fetch_barentswatch(settings)
            batches.append(rows)
            used.append(f"barentswatch:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"barentswatch: {type(exc).__name__}: {str(exc)[:160]}")
    if aishub_configured(settings) and feed_on(settings, "aishub"):
        try:
            rows = fetch_aishub(settings)
            batches.append(rows)
            used.append(f"aishub:{len(rows)}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"aishub: {str(exc)[:160]}")
    if resolve_key(settings) and feed_on(settings, "aisstream"):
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
            from storningsverket.ais.aisstream import redact as _redact

            errors.append(_redact(f"aisstream: {type(exc).__name__}: {str(exc)[:160]}", resolve_key(settings)))
    try:  # v0.5.0 feed health (status bar)
        from storningsverket.feedhealth import note

        errs = {e.split(":", 1)[0].strip().lower(): e for e in errors}
        seen = set()
        for u in used:
            name, _, n = u.partition(":")
            fid = "egna" if name.startswith("egen") else name
            seen.add(fid)
            err = errs.get("egen mottagare" if fid == "egna" else fid)
            note(fid, int(n or 0), err.split(":", 1)[1].strip() if err else None)
        for k, e in errs.items():
            fid = "egna" if k.startswith("egen") else k
            if fid not in seen:
                note(fid, 0, e.split(":", 1)[1].strip() if ":" in e else e)
    except Exception:  # noqa: BLE001 - health is cosmetic
        pass
    merged = _merge(batches)
    _carry_static(settings, merged)
    ts = utcnow_iso()
    res = settings.aggregation.h3_resolution
    for rec in merged:
        # Keep the source's own position time (Digitraffic timestampExternal etc.): the
        # snapshot time repeats stale positions and fakes jumps when a feed lags.
        rec["pos_ts"] = rec.get("ts") if rec.get("ts") and rec.get("ts") <= ts else ts
        rec["ts"] = ts
        rec["h3_cell"] = cell_to_h3(rec["lat"], rec["lon"], res) if rec.get("lat") is not None else None
    source = "+".join(used) if used else "none"
    ok = not errors or bool(merged)
    with session(settings.db_path) as conn:
        insert_ais_observations(conn, merged)
        record_ais_run(conn, source=source, n_vessels=len(merged), ok=ok, error="; ".join(errors) or None)
        spoof = {"n_new": 0, "n_events": 0}
        if merged and settings.vessel_spoofing.enabled:
            from storningsverket.spoof.run import run_vessel_spoof_detection
            mmsis = sorted({str(r.get("mmsi")) for r in merged if r.get("mmsi")})
            spoof = run_vessel_spoof_detection(conn, settings, snapshot_ts=ts, mmsis=mmsis)
    result = {
        "ok": ok,
        "source": source,
        "n_vessels": len(merged),
        "used": used,
        "errors": errors,
        "ts": ts,
        "spoof": spoof,
    }
    print(f"ais ingest {'ok' if ok else 'partial'} source={source} n={len(merged)}" + (f" errors={errors}" if errors else ""))
    return result


_STATIC_FIELDS = ("name", "ship_type", "callsign", "imo", "destination")
_STATIC_BY_DB: dict[str, dict[str, dict[str, Any]]] = {}
_STATIC_MAX = 60000


def _carry_static(settings: Settings, merged: list[dict[str, Any]]) -> None:
    """Keep name/ship type between snapshots and app restarts.

    Static AIS (type 5/24) is only sent every few minutes, so a fresh aisstream connection first
    sees bare positions; without this every ship would be grey (unknown type) for minutes after
    each start. Seeded once from the last stored snapshot (cheap: ts index), then kept in memory.
    """
    key = str(settings.db_path)
    cache = _STATIC_BY_DB.get(key)
    if cache is None:
        cache = _STATIC_BY_DB[key] = {}
        try:
            from storningsverket.db import latest_vessels

            with session(settings.db_path) as conn:
                for r in latest_vessels(conn):
                    st = {k: r.get(k) for k in _STATIC_FIELDS if r.get(k) is not None}
                    if st and r.get("mmsi"):
                        cache[str(r["mmsi"])] = st
        except Exception:  # noqa: BLE001
            pass
    for rec in merged:
        mmsi = str(rec.get("mmsi") or "")
        if not mmsi:
            continue
        known = cache.get(mmsi)
        if known:
            for k, v in known.items():
                if rec.get(k) is None or rec.get(k) == "":
                    rec[k] = v
        st = {k: rec.get(k) for k in _STATIC_FIELDS if rec.get(k) not in (None, "")}
        if st:
            if len(cache) >= _STATIC_MAX and mmsi not in cache:
                cache.pop(next(iter(cache)))
            cache[mmsi] = {**(known or {}), **st}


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
