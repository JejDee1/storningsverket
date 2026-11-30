# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Störningsverket – Pejl m/26 onedir app.

Works on Windows (the shipping target) and on Linux (used to verify that
the same spec boots and serves the dashboard). The executable name is
StorningsverketPejl(.exe on Windows).
"""

from __future__ import annotations

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

SPECDIR = Path(SPECPATH).resolve()
REPO_ROOT = SPECDIR.parent
SRC = REPO_ROOT / "src"
LAUNCHER = SPECDIR / "launcher.py"
STATIC = SRC / "storningsverket" / "static"
EXAMPLE_CONFIG = REPO_ROOT / "config.example.yaml"
ICON = SPECDIR / "icon.ico"

datas: list = []
binaries: list = []
hiddenimports: list = []

if STATIC.is_dir():
    datas.append((str(STATIC), "storningsverket/static"))
DATA = SRC / "storningsverket" / "data"
if DATA.is_dir():
    datas.append((str(DATA), "storningsverket/data"))
if EXAMPLE_CONFIG.is_file():
    datas.append((str(EXAMPLE_CONFIG), "."))

# Package data (fonts, html, css, js) via the installed / source package too.
try:
    datas += collect_data_files("storningsverket")
except Exception:
    pass

# Native / lazily imported stacks that PyInstaller does not always infer.
# uvloop is Unix-only and part of uvicorn[standard]; skip it if missing.
OPTIONAL_PACKAGES = (
    "storningsverket",
    "h3",
    "uvicorn",
    "fastapi",
    "starlette",
    "httpx",
    "httpcore",
    "anyio",
    "yaml",
    "httptools",
    "h11",
    "watchfiles",
    "websockets",
    "click",
    "pydantic",
    "sniffio",
    "multipart",
)
for pkg in OPTIONAL_PACKAGES:
    try:
        collected_datas, collected_binaries, collected_hidden = collect_all(pkg)
    except Exception:
        try:
            hiddenimports += collect_submodules(pkg)
        except Exception:
            hiddenimports.append(pkg)
        continue
    datas += collected_datas
    binaries += collected_binaries
    hiddenimports += collected_hidden

# Explicit uvicorn worker / protocol modules (hidden imports).
hiddenimports += [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.wsproto_impl",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "storningsverket",
    "storningsverket.cli",
    "storningsverket.config",
    "storningsverket.db",
    "storningsverket.geo",
    "storningsverket.api",
    "storningsverket.api.main",
    "storningsverket.adsb",
    "storningsverket.adsb.client",
    "storningsverket.adsb.ingest",
    "storningsverket.adsb.normalize",
    "storningsverket.adsb.flag",
    "storningsverket.adsb.aggregate",
]

# AIS may not be present in every checkout; only collect it when the package exists.
if (SRC / "storningsverket" / "ais" / "__init__.py").is_file():
    hiddenimports += [
        "storningsverket.ais",
        "storningsverket.ais.ingest",
        "storningsverket.ais.sources",
        "storningsverket.ais.decode",
    ]

# Deduplicate while preserving order.
def _dedupe(items):
    seen = set()
    out = []
    for item in items:
        key = item if isinstance(item, str) else tuple(item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


datas = _dedupe(datas)
binaries = _dedupe(binaries)
# v0.3.1: settings, keystore, own receivers (imported lazily inside API handlers)
hiddenimports += collect_submodules("storningsverket")
hiddenimports = _dedupe(hiddenimports)

a = Analysis(
    [str(LAUNCHER)],
    pathex=[str(SRC), str(SPECDIR), str(REPO_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy.tests"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="StorningsverketPejl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=str(ICON) if ICON.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    a.zipfiles,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="StorningsverketPejl",
)
