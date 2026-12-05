"""One-shot and looped ADS-B ingest into SQLite."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from storningsverket.adsb.aggregate import aggregate_hexes
from storningsverket.adsb.client import (
    AdsbFetchError,
    fetch_opensky,
    fetch_readsb,
    fetch_v2_point,
    merge_opensky,
)
from storningsverket.adsb.baseline import load_baselines, update_baselines
from storningsverket.adsb.baseline import lookup as baseline_lookup
from storningsverket.adsb.flag import flag_observation
from storningsverket.adsb.normalize import extract_aircraft_list, normalize_aircraft, payload_timestamp
from storningsverket.config import Settings
from storningsverket.db import insert_observations, record_run, session, upsert_hex_stats, utcnow_iso
from storningsverket.geo import cell_to_h3


def _ts_iso(payload: dict[str, Any]) -> str:
    epoch = payload_timestamp(payload)
    if epoch is None:
        return utcnow_iso()
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def process_payload(
    payload: dict[str, Any],
    settings: Settings,
    source: str,
    baselines: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    ts_iso = _ts_iso(payload)
    flagged: list[dict[str, Any]] = []
    for raw in extract_aircraft_list(payload):
        obs = normalize_aircraft(raw, source=raw.get("_src") or source, ts_iso=ts_iso)
        obs = flag_observation(obs, settings.flagging, baseline_lookup(baselines, obs))
        if raw.get("_stale"):
            # Carried from a tile fetched in an earlier cycle: map only, never analysed.
            obs["excluded_reason"] = "stale_tile"
            obs["degraded"] = False
            obs["low_nic"] = obs["low_nacp"] = False
        if obs.get("lat") is not None and obs.get("lon") is not None and not obs.get("excluded_reason"):
            obs["h3_cell"] = cell_to_h3(obs["lat"], obs["lon"], settings.aggregation.h3_resolution)
        else:
            obs["h3_cell"] = None
        flagged.append(obs)

    hexes = aggregate_hexes(flagged, settings.aggregation)
    db_rows = []
    for obs in flagged:
        db_rows.append(
            {
                "ts": obs["ts"],
                "icao": obs["icao"],
                "source": obs.get("source"),
                "msg_type": obs.get("msg_type"),
                "flight": obs.get("flight"),
                "lat": obs.get("lat"),
                "lon": obs.get("lon"),
                "alt_baro": obs.get("alt_baro"),
                "gs": obs.get("gs"),
                "track": obs.get("track"),
                "ac_type": obs.get("ac_type"),
                "reg": obs.get("reg"),
                "ac_desc": obs.get("ac_desc"),
                "operator": obs.get("operator"),
                "squawk": obs.get("squawk"),
                "category": obs.get("category"),
                "db_flags": obs.get("db_flags"),
                "nic_basis": obs.get("nic_basis"),
                "nic_floor": obs.get("nic_floor"),
                "nic": obs.get("nic"),
                "nac_p": obs.get("nac_p"),
                "sil": obs.get("sil"),
                "rc": obs.get("rc"),
                "gps_ok_before": obs.get("gps_ok_before"),
                "degraded": 1 if obs.get("degraded") else 0,
                "low_nic": 1 if obs.get("low_nic") else 0,
                "low_nacp": 1 if obs.get("low_nacp") else 0,
                "integrity_unknown": 1 if obs.get("integrity_unknown") else 0,
                "excluded_reason": obs.get("excluded_reason"),
                "h3_cell": obs.get("h3_cell"),
            }
        )
    n_degraded = sum(1 for row in db_rows if row["degraded"])
    n_excluded = sum(1 for row in db_rows if row["excluded_reason"])
    return {
        "ts": ts_iso,
        "source": source,
        "observations": db_rows,
        "hexes": hexes,
        "n_aircraft": len(db_rows),
        "n_degraded": n_degraded,
        "n_excluded": n_excluded,
        "meta": payload.get("_meta") or {},
    }


def merge_local(payload: dict[str, Any] | None, local: list[dict[str, Any]]) -> dict[str, Any]:
    """Own receiver wins on the same ICAO hex (fresher, our own antenna). Network data only
    fills fields the receiver does not send (type, registration, operator ...). An SBS feed
    has no NIC/NACp, so the network's integrity values are not mixed into it either."""
    out = dict(payload) if payload else {"now": time.time(), "_meta": {"source": "egen"}}
    key = "aircraft" if isinstance(out.get("aircraft"), list) and not isinstance(out.get("ac"), list) else "ac"
    by: dict[str, dict[str, Any]] = {}
    for a in extract_aircraft_list(out):
        hx = str(a.get("hex") or "").lower()
        if hx:
            by[hx] = a
    for rec in local:
        hx = str(rec.get("hex") or "").lower()
        if not hx:
            continue
        net = by.get(hx)
        if net is None:
            by[hx] = dict(rec)
            continue
        merged = {k: v for k, v in net.items() if k not in ("lat", "lon", "lastPosition", "seen_pos", "nic", "nac_p", "sil", "rc", "mlat", "tisb", "type", "_stale")}
        merged.update({k: v for k, v in rec.items() if v is not None})
        # seen by the network too: keep the own sensor as the source and say who also saw it
        net_name = str((out.get("_meta") or {}).get("source") or "nät").split("+")[0]
        merged["_src"] = f"{rec.get('_src') or 'egen'}+{net_name}"
        by[hx] = merged
    out[key] = list(by.values())
    return out


