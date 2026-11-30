"""Launcher for the packaged Störningsverket – Pejl m/26 app.

Starts the local web server and opens the dashboard in the default browser.
When frozen (PyInstaller), writable config, SQLite data and logs live under
%LOCALAPPDATA%\\Storningsverket (or $STV_USER_ROOT). The install directory
itself is treated as read-only.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

APP_FOLDER_NAME = "Storningsverket"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DASHBOARD_PATH = "/"
HEALTH_PATH = "/api/health"

# Used only if config.example.yaml was not bundled with the app.
_FALLBACK_CONFIG = """# Generated on first run of the packaged app.
data_dir: data
database: data/stv.sqlite
host: 127.0.0.1
port: 8000

home:
  name: Fotskal
  lat: 57.70
  lon: 12.40

zoom_presets_km: [5, 20, 50, 100, 200]

region:
  lat: 57.70
  lon: 12.40
  radius_nm: 250

adsb:
  sources:
    - adsb.fi
    - adsb.lol
    - airplanes.live
  poll_seconds: 60
  readsb_url: ""
  opensky: false
  user_agent: "storningsverket/0.1 (+https://github.com/JejDee1/storningsverket)"

flagging:
  nic_threshold: 7
  nacp_threshold: 8
  exclude_mlat: true
  exclude_tisb: true

aggregation:
  h3_resolution: 5
  bucket_seconds: 900
  min_sample_count: 5
  yellow_pct: 2.0
  red_pct: 10.0
