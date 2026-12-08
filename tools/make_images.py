#!/usr/bin/env python3
"""Render the raster brand images from the logo in marketing/brand.py.

    python3 tools/make_images.py

Writes, into static/:

    og.png                1200 x 630   link previews: the primary lockup on white, and what we do
    logo.png              512 x 512    the emblem: Organization logo (seo.LOGO) and the Stripe Checkout icon
    apple-touch-icon.png  180 x 180    iOS home screens (iOS rounds the corners itself)
    icon-192.png          192 x 192    the web app manifest (static/site.webmanifest)
    icon-512.png          512 x 512
    favicon.ico           16, 32, 48   browsers that do not take static/favicon.svg
    email-logo.png        600 x 196    the compact lockup on white, shown 200 wide atop every email
                                       (app/templates/email/_layout.html); drawn at 3x for sharp phones

Every image is drawn from the vectors at its own size by Chromium (driven by the Node Playwright installed on
the machine), so small icons are rendered for their size rather than scaled down from a large one. Each PNG,
including those inside favicon.ico, records brand.fingerprint() in a tEXt chunk; tests/test_brand.py fails
when the logo has changed since, until this is run again.
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
sys.path.insert(0, str(ROOT))
from marketing import brand  # noqa: E402

FINGERPRINT_KEY = "Source"          # the tEXt keyword tests/test_brand.py reads
SHARE_LINE = "Chauffeur service · New York City &amp; New Jersey"
ICO_SIZES = (16, 32, 48)


def _tokens_css() -> str:
    """The site's own tokens.css (palette, Manrope, Bodoni Moda), its font URLs pointed at the files on disk."""
    return (STATIC / "tokens.css").read_text().replace("url(/static/", f"url({STATIC.as_uri()}/")


def _page(body: str, *, transparent: bool = False) -> str:
    bg = "transparent" if transparent else "var(--paper)"
    return (f"<!DOCTYPE html><meta charset=utf-8><style>{_tokens_css()}"
            f"html,body{{margin:0;background:{bg}}}svg{{display:block;width:100%;height:auto}}</style>{body}")


def _square(svg: str, *, transparent: bool = False) -> str:
    return _page(f'<div style="width:100vw;height:100vh;display:grid;place-items:center">{svg}</div>',
                 transparent=transparent)


def share_html() -> str:
    """Link preview: the primary lockup centred on white, what we do in small capitals beneath it. Both sit
    inside the centre square, so platforms that crop previews square keep them whole."""
    return _page(f"""<div style="width:1200px;height:630px;display:grid;place-content:center;justify-items:center;
  gap:46px">
  <div style="width:280px">{brand.lockup("primary")}</div>
  <p style="margin:0;font:620 15px/1 var(--ff);letter-spacing:.24em;text-transform:uppercase;color:var(--kicker)">
    {SHARE_LINE}</p>
</div>""")


def emblem_svg() -> str:
    """The emblem with brand.PAD around it, so its antialiased edge is never cut."""
    pad = brand.PAD
    return brand.favicon_svg().replace('viewBox="-100 -100 200 200"',
                                       f'viewBox="{-100 - pad} {-100 - pad} {200 + 2 * pad} {200 + 2 * pad}"')


# name -> (width, height, HTML, transparent background)
IMAGES = {
    "og.png": (1200, 630, share_html, False),
    "logo.png": (512, 512, lambda: _square(emblem_svg()), False),
    "apple-touch-icon.png": (180, 180, lambda: _square(brand.tile_svg()), False),
    "icon-192.png": (192, 192, lambda: _square(brand.tile_svg()), False),
    "icon-512.png": (512, 512, lambda: _square(brand.tile_svg()), False),
    "email-logo.png": (600, 196, lambda: _page(brand.lockup("compact")), False),
}
ICO_FRAMES = {f"favicon-{n}.png": (n, n, lambda: _square(brand.favicon_svg(), transparent=True), True)
              for n in ICO_SIZES}

NODE = """
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  for (const j of JSON.parse(process.argv[1])) {
    const page = await browser.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: 1 });
    await page.goto('file://' + j.html);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: j.out, omitBackground: j.transparent });
    await page.close();
  }
  await browser.close();
})();
"""


def render(specs: dict, into: Path) -> dict[str, bytes]:
    """Each spec rendered by Chromium; returns the PNG bytes by name."""
    jobs = []
    for name, (w, h, html, transparent) in specs.items():
        src = into / f"{name}.html"
        src.write_text(html())
        jobs.append({"html": str(src), "out": str(into / name), "w": w, "h": h, "transparent": transparent})
    subprocess.run(["node", "-e", NODE, json.dumps(jobs)], check=True, cwd=into)
    return {name: (into / name).read_bytes() for name in specs}


def stamp(png: bytes, value: str) -> bytes:
    """`png` with a tEXt chunk recording `value` under FINGERPRINT_KEY, placed right after the header."""
    end = 8 + 12 + struct.unpack(">I", png[8:12])[0]               # signature, then IHDR: length, type, data, CRC
    body = f"{FINGERPRINT_KEY}\0{value}".encode("latin-1")
    chunk = struct.pack(">I", len(body)) + b"tEXt" + body + struct.pack(">I", zlib.crc32(b"tEXt" + body))
    return png[:end] + chunk + png[end:]


def ico(frames: list[tuple[int, bytes]]) -> bytes:
    """A Windows icon holding PNG frames (supported by every current browser), smallest first."""
    head = struct.pack("<HHH", 0, 1, len(frames))
    offset, entries = 6 + 16 * len(frames), b""
    for size, png in frames:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    return head + entries + b"".join(png for _, png in frames)


def main(only: list[str]) -> int:
    """Draw every image, or with names given (e.g. email-logo.png) just those."""
    mark = brand.fingerprint()
    unknown = [n for n in only if n not in IMAGES]
    if unknown:
        print("unknown image:", ", ".join(unknown), "- choose from", ", ".join(IMAGES))
        return 2
    images = {n: IMAGES[n] for n in (only or IMAGES)}
    with tempfile.TemporaryDirectory() as tmp:
        pngs = render({**images, **({} if only else ICO_FRAMES)}, Path(tmp))
    for name in images:
        (STATIC / name).write_bytes(stamp(pngs[name], mark))
        print("wrote", f"static/{name}")
    if only:
        return 0
    (STATIC / "favicon.ico").write_bytes(ico([(n, stamp(pngs[f"favicon-{n}.png"], mark)) for n in ICO_SIZES]))
    print("wrote static/favicon.ico", "(" + ", ".join(f"{n}x{n}" for n in ICO_SIZES) + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
