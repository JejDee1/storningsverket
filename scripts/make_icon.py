"""Build packaging/icon.ico (+ PNG copies) from a source image.

The source is a dark rounded square with an emblem on a (possibly) white
background. We crop to the dark square, replace everything outside it with
transparency using an anti-aliased rounded-rectangle mask fitted to the
source, and resample the emblem with Lanczos for every icon size.

    python scripts/make_icon.py packaging/icon-source.png

Writes packaging/icon.ico (16, 24, 32, 48, 64, 128, 256), packaging/icon.png
(256 px) and src/storningsverket/static/favicon.png (64 px) plus favicon.ico.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 24, 32, 48, 64, 128, 256)
SS = 8  # supersampling for the mask


def _lum(px):
    r, g, b = px[:3]
    return 0.299 * r + 0.587 * g + 0.114 * b


def crop_to_square(im: Image.Image, dark: float = 128.0) -> Image.Image:
    """Crop to the bounding box of the dark rounded square."""
    gray = im.convert("L")
    mask = gray.point(lambda v: 255 if v < dark else 0)
    box = mask.getbbox()
    if not box:
        raise SystemExit("Hittade ingen mörk fyrkant i bilden.")
    return im.crop(box)


def measured_alpha(im: Image.Image) -> list[list[float]]:
    """Coverage of the dark square per pixel along the outer edge (0..1).

    Only pixels connected to the image border through light pixels count as
    background, so the white emblem inside the square is never touched.
    """
    w, h = im.size
    px = im.load()
    bg = [[False] * w for _ in range(h)]
    stack = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    while stack:
        x, y = stack.pop()
        if bg[y][x] or _lum(px[x, y]) < 128:
            continue
        bg[y][x] = True
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h and not bg[ny][nx]:
                stack.append((nx, ny))
    square = min(_lum(px[w // 2, 1]), _lum(px[1, h // 2]), _lum(px[w // 2, h - 2]), _lum(px[w - 2, h // 2]))
    span = max(1.0, 255.0 - square)
    alpha = [[1.0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if bg[y][x]:
                alpha[y][x] = max(0.0, min(1.0, (255.0 - _lum(px[x, y])) / span))
    return alpha


def rounded_mask(size: tuple[int, int], radius_frac: float) -> Image.Image:
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    r = radius_frac * min(w, h) * SS
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=r, fill=255)
    return big.resize((w, h), Image.Resampling.LANCZOS)


def fit_radius(im: Image.Image) -> float:
    """Corner radius (fraction of the side) that best matches the source edge."""
    meas = measured_alpha(im)
    w, h = im.size
    k = max(4, min(w, h) // 3)  # only the corners matter
    best, best_err = 0.2, float("inf")
    for i in range(0, 51):
        frac = i / 100.0
        m = rounded_mask((w, h), frac).load()
        err = 0.0
        for cy in (range(0, k), range(h - k, h)):
            for cx in (range(0, k), range(w - k, w)):
                for y in cy:
                    for x in cx:
                        err += (m[x, y] / 255.0 - meas[y][x]) ** 2
        if err < best_err:
            best, best_err = frac, err
    return best


def build(src: Path) -> dict:
    im = Image.open(src).convert("RGBA")
    sq = crop_to_square(im)
    frac = fit_radius(sq)
    # Fill the outer light corners with the square colour so resampling never
    # drags white into the edge; transparency comes from the fitted mask.
    w, h = sq.size
    meas = measured_alpha(sq)
    px = sq.load()
    fill = px[w // 2, 1][:3]
    for y in range(h):
        for x in range(w):
            if meas[y][x] < 1.0:
                px[x, y] = fill + (255,)
    frames = []
    for s in SIZES:
        img = sq.resize((s, s), Image.Resampling.LANCZOS)
        img.putalpha(rounded_mask((s, s), frac))
        frames.append(img)
    out_ico = ROOT / "packaging" / "icon.ico"
    frames[-1].save(out_ico, format="ICO", sizes=[(s, s) for s in SIZES], append_images=frames[:-1])
    frames[-1].save(ROOT / "packaging" / "icon.png")
    static = ROOT / "src" / "storningsverket" / "static"
    frames[SIZES.index(64)].save(static / "favicon.png")
    frames[-1].save(static / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    return {"crop": sq.size, "radius_frac": frac, "sizes": SIZES}


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "packaging" / "icon-source.png"
    print(build(src))
