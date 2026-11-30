from ara_clone import __version__
from ara_clone.cli import build_parser
from ara_clone.config import load_settings


def test_version():
    assert __version__


def test_cli_help():
    parser = build_parser()
    assert parser.parse_args(["ingest-adsb", "--once"]).once is True


def test_default_home_is_fotskal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    assert abs(settings.home.lat - 57.70) < 0.2
    assert abs(settings.home.lon - 12.40) < 0.2
    assert settings.zoom_presets_km[0] == 5
    assert settings.zoom_presets_km[-1] == 200
