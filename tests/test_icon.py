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
    assert (ROOT / "packaging" / "logo-overview.png").is_file()


def test_corners_transparent_and_square_opaque():
    Image = pytest.importorskip("PIL.Image")
    im = Image.open(ROOT / "packaging" / "icon.png").convert("RGBA")
    assert im.size == (256, 256)
    for xy in ((0, 0), (255, 0), (0, 255), (255, 255)):
        assert im.getpixel(xy)[3] == 0
    for xy in ((128, 1), (1, 128), (128, 254), (254, 128), (128, 128)):
        assert im.getpixel(xy)[3] == 255
    r, g, b, _ = im.getpixel((128, 2))
    assert (abs(r - 11), abs(g - 31), abs(b - 58)) < (12, 12, 12)  # navy tile edge, not clipped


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


def test_installer_wizard_images_wired_and_sized():
    Image = pytest.importorskip("PIL.Image")
    iss = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    line_w = next(ln for ln in iss.splitlines() if ln.startswith("WizardImageFile="))
    line_s = next(ln for ln in iss.splitlines() if ln.startswith("WizardSmallImageFile="))
    assert "WizardImageStretch=no" in iss
    for line, n in ((line_w, 7), (line_s, 7)):
        files = line.split("=", 1)[1].split(",")
        assert len(files) == n
        for f in files:
            path = ROOT / "packaging" / f.replace("\\", "/")
            assert path.is_file(), path
            im = Image.open(path)
            assert im.format == "PNG"
            w, h = (int(v) for v in path.stem.split("-")[1].split("x"))
            assert im.size == (w, h)
            px = im.convert("RGBA").getpixel((0, 0))
            if "wizard" in f:
                assert px[:3] == (11, 31, 58)  # navy from the logo sheet, not white
            else:
                assert px[3] == 0  # symbol on transparent background
    assert (ROOT / "packaging" / "logo-overview.png").is_file()


def test_small_icon_sizes_use_simplified_symbol_and_brand_assets_exist():
    Image = pytest.importorskip("PIL.Image")
    ico = Image.open(ICO)
    im16 = ico.ico.getimage((16, 16)).convert("RGBA")
    assert im16.getpixel((0, 0))[3] == 0 and im16.getpixel((8, 8))[3] == 255  # round symbol, transparent corners
    static = ROOT / "src" / "storningsverket" / "static"
    for rel in ("brand/wordmark-white-1x.png", "brand/wordmark-white-2x.png", "brand/lockup-horizontal-dark.png", "favicon.png", "favicon.ico"):
        assert (static / rel).is_file(), rel
    html = (static / "index.html").read_text(encoding="utf-8")
    # Help header uses the same mono white wordmark as the top bar (v0.3.1), not the navy lockup box
    help_head = html.split('id="help"', 1)[1].split("</h1>", 1)[0]
    assert "wordmark-white-1x.png" in help_head and "lockup-horizontal-dark" not in help_head
    # Header: white mono wordmark (1x + 2x), transparent background, replaces symbol + text title
    assert "wordmark-white-1x.png 1x, /static/brand/wordmark-white-2x.png 2x" in html
    assert "STÖRNINGSVERKET</span>" not in html.split('class="brand"', 1)[1][:600]
    wm1 = Image.open(static / "brand" / "wordmark-white-1x.png")
    wm2 = Image.open(static / "brand" / "wordmark-white-2x.png")
    assert wm1.height == 32 and wm2.height == 64 and abs(wm2.width - 2 * wm1.width) <= 1
    assert wm2.convert("RGBA").getpixel((0, 0))[3] == 0
    assert (ROOT / "docs" / "brand.md").is_file()
    assert (ROOT / "docs" / "brand" / "lockup-horizontal-dark.png").is_file()


def test_shortcut_names_have_no_path_separator_and_point_at_exe():
    """v0.3.0: "Pejl m/26" in the .lnk name made Windows create a folder "… Pejl m" (folder icon)."""
    import re

    iss = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    name = re.search(r'#define MyShortcutName "([^"]+)"', iss).group(1)
    assert "/" not in name and "\\" not in name
    icons = iss.split("[Icons]", 1)[1].split("\n[", 1)[0]
    lines = [ln for ln in icons.splitlines() if ln.startswith("Name:")]
    assert len(lines) == 2
    for ln in lines:
        assert "{#MyShortcutName}" in ln and "{#MyAppName}" not in ln
        assert 'Filename: "{app}\\{#MyAppExeName}"' in ln
        assert 'IconFilename: "{app}\\icon.ico"' in ln and "IconIndex: 0" in ln
    assert 'Source: "icon.ico"; DestDir: "{app}"' in iss
    assert "[InstallDelete]" in iss and "26.lnk" in iss  # clean up the old broken folder
    assert "ChangesAssociations=yes" in iss
