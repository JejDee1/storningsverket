"""Program icon: multi-size .ico with transparent corners, wired into exe, installer and favicon."""

import struct
from pathlib import Path

import re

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
            assert px[:3] == (14, 14, 14)  # near-black: only the black-and-white dark logo (v0.3.1)
            c = im.convert("RGB").getpixel((w // 2, h // 2 if "small" in path.stem else round(h * 0.3)))
            assert c[0] > 200 or c == (14, 14, 14)  # white marks or tile, no colour
    assert (ROOT / "packaging" / "logo-overview.png").is_file()


def test_small_icon_sizes_use_simplified_symbol_and_brand_assets_exist():
    Image = pytest.importorskip("PIL.Image")
    ico = Image.open(ICO)
    im16 = ico.ico.getimage((16, 16)).convert("RGBA")
    assert im16.getpixel((0, 0))[3] == 0 and im16.getpixel((8, 8))[3] == 255  # round symbol, transparent corners
    static = ROOT / "src" / "storningsverket" / "static"
    for rel in ("favicon.png", "favicon.ico"):
        assert (static / rel).is_file(), rel
    html = (static / "index.html").read_text(encoding="utf-8")
    # v0.3.1: ONLY the dark horizontal logo in the program, 1x/2x/3x, never upscaled
    assert "wordmark-white" not in html and "lockup-horizontal" not in html
    assert not list((static / "brand").glob("wordmark-white*"))
    help_head = html.split('id="help"', 1)[1].split("</h1>", 1)[0]
    # vector logo in the UI (crisp at 100/200/300 %), PNG fallbacks rendered from the vector
    assert 'src="/static/brand/logo-dark.svg" width="152" height="40"' in help_head
    # v0.4.0: larger logo so 'PEJL m/26' is readable
    assert 'class="brand-logo" src="/static/brand/logo-dark.svg" width="201" height="53"' in html  # top bar
    assert 'class="alt-logo" src="/static/brand/logo-dark.svg" width="144" height="38"' in html  # RUTNÄT/DELAD panel
    assert "STÖRNINGSVERKET</span>" not in html.split('class="brand"', 1)[1][:600]
    svg = (static / "brand" / "logo-dark.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and 'fill="#ffffff"' in svg and "#0e0e0e" in svg
    colours = set(re.findall(r'fill="(#[0-9a-fA-F]{6})"', svg))
    assert colours <= {"#ffffff", "#0e0e0e"}  # black and white only
    for css_h in (32, 40, 56):
        ims = [Image.open(static / "brand" / f"logo-dark-{css_h}-{k}x.png") for k in (1, 2, 3)]
        for k, im in enumerate(ims, 1):
            assert im.height == css_h * k
            assert abs(im.width / im.height - 836 / 221) < 0.02  # aspect kept
            rgb = im.convert("RGB")
            assert rgb.getpixel((im.width // 2, 1)) == (14, 14, 14)
            assert all(abs(p[0] - p[1]) < 3 and abs(p[1] - p[2]) < 3 for p in rgb.getdata())  # monochrome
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