"""


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def bundle_dir() -> Path:
    """Directory that holds bundled read-only assets (config example, static)."""
    if is_frozen():
        return Path(str(sys._MEIPASS))
    # packaging/launcher.py -> repository root
    return Path(__file__).resolve().parents[1]


def executable_dir() -> Path:
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return bundle_dir()


def user_data_root(*, windows: bool | None = None) -> Path:
    """Writable per-user root. Overridable with STV_USER_ROOT (tests / Linux).

    The *windows* flag selects the %LOCALAPPDATA% layout without flipping
    pathlib's flavour, so the branch can be unit-tested on Linux.
    """
    override = os.environ.get("STV_USER_ROOT")
    if override:
        return Path(override)
    if windows is None:
        windows = os.name == "nt"
    if windows:
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            base = str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_FOLDER_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_FOLDER_NAME
    return Path.home() / ".local" / "share" / APP_FOLDER_NAME


def find_example_config(bundle: Path | None = None) -> Path | None:
    root = bundle if bundle is not None else bundle_dir()
    candidates = [
        root / "config.example.yaml",
        root / "_internal" / "config.example.yaml",
        executable_dir() / "config.example.yaml",
        executable_dir() / "_internal" / "config.example.yaml",
    ]
    # Dev checkout: example sits at the repo root (same as bundle_dir()).
    seen: set[Path] = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None


def find_bundled_static(bundle: Path | None = None) -> Path | None:
    root = bundle if bundle is not None else bundle_dir()
    candidates = [
        root / "storningsverket" / "static",
        root / "static",
        executable_dir() / "_internal" / "storningsverket" / "static",
    ]
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def prepare_user_dirs(
    user_root: Path | None = None,
    bundle: Path | None = None,
) -> dict[str, Path]:
    """Create %LOCALAPPDATA%\\Storningsverket (or equivalent) and seed config.

    Existing config.yaml is left untouched so user edits survive upgrades.
    """
    root = Path(user_root) if user_root is not None else user_data_root()
    data = root / "data"
    logs = root / "logs"
    root.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    config = root / "config.yaml"
    created_config = False
    if not config.is_file():
        example = find_example_config(bundle)
        if example is not None:
            config.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            config.write_text(_FALLBACK_CONFIG, encoding="utf-8")
        created_config = True
    paths = {"root": root, "data": data, "logs": logs, "config": config}
    if created_config:
        paths["created_config"] = config
    return paths


def apply_runtime_env(paths: dict[str, Path]) -> None:
    """Point the app at the writable per-user tree and chdir there.

    Changing the working directory makes relative paths in config.yaml
    (data_dir: data, database: data/stv.sqlite) resolve under the user root.
    STV_DATA_DIR is also set so the data directory is unambiguous.
    """
    os.environ["STV_CONFIG"] = str(paths["config"])
    os.environ["STV_DATA_DIR"] = str(paths["data"])
    os.chdir(paths["root"])


def patch_frozen_static_dir(bundle: Path | None = None) -> Path | None:
    """If running frozen, make the API serve the bundled dashboard files."""
    static = find_bundled_static(bundle)
    if static is None:
        return None
    try:
        import storningsverket.api.main as main_mod
    except ImportError:
        return static
    main_mod._static_dir = lambda: static  # type: ignore[method-assign]
    return static


def read_bind(config_path: Path) -> tuple[str, int]:
    host = DEFAULT_HOST
    port = DEFAULT_PORT
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError:
        return host, port
    try:
        import yaml

        raw: Any = yaml.safe_load(text) or {}
        if isinstance(raw, dict):
            host = str(raw.get("host") or host)
            port = int(raw.get("port") or port)
            return host, port
    except Exception:
        pass
    # Minimal fallback parse if PyYAML is unavailable for some reason.
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if stripped.startswith("host:"):
            value = stripped.split(":", 1)[1].strip().strip("\"")
            if value:
                host = value
        elif stripped.startswith("port:"):
            value = stripped.split(":", 1)[1].strip()
            try:
                port = int(value)
            except ValueError:
                pass
    return host, port


def dashboard_url(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    return f"http://{display_host}:{int(port)}{DASHBOARD_PATH}"


def health_url(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    return f"http://{display_host}:{int(port)}{HEALTH_PATH}"


def setup_logging(log_file: Path) -> logging.Logger:
    logger = logging.getLogger("storningsverket.launcher")
    logger.setLevel(logging.INFO)
    if not any(isinstance(h, RotatingFileHandler) for h in logger.handlers):
        handler = RotatingFileHandler(
            log_file,
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in logger.handlers):
        stream = logging.StreamHandler(sys.stdout)
        stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(stream)
    return logger


def open_browser_when_ready(url: str, check_url: str, timeout: float = 30.0) -> threading.Thread:
    def _wait() -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(check_url, timeout=1.5) as response:
                    if getattr(response, "status", 200) == 200:
                        webbrowser.open(url)
                        return
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.3)
        # Server took too long; still try to open so the user is not stranded.
        try:
            webbrowser.open(url)
        except Exception:
            pass

    thread = threading.Thread(target=_wait, name="stv-open-browser", daemon=True)
    thread.start()
    return thread


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="StorningsverketPejl",
        description="Starta Störningsverket – Pejl m/26 och öppna instrumentpanelen.",
    )
    parser.add_argument("--host", help="Bindningsadress (standard från config.yaml eller 127.0.0.1)")
    parser.add_argument("--port", type=int, help="Port (standard från config.yaml eller 8000)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Öppna inte webbläsaren (används av tester och tysta körningar).",
    )
    return parser


# Subcommands forwarded to `storningsverket` (e.g. `StorningsverketPejl.exe report`).
PASS_THROUGH = {"report", "notify-test", "ingest-adsb", "ingest-ais", "localize", "import-notam"}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in PASS_THROUGH:
        paths = prepare_user_dirs()
        apply_runtime_env(paths)
        from storningsverket.cli import main as cli_main

        return int(cli_main(list(argv)) or 0)
    args = build_parser().parse_args(argv)
    paths = prepare_user_dirs()
    apply_runtime_env(paths)
    logger = setup_logging(paths["logs"] / "storningsverket.log")
    host, port = read_bind(paths["config"])
    if args.host:
        host = args.host
    if args.port:
        port = args.port
    no_browser = bool(args.no_browser) or os.environ.get("STV_NO_BROWSER", "").strip() in {"1", "true", "yes"}

    static = patch_frozen_static_dir()
    url = dashboard_url(host, port)
    logger.info("Användarkatalog: %s", paths["root"])
    logger.info("Konfiguration: %s", paths["config"])
    logger.info("Databas/data: %s", paths["data"])
    logger.info("Loggar: %s", paths["logs"])
    if static is not None:
        logger.info("Statiska filer: %s", static)
    logger.info("Dashboard: %s", url)
    print(f"Störningsverket – Pejl m/26")
    print(f"Dashboard: {url}")
    print("Stoppa med Ctrl+C.")

    if not no_browser:
        open_browser_when_ready(url, health_url(host, port))

    # Import after env and cwd are in place so load_settings() sees them.
    from storningsverket.cli import main as cli_main

    return int(cli_main(["serve", "--host", host, "--port", str(port)]) or 0)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(0)
