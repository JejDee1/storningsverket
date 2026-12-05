"""SQLite persistence. Cross-platform, no server process required."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    icao TEXT NOT NULL,
    source TEXT,
    msg_type TEXT,
    flight TEXT,
    lat REAL,
    lon REAL,
    alt_baro REAL,
    nic INTEGER,
    nac_p INTEGER,
    sil INTEGER,
    rc INTEGER,
    gps_ok_before REAL,
    degraded INTEGER NOT NULL DEFAULT 0,
    low_nic INTEGER NOT NULL DEFAULT 0,
    low_nacp INTEGER NOT NULL DEFAULT 0,
    integrity_unknown INTEGER NOT NULL DEFAULT 0,
    excluded_reason TEXT,
    h3_cell TEXT
);
CREATE INDEX IF NOT EXISTS idx_obs_ts ON observations(ts);
CREATE INDEX IF NOT EXISTS idx_obs_h3 ON observations(h3_cell, ts);
CREATE INDEX IF NOT EXISTS idx_obs_icao ON observations(icao, ts);

CREATE TABLE IF NOT EXISTS hex_stats (
    h3_cell TEXT NOT NULL,
    bucket_start TEXT NOT NULL,
    bucket_seconds INTEGER NOT NULL,
    resolution INTEGER NOT NULL,
    n_good INTEGER NOT NULL,
    n_bad INTEGER NOT NULL,
    n_unknown INTEGER NOT NULL,
    pct_bad REAL NOT NULL,
    band TEXT NOT NULL,
    PRIMARY KEY (h3_cell, bucket_start, bucket_seconds)
);
CREATE INDEX IF NOT EXISTS idx_hex_bucket ON hex_stats(bucket_start, band);

CREATE TABLE IF NOT EXISTS ingest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    source TEXT,
    n_aircraft INTEGER NOT NULL DEFAULT 0,
    n_degraded INTEGER NOT NULL DEFAULT 0,
    n_excluded INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    error TEXT
);

CREATE TABLE IF NOT EXISTS ais_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    mmsi TEXT NOT NULL,
    source TEXT,
    name TEXT,
    ship_type INTEGER,
    lat REAL,
    lon REAL,
    sog REAL,
    cog REAL,
    heading INTEGER,
    nav_stat INTEGER,
    h3_cell TEXT
);
CREATE INDEX IF NOT EXISTS idx_ais_ts ON ais_observations(ts);
CREATE INDEX IF NOT EXISTS idx_ais_mmsi ON ais_observations(mmsi, ts);

CREATE TABLE IF NOT EXISTS ais_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    source TEXT,
    n_vessels INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    error TEXT
);

CREATE TABLE IF NOT EXISTS localizations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    method TEXT NOT NULL,
    lat REAL,
    lon REAL,
    rms_km REAL,
    n_samples INTEGER,
    detail TEXT
);

CREATE TABLE IF NOT EXISTS gnss_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    sensor_id TEXT,
    kind TEXT NOT NULL,
    detail TEXT,
    lat REAL,
    lon REAL,
    alt_m REAL,
    mean_cno REAL,
    jam_ind INTEGER
);
CREATE INDEX IF NOT EXISTS idx_gnss_events_ts ON gnss_events(ts);

CREATE TABLE IF NOT EXISTS spoof_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    icao TEXT NOT NULL,
    flight TEXT,
    kind TEXT NOT NULL,
    priority TEXT NOT NULL,
    lat REAL,
    lon REAL,
    prev_lat REAL,
    prev_lon REAL,
    nic INTEGER,
    value REAL,
    detail TEXT,
    UNIQUE(icao, kind, ts)
);
CREATE INDEX IF NOT EXISTS idx_spoof_ts ON spoof_events(ts);

CREATE TABLE IF NOT EXISTS nic_baseline (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,
    hist TEXT NOT NULL,
    floor INTEGER,
    updated TEXT,
    PRIMARY KEY (kind, key)
);

CREATE TABLE IF NOT EXISTS crosscheck_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    primary_source TEXT,
    secondary_source TEXT,
    n_common INTEGER,
    n_agree INTEGER,
    n_disagree INTEGER,
    n_deg_checked INTEGER,
    n_deg_confirmed INTEGER,
    dt_s REAL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_xsrc_ts ON crosscheck_runs(ts);

CREATE TABLE IF NOT EXISTS heatmaps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    method TEXT,
    area_50_km2 REAL,
    area_90_km2 REAL,
    peak_lat REAL,
    peak_lon REAL,
    data TEXT NOT NULL
);

-- v0.5.0: automatic jammer estimates (one row per source and run; track_id links runs)
CREATE TABLE IF NOT EXISTS jam_estimates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    track_id INTEGER,
    lat REAL,
    lon REAL,
    area_50_km2 REAL,
    area_90_km2 REAL,
    quality TEXT,
    r_power_km REAL,
    n_aircraft INTEGER,
    n_boundary INTEGER,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_jam_ts ON jam_estimates(ts);
CREATE INDEX IF NOT EXISTS idx_obs_ts_icao ON observations(ts, icao);

CREATE TABLE IF NOT EXISTS notifications_sent (
    key TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    title TEXT,
    ok INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notam_id TEXT NOT NULL,
    source TEXT,
    location TEXT,
    start TEXT,
    end TEXT,
    text TEXT,
    lat REAL,
    lon REAL,
    radius_nm REAL,
    gnss_related INTEGER NOT NULL DEFAULT 0,
    raw TEXT,
    UNIQUE(notam_id, start)
);
"""


