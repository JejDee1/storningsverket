"""Live debug snapshot for the DEBUG window. Never includes secrets."""

from __future__ import annotations

import os
import platform
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storningsverket import __version__
from storningsverket.config import Settings

_SECRET_RE = re.compile(
    r"(AISSTREAM_API_KEY|STV_AISSTREAM_KEY|AISHUB_USERNAME|BARENTSWATCH_CLIENT|"
    r"api[_-]?key|client_secret|password|token|authorization)\s*[=:]\s*\S+",
    re.I,
)
_KEYISH = re.compile(r"\b[A-Fa-f0-9]{24,}\b")


def _redact(text: str) -> str:
    text = _SECRET_RE.sub(r"\1=•••", text)
    # long hex-looking tokens
    return _KEYISH.sub("•••", text)


def _cpu_mem() -> dict[str, Any]:
    out: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "pid": os.getpid(),
    }
    try:
        import resource
        ru = resource.getrusage(resource.RUSAGE_SELF)
        out["cpu_user_s"] = round(ru.ru_utime, 2)
        out["cpu_system_s"] = round(ru.ru_stime, 2)
        # ru_maxrss is kilobytes on Linux, bytes on macOS
        rss = ru.ru_maxrss
        if sys.platform != "darwin":
            rss *= 1024
        out["rss_mb"] = round(rss / 1e6, 1)
    except Exception:
        pass
    try:
        load = os.getloadavg()
        out["loadavg"] = [round(x, 2) for x in load]
    except OSError:
        pass
    return out


def _log_tail(settings: Settings, n: int = 80) -> list[str]:
    root = Path(settings.resolved_data_dir) / "logs"
    if not root.is_dir():
        # also check next to config
        candidates = []
    else:
        candidates = sorted(root.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    # Wine/serve may log to a file next to the cwd
    for extra in (Path("stv.log"), Path("serve.log")):
        if extra.is_file():
            candidates.append(extra)
    if not candidates:
        return []
    try:
        lines = candidates[0].read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
        return [_redact(x) for x in lines]
    except OSError:
        return []


def snapshot(settings: Settings, app_state: Any | None = None) -> dict[str, Any]:
    from storningsverket.ais.aisstream import get_collector as get_aisstream
    from storningsverket.ais.kystverket import get_collector as get_kystverket
    from storningsverket.receivers.manager import get_manager

    aisstream = get_aisstream()
    kyst = get_kystverket()
    mgr = get_manager()
    sources = []
    if aisstream is not None:
        st = aisstream.status()
        sources.append({"id": "aisstream", "status": st})
    if kyst is not None:
        sources.append({"id": "kystverket", "status": kyst.status()})
    sensors = []
    if mgr is not None:
        try:
            sensors = mgr.status() if hasattr(mgr, "status") else getattr(mgr, "snapshot_status", lambda: [])()
        except Exception as exc:  # noqa: BLE001
            sensors = [{"error": type(exc).__name__}]
    cfg_path = str(settings.config_path) if settings.config_path else None
    data_dir = str(settings.resolved_data_dir)
    return {
        "version": __version__,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_path": cfg_path,
        "data_dir": data_dir,
        "db_path": str(settings.db_path),
        "runtime": _cpu_mem(),
        "sources": sources,
        "sensors": sensors,
        "ingest_error": getattr(app_state, "last_ingest_error", None) if app_state is not None else None,
        "ais_error": getattr(app_state, "last_ais_error", None) if app_state is not None else None,
        "report_error": getattr(app_state, "last_report_error", None) if app_state is not None else None,
        "log_tail": _log_tail(settings),
        "note": "Nycklar och hemligheter är bortredigerade.",
    }


def as_text(data: dict[str, Any]) -> str:
    import json
    return _redact(json.dumps(data, ensure_ascii=False, indent=2, default=str))
