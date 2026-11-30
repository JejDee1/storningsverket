"""Brand assets cropped from Joel's official logo sheet (packaging/logo-overview.png).

    python scripts/make_brand.py

The sheet is a 1600x1000 raster on a cream (#F4F1E8) background. Crops are
located by colour inside fixed regions, labels are never included, aspect
ratios are kept and only Lanczos scaling is used. Outputs:

- packaging/icon.ico (16-256) + packaging/icon.png: navy app icon; the small
  sizes 16/24/32 use the sheet's simplified small-scale symbol (reads better)
- packaging/installer/wizard-*.png: stacked black-and-white dark logo (vector), Inno sizes
- packaging/installer/small-*.png: black-and-white emblem on near-black (vector)
- src/storningsverket/static/brand/*.png + favicon.png/.ico: dashboard
- docs/brand/*.png: lockups for README and docs/brand.md
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "packaging" / "logo-overview.png"
CREAM = (244, 241, 232)
NAVY = (11, 31, 58)
SS = 8
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
WIZARD_SIZES = [(164, 314), (192, 386), (246, 459), (273, 556), (328, 604), (355, 700), (410, 797)]
SMALL_SIZES = [(55, 55), (64, 68), (83, 80), (92, 97), (110, 106), (119, 123), (138, 140)]

# Search regions (x0, y0, x1, y1) on the 1600x1000 sheet; the exact crop is found inside.
REGIONS = {
    "app_ios": (16, 758, 195, 930),
    "stacked_dark": (919, 78, 1262, 508),
    "horizontal_dark": (22, 347, 922, 581),
    "horizontal_light": (34, 94, 898, 312),
    "emblem_large": (40, 100, 240, 305),
    "symbol_16": (919, 609, 956, 644),
    "symbol_32": (959, 594, 1009, 648),
    "symbol_48": (1019, 578, 1084, 644),
    "symbol_64": (1091, 562, 1175, 644),
}


def _near(p, ref, tol):
    return all(abs(a - b) <= tol for a, b in zip(p[:3], ref))


def _bbox(im: Image.Image, region, pred) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = region
    px = im.load()
    xs, ys = [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if pred(px[x, y]):
                xs.append(x)
                ys.append(y)
    if not xs:
        raise SystemExit(f"Hittade inget i {region}")
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def crop_navy(sheet, name):
    return sheet.crop(_bbox(sheet, REGIONS[name], lambda p: _near(p, NAVY, 16)))


def crop_on_cream(sheet, name):
    return sheet.crop(_bbox(sheet, REGIONS[name], lambda p: not _near(p, CREAM, 14)))


def circle_cutout(img: Image.Image, inset: float = 0.0) -> Image.Image:
    """Circular symbol on cream -> RGBA with an anti-aliased circular alpha and
    the cream un-blended from the edge pixels (no light fringe on dark UI)."""
    w, h = img.size
    big = Image.new("L", (w * SS, h * SS), 0)
    i = inset * SS
    ImageDraw.Draw(big).ellipse((i, i, w * SS - 1 - i, h * SS - 1 - i), fill=255)
    mask = big.resize((w, h), Image.Resampling.LANCZOS)
    rgb = img.convert("RGB")
    out = Image.new("RGBA", (w, h))
    src, m, dst = rgb.load(), mask.load(), out.load()
    for y in range(h):
        for x in range(w):
            a = m[x, y] / 255.0
            if a <= 0.02:
                dst[x, y] = (0, 0, 0, 0)
                continue
            p = src[x, y]
            if a < 0.98:
                p = tuple(max(0, min(255, round((c - (1 - a) * cr) / a))) for c, cr in zip(p, CREAM))
            dst[x, y] = (*p, round(a * 255))
    return out


def _rounded_mask(size, radius_frac):
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius_frac * min(w, h) * SS, fill=255)
    return big.resize((w, h), Image.Resampling.LANCZOS)


def _fit_radius(app: Image.Image) -> float:
    """Corner radius of the navy app tile: first navy pixel along the top row."""
    px = app.convert("RGB").load()
    w = app.width
    x = next((x for x in range(w // 2) if _near(px[x, 0], NAVY, 30)), 0)
    # For a quarter circle of radius r, the top row (y=0.5) starts at r - sqrt(r^2-(r-0.5)^2) ~ r - sqrt(r).
    best, err = 0.2, 1e9
    for i in range(5, 40):
        r = i / 100 * w
        start = r - math.sqrt(max(0.0, r * r - (r - 0.5) ** 2))
        if abs(start - x) < err:
            best, err = i / 100, abs(start - x)
    return best


def app_icon(emblem: Image.Image, size: int, radius_frac: float, emblem_frac: float) -> Image.Image:
    """Navy rounded tile (drawn crisp at every size) with the colour emblem."""
    tile = Image.new("RGBA", (size, size), (*NAVY, 255))
    d = round(size * emblem_frac)
    em = emblem.resize((d, d), Image.Resampling.LANCZOS)
    tile.alpha_composite(em, ((size - d) // 2, (size - d) // 2))
    tile.putalpha(_rounded_mask((size, size), radius_frac))
    return tile


def fit_on(bg, img: Image.Image, size, *, max_w=0.9, max_h=0.9, anchor_y=0.5) -> Image.Image:
    w, h = size
    k = min(w * max_w / img.width, h * max_h / img.height, 1.0)  # never upscale: no blur
    sc = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", size, bg)
    out.alpha_composite(sc.convert("RGBA"), ((w - sc.width) // 2, round((h - sc.height) * anchor_y)))
    return out


HEADER_PX = 32  # CSS height of the logo in the 44 px top bar
MONO_BG = (14, 14, 14)  # same near-black as the logo tile (make_mono_logo.BG)


def render_svg(path: Path, *, width: int = 0, height: int = 0) -> Image.Image:
    """Rasterise an SVG at an exact pixel size with rsvg-convert (vector -> crisp, no upscaling)."""
    import io
    import subprocess

    args = ["rsvg-convert", "-f", "png"] + (["-w", str(width)] if width else []) + (["-h", str(height)] if height else []) + [str(path)]
    return Image.open(io.BytesIO(subprocess.run(args, check=True, capture_output=True).stdout)).convert("RGBA")


DARK_HEIGHTS = (32, 40, 56)  # CSS heights: top bar, help header, RUTNÄT side panel


def white_wordmark(path: Path) -> Image.Image:
    """White-on-dark-grey wordmark -> white with alpha from brightness, cropped to the artwork."""
    src = Image.open(path).convert("RGB")
    grey = src.convert("L")
    bg = sorted(grey.getpixel((x, y)) for x in (0, src.width - 1) for y in (0, src.height - 1))[1]
    lut = [0 if v <= bg + 4 else min(255, round((v - bg) * 255 / max(1, 250 - bg))) for v in range(256)]
    alpha = grey.point(lut)
    out = Image.new("RGBA", src.size, (255, 255, 255, 0))
    out.putalpha(alpha)
    box = alpha.point(lambda v: 255 if v > 24 else 0).getbbox()
    if box:
        pad = 4
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(src.width, box[2] + pad), min(src.height, box[3] + pad))
        out = out.crop(box)
    return out


def build() -> dict:
    sheet = Image.open(SHEET).convert("RGB")
    if sheet.size != (1600, 1000):
        raise SystemExit(f"Oväntad storlek på logotypöversikten: {sheet.size}")
    app = crop_navy(sheet, "app_ios")
    radius = _fit_radius(app)
    # Inset by a little more than one pixel: the outermost ring pixels are blended with cream.
    emblem = circle_cutout(crop_on_cream(sheet, "emblem_large"), inset=1.6)
    # How large the emblem sits in the sheet's own app icon (non-navy extent / tile size).
    inner = _bbox(app.convert("RGB"), (0, 0, app.width, app.height), lambda p: not _near(p, NAVY, 40) and not _near(p, CREAM, 14))
    emblem_frac = min(0.84, max(0.6, (inner[2] - inner[0]) / app.width + 0.02))
    small = {16: circle_cutout(crop_on_cream(sheet, "symbol_16"), inset=0.4), 32: circle_cutout(crop_on_cream(sheet, "symbol_32"), inset=0.8)}

    frames = []
    for s in ICO_SIZES:
        if s == 16:
            im = small[16].resize((16, 16), Image.Resampling.LANCZOS)
        elif s == 24:
            im = small[32].resize((24, 24), Image.Resampling.LANCZOS)
        elif s == 32:
            im = small[32].resize((32, 32), Image.Resampling.LANCZOS)
        else:
            im = app_icon(emblem, s, radius, emblem_frac)
        frames.append(im)
    pk = ROOT / "packaging"
    frames[-1].save(pk / "icon.ico", format="ICO", sizes=[(s, s) for s in ICO_SIZES], append_images=frames[:-1])
    frames[-1].save(pk / "icon.png")

    static = ROOT / "src" / "storningsverket" / "static"
    brand_static = static / "brand"
    brand_static.mkdir(parents=True, exist_ok=True)
    sym64 = emblem.resize((64, 64), Image.Resampling.LANCZOS)
    sym64.save(static / "favicon.png")
    fav = [small[16].resize((16, 16), Image.Resampling.LANCZOS), small[32].resize((32, 32), Image.Resampling.LANCZOS),
           emblem.resize((48, 48), Image.Resampling.LANCZOS)]
    fav[-1].save(static / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)], append_images=fav[:-1])
    hdark = crop_navy(sheet, "horizontal_dark")

    # v0.3.1: the program uses ONLY the black-and-white dark logo (Joel), traced to vector
    # by scripts/make_mono_logo.py and rasterised here at the exact pixel size (never scaled up).
    mono = pk / "brand"
    if not (mono / "logo-dark.svg").is_file():
        raise SystemExit("run scripts/make_mono_logo.py first")
    inst = pk / "installer"
    inst.mkdir(exist_ok=True)
    for w, h in WIZARD_SIZES:
        panel = Image.new("RGB", (w, h), MONO_BG)
        lw = round(w * 0.86)
        logo = render_svg(mono / "logo-dark-stacked.svg", width=lw)
        panel.paste(logo.convert("RGB"), ((w - logo.width) // 2, round((h - logo.height) * 0.42)), logo)
        panel.save(inst / f"wizard-{w}x{h}.png")
    for w, h in SMALL_SIZES:
        panel = Image.new("RGB", (w, h), MONO_BG)
        side = min(w, h)
        logo = render_svg(mono / "emblem-dark.svg", width=side)
        panel.paste(logo.convert("RGB"), ((w - logo.width) // 2, (h - logo.height) // 2), logo)
        panel.save(inst / f"small-{w}x{h}.png")

    # Dashboard (top bar, help header, RUTNÄT/DELAD panel): the SVG itself (crisp at any DPI)
    # plus 1x/2x/3x PNG fallbacks rendered straight from the vector at each CSS height.
    (brand_static / "logo-dark.svg").write_bytes((mono / "logo-dark.svg").read_bytes())
    for css_h in DARK_HEIGHTS:
        for scale in (1, 2, 3):
            render_svg(mono / "logo-dark.svg", height=css_h * scale).save(brand_static / f"logo-dark-{css_h}-{scale}x.png", optimize=True)
    for old in ("wordmark-white-1x.png", "wordmark-white-2x.png", "lockup-horizontal-dark.png", "symbol-96.png"):
        (brand_static / old).unlink(missing_ok=True)

    docs = ROOT / "docs" / "brand"
    docs.mkdir(parents=True, exist_ok=True)
    render_svg(mono / "logo-dark.svg", height=221).save(docs / "lockup-horizontal-dark.png")
    (docs / "lockup-horizontal-light.png").unlink(missing_ok=True)
    render_svg(mono / "logo-dark-stacked.svg", width=321).save(docs / "lockup-stacked-dark.png")
    emblem.save(docs / "symbol.png")
    frames[-1].save(docs / "app-icon-256.png")
    Image.open(inst / "small-138x140.png").save(docs / "installer-small.png")
    hdark = Image.open(docs / "lockup-horizontal-dark.png")
    stacked = Image.open(docs / "lockup-stacked-dark.png")
    return {"app_icon_px": app.size, "radius_frac": radius, "emblem_frac": round(emblem_frac, 3), "emblem_px": emblem.size,
            "stacked_px": stacked.size, "horizontal_dark_px": hdark.size}


if __name__ == "__main__":
    print(build())