# Columns added after v0.1.0. Older databases are migrated in place with
# ALTER TABLE ... ADD COLUMN (SQLite keeps existing rows, new columns are NULL).
EXTRA_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "observations": [
        ("gs", "REAL"),
        ("track", "REAL"),
        ("ac_type", "TEXT"),
        ("nic_basis", "TEXT"),
        ("nic_floor", "INTEGER"),
        ("xsrc", "INTEGER"),
        ("xsrc_note", "TEXT"),
        ("reg", "TEXT"),
        ("ac_desc", "TEXT"),
        ("operator", "TEXT"),
        ("squawk", "TEXT"),
        ("category", "TEXT"),
        ("db_flags", "INTEGER"),
    ],
    "ais_observations": [
        ("callsign", "TEXT"),
        ("imo", "TEXT"),
        ("destination", "TEXT"),
        ("pos_ts", "TEXT"),
    ],
    "spoof_events": [
        ("target_kind", "TEXT"),
        ("mmsi", "TEXT"),
    ],
}


def _migrate(conn: sqlite3.Connection) -> None:
    for table, cols in EXTRA_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, decl in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    # v0.4.0: early per-ship AIS cluster events (one per MMSI, P1) were false alarms
    # in busy harbours; clusters are now one KLUSTER-… event per cluster at P2.
    try:
        conn.execute("DELETE FROM spoof_events WHERE kind = 'cluster' AND target_kind = 'vessel' AND icao NOT LIKE 'KLUSTER-%'")
    except sqlite3.OperationalError:
        pass


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


