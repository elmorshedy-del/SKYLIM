#!/usr/bin/env python3
"""Outline the logo lettering into SVG paths (no web fonts needed for the logo).

    pip install fonttools uharfbuzz brotli
    python3 tools/make_brand.py

Shapes the text with HarfBuzz exactly as a browser would, from two open-licence (SIL OFL) fonts:
Pinyon Script for the name (downloaded from Google Fonts) and Bodoni Moda for the tagline (the site's
own static/fonts file, at a fixed weight and a small optical size so its hairlines hold at footer sizes).
Writes:

    static/brand/wordmark.svg   data.BRAND["short"] in Pinyon Script, one path, fill = currentColor
    static/brand/tagline.svg    data.BRAND["tagline"] in Bodoni Moda capitals, tracked 0.30em

Each file records its text and metrics as data-* attributes; marketing/brand.py composes them with the
emblem into the lockups, and tools/make_images.py into the share image and icons. Re-run whenever the
name or tagline changes (tests/test_brand.py fails until you do).
"""
from __future__ import annotations

import io
import re
import sys
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import data  # noqa: E402

OUT = ROOT / "static" / "brand"
PINYON_CSS = "https://fonts.googleapis.com/css2?family=Pinyon+Script"
BODONI = ROOT / "static" / "fonts" / "bodoni-moda-latin-standard-normal.woff2"
WORD_SIZE = 112.0                                       # px; the lockups scale it
TAG_SIZE, TAG_TRACKING, TAG_AXES = 20.0, 0.30, {"wght": 540, "opsz": 9}


def pinyon() -> bytes:
    """Pinyon Script as TrueType via the Google Fonts CSS API (an old user agent gets a .ttf URL)."""
    req = urllib.request.Request(PINYON_CSS, headers={"User-Agent": "Mozilla/4.0"})
    css = urllib.request.urlopen(req, timeout=30).read().decode()
    url = re.search(r"src: url\((https://[^)]+\.ttf)\)", css).group(1)
    return urllib.request.urlopen(url, timeout=30).read()


def static_font(path: Path, axes: dict[str, float]) -> bytes:
    """A variable woff2 pinned to `axes`, as TrueType bytes HarfBuzz can shape."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    font = instancer.instantiateVariableFont(TTFont(str(path)), axes)
    font.flavor = None
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def outline(font_bytes: bytes, text: str, size: float, tracking_em: float = 0.0) -> tuple[str, dict]:
    """SVG path data for `text` at `size` px, baseline at y=0, and its metrics: ink box (x0, y0, x1, y1),
    advance, cap height. Tracking goes between letters only, so the ink box is the text's optical width."""
    import uharfbuzz as hb
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    font = hb.Font(hb.Face(hb.Blob(font_bytes)))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})

    tt = TTFont(io.BytesIO(font_bytes))
    scale = size / tt["head"].unitsPerEm
    glyphs, order = tt.getGlyphSet(), tt.getGlyphOrder()
    pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
    box = BoundsPen(glyphs)
    shaped = list(zip(buf.glyph_infos, buf.glyph_positions))
    x = 0.0
    for i, (info, pos) in enumerate(shaped):
        name = order[info.codepoint]
        # font units -> px, y flipped (SVG y grows downward)
        matrix = (scale, 0, 0, -scale, x + pos.x_offset * scale, -pos.y_offset * scale)
        glyphs[name].draw(TransformPen(pen, matrix))
        glyphs[name].draw(TransformPen(box, matrix))
        x += pos.x_advance * scale + (tracking_em * size if i < len(shaped) - 1 else 0)
    x0, y0, x1, y1 = box.bounds
    return pen.getCommands(), {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "advance": x, "size": size,
                               "cap": tt["OS/2"].sCapHeight * scale}


def write(name: str, text: str, d: str, meta: dict) -> None:
    x0, y0, x1, y1 = meta["x0"], meta["y0"], meta["x1"], meta["y1"]
    attrs = " ".join(f'data-{k}="{v:.3f}"' for k, v in meta.items())
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f}" '
           f'data-text="{escape(text)}" {attrs}><path fill="currentColor" d="{d}"/></svg>\n')
    (OUT / name).write_text(svg)
    print(f"wrote static/brand/{name}  {len(svg) / 1024:.1f} KB")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    name, tagline = data.BRAND["short"], data.BRAND["tagline"].upper()
    write("wordmark.svg", name, *outline(pinyon(), name, WORD_SIZE))
    write("tagline.svg", tagline, *outline(static_font(BODONI, TAG_AXES), tagline, TAG_SIZE, TAG_TRACKING))
    return 0


if __name__ == "__main__":
    sys.exit(main())
