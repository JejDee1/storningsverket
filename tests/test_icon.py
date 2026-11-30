"""Program icon: multi-size .ico with transparent corners, wired into exe, installer and favicon."""

import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ICO = ROOT / "packaging" / "icon.ico"
SIZES = {16, 24, 32, 48, 64, 128, 256}


def _ico_sizes(data: bytes) -> set[int]:
    _, kind, count = struct.unpack_from("<HHH", data, 0)
    assert kind == 1
    out = set()
    for i in range(count):
        w, h = struct.unpack_from("<BB", data, 6 + 16 * i)
        out.add(w or 256)
        assert (w or 256) == (h or 256)
    return out


def test_ico_has_all_sizes():
    assert _ico_sizes(ICO.read_bytes()) == SIZES
    assert (ROOT / "packaging" / "icon-source.png").is_file()


def test_corners_transparent_and_square_opaque():
    Image = pytest.importorskip("PIL.Image")
    im = Image.open(ROOT / "packaging" / "icon.png").convert("RGBA")
    assert im.size == (256, 256)
    for xy in ((0, 0), (255, 0), (0, 255), (255, 255)):
        assert im.getpixel(xy)[3] == 0
    for xy in ((128, 1), (1, 128), (128, 254), (254, 128), (128, 128)):
        assert im.getpixel(xy)[3] == 255
    r, g, b, _ = im.getpixel((128, 2))
    assert max(r, g, b) < 80  # the dark square edge was not clipped


def test_icon_is_wired_into_spec_installer_and_dashboard():
    spec = (ROOT / "packaging" / "storningsverket.spec").read_text(encoding="utf-8")
    assert 'ICON = SPECDIR / "icon.ico"' in spec and "icon=str(ICON)" in spec
    iss = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert "SetupIconFile=icon.ico" in iss
    assert "UninstallDisplayIcon={app}\\icon.ico" in iss
    assert iss.count('IconFilename: "{app}\\icon.ico"') == 2
    html = (ROOT / "src" / "storningsverket" / "static" / "index.html").read_text(encoding="utf-8")
    assert "/static/favicon.png" in html and "/static/favicon.ico" in html
    assert (ROOT / "src" / "storningsverket" / "static" / "favicon.png").is_file()
