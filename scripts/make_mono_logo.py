"""Trace Joel's black-and-white logo (packaging/logo-source.png: emblem + wordmark,
monochrome) to clean vector SVGs, white on near-black ("the dark logo", v0.3.1).

Writes packaging/brand/logo-dark.svg (horizontal), logo-dark-stacked.svg (emblem over
wordmark, installer panel) and emblem-dark.svg (emblem on a rounded square, like
packaging/icon-source.png). scripts/make_brand.py rasterises these at exact sizes.

Needs potrace (apt install potrace). Run: python scripts/make_mono_logo.py
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packaging" / "logo-source.png"
OUT = ROOT / "packaging" / "brand"
BG = "#0e0e0e"  # near-black tile; marks are pure white
# Regions in logo-source.png (1085 x 278): emblem x 37-249, wordmark x 292-1045, y 30-242
BOXES = {"emblem": (35, 28, 252, 245), "text": (290, 28, 1048, 245), "full": (35, 28, 1048, 245)}
K = 4  # trace at 4x for smooth curves


def _trace(im: Image.Image, box, tmp: Path, name: str) -> tuple[float, float, str, str]:
    c = im.crop(box).point(lambda v: max(0, min(255, int((v - 35) * 255 / (230 - 35)))))
    c = c.resize((c.width * K, c.height * K), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(2.2))
    pbm = tmp / f"{name}.pbm"
    c.point(lambda v: 0 if v >= 128 else 255).convert("1").save(pbm)
    svg = tmp / f"{name}.svg"
    subprocess.run(["potrace", str(pbm), "-s", "-o", str(svg), "-t", "10", "-a", "1.15", "-O", "0.4", "-u", "10", "--flat"], check=True)
    s = svg.read_text()
    w, h = (float(x) for x in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', s).groups())
    m = re.search(r'<g transform="([^"]+)"\s*fill="#000000" stroke="none">(.*?)</g>', s, re.S)
    return w, h, m.group(1), m.group(2).strip()


def _g(part, x, y, s=1.0) -> str:
    _, _, t, p = part
    return f'<g transform="translate({x:.1f},{y:.1f}) scale({s:.4f})"><g transform="{t}" fill="#ffffff">{p}</g></g>'


def _svg(w, h, inner, r, title) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" width="{w / 10:.1f}" height="{h / 10:.1f}" role="img">'
            f'<title>{title}</title><rect width="{w:.0f}" height="{h:.0f}" rx="{r:.0f}" fill="{BG}"/>{inner}</svg>\n')


def build() -> dict:
    im = Image.open(SRC).convert("L")
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        parts = {n: _trace(im, b, Path(td), n) for n, b in BOXES.items()}
    full, em, tx = parts["full"], parts["emblem"], parts["text"]
    title = "Störningsverket – Pejl m/26"
    pad = 0.16 * full[1]
    (OUT / "logo-dark.svg").write_text(_svg(full[0] + 2 * pad, full[1] + 2 * pad, _g(full, pad, pad), 0.09 * full[1], title), encoding="utf-8")
    sw = tx[0]
    pad2 = 0.12 * sw
    es = sw * 0.55 / em[0]
    h = pad2 + em[1] * es + 0.12 * sw + tx[1] + pad2
    (OUT / "logo-dark-stacked.svg").write_text(
        _svg(sw + 2 * pad2, h, _g(em, pad2 + (sw - em[0] * es) / 2, pad2, es) + _g(tx, pad2, pad2 + em[1] * es + 0.12 * sw), 0.05 * sw, title), encoding="utf-8")
    side = em[0] * 1.22
    (OUT / "emblem-dark.svg").write_text(_svg(side, side, _g(em, (side - em[0]) / 2, (side - em[1]) / 2), 0.2 * side, title), encoding="utf-8")
    return {n: (round(p[0] / K), round(p[1] / K)) for n, p in parts.items()}


if __name__ == "__main__":
    print(build())
