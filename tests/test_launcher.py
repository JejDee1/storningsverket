"""Unit tests for the packaged-app launcher (no server is started)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER_PATH = ROOT / "packaging" / "launcher.py"
ISS_PATH = ROOT / "packaging" / "installer.iss"
SPEC_PATH = ROOT / "packaging" / "storningsverket.spec"
EXAMPLE = ROOT / "config.example.yaml"


def load_launcher():
    spec = importlib.util.spec_from_file_location("stv_packaging_launcher", LAUNCHER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def launcher():
    return load_launcher()


def test_launcher_module_is_present():
    assert LAUNCHER_PATH.is_file()
    assert SPEC_PATH.is_file()
    assert ISS_PATH.is_file()


def test_user_data_root_honours_override(launcher, tmp_path, monkeypatch):
    target = tmp_path / "custom-root"
    monkeypatch.setenv("STV_USER_ROOT", str(target))
    assert launcher.user_data_root() == target


def test_user_data_root_windows_localappdata(launcher, tmp_path, monkeypatch):
    monkeypatch.delenv("STV_USER_ROOT", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    # Pass windows=True so pathlib stays native (WindowsPath cannot be built on Linux).
    assert launcher.user_data_root(windows=True) == tmp_path / "AppData" / "Local" / "Storningsverket"


def test_prepare_copies_example_once(launcher, tmp_path):
    root = tmp_path / "Storningsverket"
    first = launcher.prepare_user_dirs(user_root=root, bundle=ROOT)
    assert first["config"].is_file()
    assert first["data"].is_dir()
    assert first["logs"].is_dir()
    assert "created_config" in first
    original = first["config"].read_text(encoding="utf-8")
    assert "adsb.fi" in original
    # User edit must survive a second prepare.
    first["config"].write_text(original + "\n# user-edit\n", encoding="utf-8")
    second = launcher.prepare_user_dirs(user_root=root, bundle=ROOT)
    assert "created_config" not in second
    assert "# user-edit" in second["config"].read_text(encoding="utf-8")


def test_prepare_writes_fallback_when_example_missing(launcher, tmp_path):
    empty_bundle = tmp_path / "empty-bundle"
    empty_bundle.mkdir()
    root = tmp_path / "user"
    paths = launcher.prepare_user_dirs(user_root=root, bundle=empty_bundle)
    text = paths["config"].read_text(encoding="utf-8")
    assert "adsb.fi" in text
    assert "adsb.lol" in text
    assert "airplanes.live" in text
    assert "127.0.0.1" in text


def test_apply_runtime_env_sets_vars_and_cwd(launcher, tmp_path, monkeypatch):
    root = tmp_path / "Storningsverket"
    paths = launcher.prepare_user_dirs(user_root=root, bundle=ROOT)
    monkeypatch.chdir(tmp_path)
    launcher.apply_runtime_env(paths)
    assert Path.cwd() == paths["root"]
    assert os.environ["STV_CONFIG"] == str(paths["config"])
    assert os.environ["STV_DATA_DIR"] == str(paths["data"])


def test_read_bind_and_dashboard_url(launcher, tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text("host: 127.0.0.1\nport: 8765\n", encoding="utf-8")
    host, port = launcher.read_bind(config)
    assert host == "127.0.0.1"
    assert port == 8765
    assert launcher.dashboard_url(host, port) == "http://127.0.0.1:8765/"
    assert launcher.health_url("0.0.0.0", 9000) == "http://127.0.0.1:9000/api/health"
    assert launcher.dashboard_url() == "http://127.0.0.1:8000/"


def test_read_bind_defaults_for_missing_file(launcher, tmp_path):
    host, port = launcher.read_bind(tmp_path / "nope.yaml")
    assert host == "127.0.0.1"
    assert port == 8000


def test_find_bundled_static(launcher):
    static = launcher.find_bundled_static(ROOT / "src")
    assert static is not None
    assert (static / "index.html").is_file()
    assert (static / "fonts" / "IBMPlexMono-Regular.woff").is_file()


def test_find_example_config_from_repo_root(launcher):
    found = launcher.find_example_config(ROOT)
    assert found == EXAMPLE.resolve()


def test_is_frozen_false_during_tests(launcher):
    assert launcher.is_frozen() is False


def test_installer_iss_syntax_and_policy():
    raw = ISS_PATH.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "Inno Setup script should be UTF-8 with BOM"
    text = raw.decode("utf-8-sig")
    for section in ("[Setup]", "[Languages]", "[Tasks]", "[Files]", "[Icons]", "[Run]", "[UninstallDelete]"):
        assert section in text, f"missing {section}"
    assert "PrivilegesRequired=lowest" in text
    assert "StorningsverketPejl.exe" in text
    assert "StorningsverketPejl-Setup-" in text
    assert "{localappdata}" in text.lower()
    assert "DefaultDirName={localappdata}\\Programs\\Storningsverket" in text
    # Source must point at the PyInstaller onedir output.
    assert "..\\dist\\StorningsverketPejl\\*" in text
    assert "desktopicon" in text
    assert "{autoprograms}" in text
    assert "{autodesktop}" in text
    # Must not require admin / try to install under Program Files.
    assert "PrivilegesRequired=admin" not in text
    assert "Program Files" not in text
    # Uninstall must not wipe user config/history.
    assert "%LOCALAPPDATA%\\Storningsverket" in text or "Do not remove" in text
    # AppId uses {{ to escape a literal {, and a closing } for the GUID.
    assert "AppId={{A7C3E91F-4B2D-4E8A-9C15-8F6D2B1A0E47}" in text
    # No leftover template tokens.
    assert "<version>" not in text
    assert "TODO" not in text


def test_spec_is_onedir_and_includes_assets():
    text = SPEC_PATH.read_text(encoding="utf-8")
    assert "exclude_binaries=True" in text
    assert "COLLECT(" in text
    assert 'name="StorningsverketPejl"' in text or "name='StorningsverketPejl'" in text
    assert "storningsverket/static" in text
    assert "config.example.yaml" in text
    assert "uvicorn.logging" in text
    assert "uvicorn.protocols.http.auto" in text
    assert "console=True" in text
    assert "upx=False" in text


def test_build_script_mentions_inno_and_pyinstaller():
    script = (ROOT / "scripts" / "build-exe.ps1").read_text(encoding="utf-8")
    assert "PyInstaller" in script
    assert "ISCC" in script
    assert "StorningsverketPejl-Setup-" in script
    assert "packaging\\storningsverket.spec" in script or "packaging/storningsverket.spec" in script
    assert "Inno Setup" in script


def test_example_config_lists_free_adsb_sources():
    text = EXAMPLE.read_text(encoding="utf-8")
    # Look at the sources: list, not earlier comments that may mention a feed.
    start = text.index("sources:", text.index("\nadsb:"))
    block = text[start:start + 400]
    fi = block.index("adsb.fi")
    lol = block.index("adsb.lol")
    live = block.index("airplanes.live")
    assert fi < lol < live


def test_launcher_forwards_report_subcommand(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path as _P

    spec = importlib.util.spec_from_file_location("stv_launcher_fwd", _P(__file__).resolve().parents[1] / "packaging" / "launcher.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "user_data_root", lambda: tmp_path / "Storningsverket")
    monkeypatch.chdir(tmp_path)
    assert "report" in mod.PASS_THROUGH and "notify-test" in mod.PASS_THROUGH
    assert mod.main(["report", "--date", "2026-01-01"]) == 0
    assert (tmp_path / "Storningsverket" / "data" / "reports" / "2026-01-01" / "rapport-2026-01-01.json").is_file()