@contextmanager
def session(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


OBSERVATION_COLUMNS = [
    "ts", "icao", "source", "msg_type", "flight", "lat", "lon", "alt_baro",
    "nic", "nac_p", "sil", "rc", "gps_ok_before", "degraded", "low_nic",
    "low_nacp", "integrity_unknown", "excluded_reason", "h3_cell",
    "gs", "track", "ac_type", "nic_basis", "nic_floor",
    "reg", "ac_desc", "operator", "squawk", "category", "db_flags",
]


def insert_observations(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    cols = OBSERVATION_COLUMNS
    conn.executemany(
        f"INSERT INTO observations ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})",
        [{c: r.get(c) for c in cols} for r in rows],
    )
    return len(rows)


def upsert_hex_stats(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT INTO hex_stats (
            h3_cell, bucket_start, bucket_seconds, resolution,
            n_good, n_bad, n_unknown, pct_bad, band
        ) VALUES (
            :h3_cell, :bucket_start, :bucket_seconds, :resolution,
            :n_good, :n_bad, :n_unknown, :pct_bad, :band
        )
        ON CONFLICT(h3_cell, bucket_start, bucket_seconds) DO UPDATE SET
            n_good=excluded.n_good,
            n_bad=excluded.n_bad,
            n_unknown=excluded.n_unknown,
            pct_bad=excluded.pct_bad,
            band=excluded.band,
            resolution=excluded.resolution
        """,
        rows,
    )
    return len(rows)


def record_run(
    conn: sqlite3.Connection,
    *,
    source: str,
    n_aircraft: int,
    n_degraded: int,
    n_excluded: int,
    ok: bool,
    error: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO ingest_runs (ts, source, n_aircraft, n_degraded, n_excluded, ok, error)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (utcnow_iso(), source, n_aircraft, n_degraded, n_excluded, 1 if ok else 0, error),
    )


def latest_run(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM ingest_runs ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def latest_observations(conn: sqlite3.Connection, limit: int = 20000) -> list[dict[str, Any]]:
    last = conn.execute("SELECT MAX(ts) AS ts FROM observations").fetchone()
    if not last or not last["ts"]:
        return []
    rows = conn.execute(
        """
        SELECT * FROM observations
        WHERE ts = ?
        ORDER BY degraded DESC, icao
        LIMIT ?
        """,
        (last["ts"], limit),
    ).fetchall()
    return [dict(r) for r in rows]


def latest_hexes(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    last = conn.execute("SELECT MAX(bucket_start) AS ts FROM hex_stats").fetchone()
    if not last or not last["ts"]:
        return []
    rows = conn.execute(
        "SELECT * FROM hex_stats WHERE bucket_start = ? ORDER BY pct_bad DESC",
        (last["ts"],),
    ).fetchall()
    return [dict(r) for r in rows]



def insert_ais_observations(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    cols = [
        "ts", "mmsi", "source", "name", "ship_type", "lat", "lon",
        "sog", "cog", "heading", "nav_stat", "h3_cell", "callsign", "imo", "destination", "pos_ts",
    ]
    conn.executemany(
        f"INSERT INTO ais_observations ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        [tuple(r.get(c) for c in cols) for r in rows],
    )
    return len(rows)


def record_ais_run(
    conn: sqlite3.Connection,
    *,
    source: str,
    n_vessels: int,
    ok: bool,
    error: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO ais_runs (ts, source, n_vessels, ok, error)
        VALUES (?, ?, ?, ?, ?)
        """,
        (utcnow_iso(), source, n_vessels, 1 if ok else 0, error),
    )


def latest_ais_run(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM ais_runs ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def latest_vessels(conn: sqlite3.Connection, limit: int = 20000) -> list[dict[str, Any]]:
    last = conn.execute("SELECT MAX(ts) AS ts FROM ais_observations").fetchone()
    if not last or not last["ts"]:
        return []
    rows = conn.execute(
        """
        SELECT * FROM ais_observations
        WHERE ts = ?
        ORDER BY name IS NULL, mmsi
        LIMIT ?
        """,
        (last["ts"], limit),
    ).fetchall()
    return [dict(r) for r in rows]



def insert_localization(
    conn: sqlite3.Connection,
    *,
    method: str,
    lat: float | None,
    lon: float | None,
    rms_km: float | None,
    n_samples: int,
    detail: str,
) -> None:
    conn.execute(
        """
        INSERT INTO localizations (ts, method, lat, lon, rms_km, n_samples, detail)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (utcnow_iso(), method, lat, lon, rms_km, n_samples, detail),
    )


def latest_localizations(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM localizations ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]



def hex_trends(conn: sqlite3.Connection, *, hours: float = 24.0) -> list[dict[str, Any]]:
    """Aggregate hex_stats across the map for each time bucket in the window."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=float(hours))).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = conn.execute(
        """
        SELECT bucket_start,
               SUM(n_good) AS n_good,
               SUM(n_bad) AS n_bad,
               SUM(n_unknown) AS n_unknown,
               SUM(CASE WHEN band = 'red' THEN 1 ELSE 0 END) AS n_red,
               SUM(CASE WHEN band = 'yellow' THEN 1 ELSE 0 END) AS n_yellow,
               SUM(CASE WHEN band = 'green' THEN 1 ELSE 0 END) AS n_green
        FROM hex_stats
        WHERE bucket_start >= ?
        GROUP BY bucket_start
        ORDER BY bucket_start
        """,
        (cutoff,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        good = d["n_good"] or 0
        bad = d["n_bad"] or 0
        d["pct_bad"] = (100.0 * max(0, bad - 1) / (good + bad)) if (good + bad) else 0.0
        out.append(d)
    return out


def ingest_history(conn: sqlite3.Connection, *, limit: int = 48) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT ts, source, n_aircraft, n_degraded, n_excluded, ok FROM ingest_runs ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]



def upsert_notams(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    conn.executemany(
        """
        INSERT INTO notams (
            notam_id, source, location, start, end, text, lat, lon, radius_nm, gnss_related, raw
        ) VALUES (
            :notam_id, :source, :location, :start, :end, :text, :lat, :lon, :radius_nm, :gnss_related, :raw
        )
        ON CONFLICT(notam_id, start) DO UPDATE SET
            source=excluded.source,
            location=excluded.location,
            end=excluded.end,
            text=excluded.text,
            lat=excluded.lat,
            lon=excluded.lon,
            radius_nm=excluded.radius_nm,
            gnss_related=excluded.gnss_related,
            raw=excluded.raw
        """,
        [{**r, "gnss_related": 1 if r.get("gnss_related") else 0} for r in rows],
    )
    return len(rows)


def list_notams(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM notams ORDER BY start IS NULL, start DESC").fetchall()]


SPOOF_COLUMNS = [
    "ts", "icao", "flight", "kind", "priority", "lat", "lon",
    "prev_lat", "prev_lon", "nic", "value", "detail",
    "target_kind", "mmsi",
]


def insert_spoof_events(conn: sqlite3.Connection, events: list[dict[str, Any]]) -> int:
    """Store spoofing events. The same (icao, kind, ts) is only stored once."""
    if not events:
        return 0
    before = conn.total_changes
    conn.executemany(
        f"INSERT OR IGNORE INTO spoof_events ({', '.join(SPOOF_COLUMNS)}) "
        f"VALUES ({', '.join(':' + c for c in SPOOF_COLUMNS)})",
        [{c: e.get(c) for c in SPOOF_COLUMNS} for e in events],
    )
    return conn.total_changes - before


def recent_track_rows(conn: sqlite3.Connection, *, since: str, icaos: list[str] | None = None) -> list[dict[str, Any]]:
    """Observation rows since ``since`` (ISO UTC), ordered for track analysis."""
    sql = (
        "SELECT ts, icao, flight, lat, lon, alt_baro, gs, track, nic, nac_p, ac_type, excluded_reason "
        "FROM observations WHERE ts >= ? AND excluded_reason IS NULL AND lat IS NOT NULL"
    )
    params: list[Any] = [since]
    if icaos is not None:
        if not icaos:
            return []
        # chunk to stay under SQLite's variable limit
        out: list[dict[str, Any]] = []
        for i in range(0, len(icaos), 500):
            chunk = icaos[i : i + 500]
            q = sql + f" AND icao IN ({', '.join('?' for _ in chunk)}) ORDER BY icao, ts"
            out.extend(dict(r) for r in conn.execute(q, [since, *chunk]).fetchall())
        return out
    return [dict(r) for r in conn.execute(sql + " ORDER BY icao, ts", params).fetchall()]



def recent_ais_track_rows(conn: sqlite3.Connection, *, since: str, mmsis: list[str] | None = None) -> list[dict[str, Any]]:
    """AIS rows since ``since`` (ISO UTC), ordered for vessel-spoof analysis."""
    sql = (
        "SELECT ts, pos_ts, mmsi, name, lat, lon, sog, cog, heading, nav_stat, ship_type, source "
        "FROM ais_observations WHERE ts >= ? AND lat IS NOT NULL AND lon IS NOT NULL"
    )
    params: list[Any] = [since]
    if mmsis is not None:
        if not mmsis:
            return []
        out: list[dict[str, Any]] = []
        for i in range(0, len(mmsis), 500):
            chunk = [str(x) for x in mmsis[i : i + 500]]
            q = sql + f" AND mmsi IN ({', '.join('?' for _ in chunk)}) ORDER BY mmsi, ts"
            out.extend(dict(r) for r in conn.execute(q, [since, *chunk]).fetchall())
        return out
    return [dict(r) for r in conn.execute(sql + " ORDER BY mmsi, ts", params).fetchall()]


def insert_gnss_event(conn: sqlite3.Connection, ev: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO gnss_events (ts, sensor_id, kind, detail, lat, lon, alt_m, mean_cno, jam_ind) VALUES (?,?,?,?,?,?,?,?,?)",
        (ev["ts"], ev.get("sensor_id"), ev["kind"], ev.get("detail"), ev.get("lat"), ev.get("lon"), ev.get("alt_m"),
         ev.get("mean_cno"), ev.get("jam_ind")),
    )


def gnss_events_since(conn: sqlite3.Connection, since: str, *, kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM gnss_events WHERE ts >= ?"
    params: list[Any] = [since]
    if kinds:
        sql += f" AND kind IN ({', '.join('?' for _ in kinds)})"
        params.extend(kinds)
    return [dict(r) for r in conn.execute(sql + " ORDER BY ts DESC", params).fetchall()]


def spoof_events_since(conn: sqlite3.Connection, since: str, *, until: str | None = None) -> list[dict[str, Any]]:
    if until:
        rows = conn.execute(
            "SELECT * FROM spoof_events WHERE ts >= ? AND ts <= ? ORDER BY ts DESC, id DESC", (since, until)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM spoof_events WHERE ts >= ? ORDER BY ts DESC, id DESC", (since,)).fetchall()
    return [dict(r) for r in rows]


def latest_observation_ts(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(ts) AS ts FROM observations").fetchone()
    return row["ts"] if row and row["ts"] else None


def insert_heatmap(conn: sqlite3.Connection, hm: dict[str, Any], *, ts: str | None = None) -> None:
    import json

    conn.execute(
        "INSERT INTO heatmaps (ts, method, area_50_km2, area_90_km2, peak_lat, peak_lon, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            ts or utcnow_iso(), hm.get("method"), hm.get("area_50_km2"), hm.get("area_90_km2"),
            (hm.get("peak") or {}).get("lat"), (hm.get("peak") or {}).get("lon"), json.dumps(hm),
        ),
    )


def latest_heatmap(conn: sqlite3.Connection, *, at_ts: str | None = None) -> dict[str, Any] | None:
    import json

    if at_ts:
        row = conn.execute("SELECT * FROM heatmaps WHERE ts <= ? ORDER BY ts DESC, id DESC LIMIT 1", (at_ts,)).fetchone()
    else:
        row = conn.execute("SELECT * FROM heatmaps ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return None
    hm = json.loads(row["data"])
    hm["ts"] = row["ts"]
    return hm


# --- Playback (historical frames) ---------------------------------------

def snapshot_times(conn: sqlite3.Connection, *, since: str, until: str | None = None) -> list[str]:
    if until:
        rows = conn.execute(
            "SELECT DISTINCT ts FROM observations WHERE ts >= ? AND ts <= ? ORDER BY ts", (since, until)
        ).fetchall()
    else:
        rows = conn.execute("SELECT DISTINCT ts FROM observations WHERE ts >= ? ORDER BY ts", (since,)).fetchall()
    return [r["ts"] for r in rows]


def observations_at(conn: sqlite3.Connection, ts: str, limit: int = 20000) -> tuple[str | None, list[dict[str, Any]]]:
    """The newest snapshot at or before ``ts``."""
    row = conn.execute("SELECT MAX(ts) AS ts FROM observations WHERE ts <= ?", (ts,)).fetchone()
    snap = row["ts"] if row and row["ts"] else None
    if not snap:
        return None, []
    rows = conn.execute(
        "SELECT * FROM observations WHERE ts = ? ORDER BY degraded DESC, icao LIMIT ?", (snap, limit)
    ).fetchall()
    return snap, [dict(r) for r in rows]


def hexes_at(conn: sqlite3.Connection, ts: str) -> list[dict[str, Any]]:
    row = conn.execute("SELECT MAX(bucket_start) AS b FROM hex_stats WHERE bucket_start <= ?", (ts,)).fetchone()
    if not row or not row["b"]:
        return []
    return [dict(r) for r in conn.execute(
        "SELECT * FROM hex_stats WHERE bucket_start = ? ORDER BY pct_bad DESC", (row["b"],)
    ).fetchall()]


def vessels_at(conn: sqlite3.Connection, ts: str, limit: int = 20000) -> list[dict[str, Any]]:
    row = conn.execute("SELECT MAX(ts) AS ts FROM ais_observations WHERE ts <= ?", (ts,)).fetchone()
    if not row or not row["ts"]:
        return []
    return [dict(r) for r in conn.execute(
        "SELECT * FROM ais_observations WHERE ts = ? ORDER BY mmsi LIMIT ?", (row["ts"], limit)
    ).fetchall()]


_LAST_PRUNE: dict[str, float] = {}


def prune_old(conn: sqlite3.Connection, settings: Any, *, force: bool = False) -> dict[str, int]:
    """Retention: drop raw rows older than ``coverage.retention_hours`` (at most once an hour).

    Aggregated hex buckets are kept longer (``hex_retention_days``); spoof events,
    localizations and reports are small and kept.
    """
    import time as _time
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz

    key = str(settings.db_path)
    now = _time.monotonic()
    if not force and now - _LAST_PRUNE.get(key, -1e9) < 3600:
        return {}
    _LAST_PRUNE[key] = now
    cov = settings.coverage
    if not cov.retention_hours or cov.retention_hours <= 0:
        return {}
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    cut = (_dt.now(_tz.utc) - _td(hours=float(cov.retention_hours))).strftime(fmt)
    out = {
        "observations": conn.execute("DELETE FROM observations WHERE ts < ?", (cut,)).rowcount,
        "ais_observations": conn.execute("DELETE FROM ais_observations WHERE ts < ?", (cut,)).rowcount,
    }
    if cov.hex_retention_days and cov.hex_retention_days > 0:
        hcut = (_dt.now(_tz.utc) - _td(days=float(cov.hex_retention_days))).strftime(fmt)
        out["hex_stats"] = conn.execute("DELETE FROM hex_stats WHERE bucket_start < ?", (hcut,)).rowcount
    return out