def _local_aircraft(settings: Settings) -> tuple[list[dict[str, Any]], str]:
    try:
        from storningsverket.receivers.manager import get_manager

        mgr = get_manager()
        if mgr is not None and mgr.by_family("adsb"):
            kinds = sorted({i.kind for i in mgr.by_family("adsb")})
            return mgr.aircraft(), "egen:" + "/".join(kinds)
    except Exception:  # noqa: BLE001 - own receiver is optional
        pass
    return [], ""


def ingest_once(settings: Settings, *, prefer_readsb: bool = True) -> dict[str, Any]:
    error = None
    source = "none"
    payload: dict[str, Any] | None = None
    from storningsverket.feeds import is_on as feed_on

    local, local_label = _local_aircraft(settings) if feed_on(settings, "egna") else ([], "")
    if not feed_on(settings, "adsb"):
        # paused in REGLAGE: no network fetch; own sensors (if any) still feed the picture
        payload = {"ac": [], "now": time.time(), "_meta": {"source": "pausad"}}
        source = "pausad"
    if payload is None and prefer_readsb and settings.adsb.readsb_url:
        try:
            payload = fetch_readsb(settings.adsb.readsb_url)
            source = "readsb"
        except Exception as exc:  # noqa: BLE001 — surface in ingest_runs
            error = f"readsb misslyckades: {exc}"
    if payload is None:
        try:
            if settings.coverage.enabled:
                from storningsverket.adsb.coverage import fetch_region

                payload = fetch_region(settings)
            else:
                payload = fetch_v2_point(settings)
            source = (payload.get("_meta") or {}).get("source") or "network"
            if settings.adsb.opensky:
                try:
                    payload = merge_opensky(payload, fetch_opensky(settings))
                    payload.setdefault("_meta", {})
                except Exception as exc:  # noqa: BLE001 — complement must not fail ingest
                    payload.setdefault("_meta", {})
                    payload["_meta"]["opensky_error"] = str(exc)
        except AdsbFetchError as exc:
            if not local:
                with session(settings.db_path) as conn:
                    record_run(
                        conn,
                        source="failed",
                        n_aircraft=0,
                        n_degraded=0,
                        n_excluded=0,
                        ok=False,
                        error=str(exc),
                    )
                raise
            # network down: the own receiver alone keeps the picture alive
            payload, source, error = None, "none", f"nätkällor: {exc}"
    net_source = source
    try:  # v0.5.0 feed health (status bar)
        from storningsverket.feedhealth import note

        if feed_on(settings, "adsb"):
            n_net = len((payload or {}).get("ac") or []) if net_source not in ("none", "pausad") else 0
            note("adsb", n_net, error if n_net == 0 else None)
        if local_label or (feed_on(settings, "egna") and local):
            note("egna", len(local), None)
    except Exception:  # noqa: BLE001
        pass
    if local_label:
        payload = merge_local(payload, local)
        source = (local_label if source == "none" else f"{source}+{local_label}")
    baselines = None
    if settings.flagging.baseline:
        with session(settings.db_path) as conn:
            baselines = load_baselines(
                conn,
                min_icao=settings.flagging.baseline_min_icao,
                min_type=settings.flagging.baseline_min_type,
            )
    # per aircraft: own-sensor targets carry "_src" (egen:<typ>); the rest keep the network name
    result = process_payload(payload, settings, net_source if net_source != "none" else source, baselines)
    result["source"] = source
    with session(settings.db_path) as conn:
        insert_observations(conn, result["observations"])
        upsert_hex_stats(conn, result["hexes"])
        if settings.flagging.baseline:
            calm = {h["h3_cell"] for h in result["hexes"] if h.get("band") == "green"}
            result["baseline_samples"] = update_baselines(conn, result["observations"], allow_cells=calm, ts=result["ts"])
        try:
            from storningsverket.adsb.crosscheck import run_crosscheck

            result["crosscheck"] = run_crosscheck(conn, settings, result)
        except Exception as exc:  # noqa: BLE001 — cross-check must never break ingest
            result["crosscheck"] = {"ok": False, "error": str(exc)}
        try:
            from storningsverket.spoof.run import run_spoof_detection

            icaos = sorted({r["icao"] for r in result["observations"] if r.get("icao") and not r.get("excluded_reason")})
            result["spoof"] = run_spoof_detection(conn, settings, snapshot_ts=result["ts"], icaos=icaos)
        except Exception as exc:  # noqa: BLE001 — spoofing must never break ingest
            result["spoof"] = {"error": str(exc)}
        try:
            from storningsverket.db import prune_old

            result["pruned"] = prune_old(conn, settings)
        except Exception as exc:  # noqa: BLE001 — housekeeping must never break ingest
            result["pruned"] = {"error": str(exc)}
        record_run(
            conn,
            source=source,
            n_aircraft=result["n_aircraft"],
            n_degraded=result["n_degraded"],
            n_excluded=result["n_excluded"],
            ok=True,
            error=error,
        )
    try:
        from storningsverket.notify import notify_from_db

        result["notified"] = notify_from_db(settings)
    except Exception as exc:  # noqa: BLE001 — a notification must never break ingest
        result["notified"] = [{"error": str(exc)}]
    return result


def ingest_loop(settings: Settings, *, once: bool = False) -> None:
    interval = max(1, int(settings.adsb.poll_seconds))
    while True:
        started = time.monotonic()
        try:
            result = ingest_once(settings)
            print(
                f"ingest ok source={result['source']} n={result['n_aircraft']} "
                f"degraded={result['n_degraded']} excluded={result['n_excluded']}",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"ingest error: {exc}", flush=True)
        if once:
            return
        sleep_for = interval - (time.monotonic() - started)
        if sleep_for > 0:
            time.sleep(sleep_for)
