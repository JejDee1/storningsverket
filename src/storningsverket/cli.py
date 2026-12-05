"""Command-line entry: ingest, serve, stop. Works on Windows and POSIX."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

from storningsverket import __version__
from storningsverket.config import load_settings


def _pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _write_pid(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(os.getpid()), encoding="utf-8")


def cmd_ingest(args: argparse.Namespace) -> int:
    settings = load_settings(args.config)
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    from storningsverket.adsb.ingest import ingest_loop

    ingest_loop(settings, once=args.once)
    return 0


def cmd_ingest_ais(args: argparse.Namespace) -> int:
    settings = load_settings(args.config)
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    from storningsverket.ais.ingest import ingest_ais_loop

    ingest_ais_loop(settings, once=args.once)
    return 0


def cmd_localize(args: argparse.Namespace) -> int:
    import json
    from storningsverket.db import insert_localization, latest_observations, session
    from storningsverket.localize import localize_observations

    settings = load_settings(args.config)
    with session(settings.db_path) as conn:
        # Use a wider window than "latest snapshot" — all observations in DB is too much
        # for a first cut; take the most recent snapshot plus we also accept any stored rows
        # with the latest ts. Full history localization comes with the trend milestone.
        rows = latest_observations(conn, limit=20000)
        result = localize_observations(rows, settings, heatmap=True)
        if result.get("heatmap"):
            from storningsverket.db import insert_heatmap

            insert_heatmap(conn, result["heatmap"], ts=rows[0]["ts"] if rows else None)
            hm = result["heatmap"]
            result["heatmap"] = {k: v for k, v in hm.items() if k != "cells"}
        for key in ("horizon", "nls"):
            block = result.get(key)
            if not block:
                insert_localization(
                    conn, method=key, lat=None, lon=None, rms_km=None, n_samples=0, detail=json.dumps(result)
                )
                continue
            insert_localization(
                conn,
                method=str(block.get("method") or key),
                lat=block.get("lat"),
                lon=block.get("lon"),
                rms_km=block.get("rms_km") or block.get("cost"),
                n_samples=int(block.get("n_samples") or 0),
                detail=json.dumps(block),
            )
    print(json.dumps(result, indent=2, default=str))
    return 0


def cmd_import_notam(args: argparse.Namespace) -> int:
    from storningsverket.db import session, upsert_notams
    from storningsverket.notam import load_notam_dir, load_notam_file

    settings = load_settings(args.config)
    path = Path(args.path) if args.path else settings.resolved_data_dir / "notam"
    rows = load_notam_dir(path) if path.is_dir() else load_notam_file(path)
    with session(settings.db_path) as conn:
        n = upsert_notams(conn, rows)
    print(f"imported {n} notams from {path}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    settings = load_settings(args.config)
    if args.config:
        # uvicorn builds the app through the factory, which loads settings again without
        # arguments: pass the explicit --config on so its database/data_dir are honoured.
        os.environ["STV_CONFIG"] = str(Path(args.config).resolve())
    settings.resolved_data_dir.mkdir(parents=True, exist_ok=True)
    host = args.host or settings.host
    port = args.port or settings.port
    if not args.no_pid:
        _write_pid(settings.pid_path())
    try:
        import uvicorn

        uvicorn.run(
            "storningsverket.api.main:create_app",
            factory=True,
            host=host,
            port=port,
            log_level="info",
        )
    finally:
        pid_path = settings.pid_path()
        if pid_path.is_file():
            try:
                if pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    pid_path.unlink()
            except OSError:
                pass
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    settings = load_settings(args.config)
    pid_path = settings.pid_path()
    if not pid_path.is_file():
        print("No pid file; is the server running?", file=sys.stderr)
        return 1
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except ValueError:
        print("Invalid pid file", file=sys.stderr)
        return 1
    if not _pid_running(pid):
        pid_path.unlink(missing_ok=True)
        print("Process already stopped")
        return 0
    sig = getattr(signal, "SIGTERM", signal.SIGINT)
    os.kill(pid, sig)
    print(f"Sent stop signal to pid {pid}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from storningsverket.report import write_daily_report

    settings = load_settings(args.config)
    meta = write_daily_report(settings, args.date or None)
    print(meta["summary"])
    print("--- Bluesky-text (" + str(meta["bluesky_chars"]) + " tecken, postas inte automatiskt) ---")
    print(meta["bluesky"])
    print("Filer i " + meta["dir"])
    return 0


def cmd_notify_test(args: argparse.Namespace) -> int:
    import sys as _sys

    from storningsverket.notify import send_toast

    settings = load_settings(args.config)
    ok = send_toast(
        "Störningsverket – testnotis",
        f"Så här ser ett P1-larm inom {settings.notifications.radius_km:.0f} km från {settings.home.name} ut.",
        backend=settings.notifications.backend,
    )
    if ok:
        print("Notis visad.")
    elif not _sys.platform.startswith("win"):
        print("Notiser finns bara på Windows; här görs ingenting.")
    else:
        print("Kunde inte visa notis (kontrollera att notiser är påslagna i Windows-inställningarna).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="storningsverket",
        description="Störningsverket – Pejl m/26: local GNSS interference detection. Runs on a Windows or Linux PC.",
    )
    parser.add_argument("--config", help="Path to config.yaml")
    parser.add_argument("--version", action="version", version=f"storningsverket {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    ingest = sub.add_parser("ingest-adsb", help="Poll free ADS-B sources into SQLite")
    ingest.add_argument("--once", action="store_true", help="Fetch one snapshot and exit")
    ingest.set_defaults(func=cmd_ingest)

    ingest_ais = sub.add_parser("ingest-ais", help="Poll free AIS sources into SQLite")
    ingest_ais.add_argument("--once", action="store_true", help="Fetch one snapshot and exit")
    ingest_ais.set_defaults(func=cmd_ingest_ais)

    loc = sub.add_parser("localize", help="Estimate jammer location from stored ADS-B observations")
    loc.set_defaults(func=cmd_localize)

    notam = sub.add_parser("import-notam", help="Import ICAO-text or JSON NOTAMs from a file or data/notam/")
    notam.add_argument("path", nargs="?", help="File or directory (default data/notam)")
    notam.set_defaults(func=cmd_import_notam)

    rp = sub.add_parser("report", help="Write the open daily report (GeoJSON, CSV, Swedish summary, Bluesky text)")
    rp.add_argument("--date", help="UTC day YYYY-MM-DD (default: yesterday)")
    rp.set_defaults(func=cmd_report)

    nt = sub.add_parser("notify-test", help="Show a test Windows notification (no-op on Linux/macOS)")
    nt.set_defaults(func=cmd_notify_test)

    serve = sub.add_parser("serve", help="Start the local dashboard (ingest loop + API)")
    serve.add_argument("--host", help="Bind host (default 127.0.0.1)")
    serve.add_argument("--port", type=int, help="Bind port (default 8000)")
    serve.add_argument("--no-pid", action="store_true", help="Do not write a pid file")
    serve.set_defaults(func=cmd_serve)

    stop = sub.add_parser("stop", help="Stop a background serve process started with the pid file")
    stop.set_defaults(func=cmd_stop)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)
