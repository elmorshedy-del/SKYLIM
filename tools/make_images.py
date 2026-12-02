#!/usr/bin/env python3
"""Render the social share image and the logo from the brand in data.py.

    python3 tools/make_images.py

Writes static/og.png (1200x630, link previews) and static/logo.png (512x512, the
Organization logo Google may show; it asks for at least 112x112), both from the logo in
marketing/brand.py. Re-run after any change to the logo. Uses the Node Playwright and
Chromium already installed on the machine.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from marketing.brand import BRAND_DIR  # noqa: E402

FONT = (ROOT / "static/fonts/inter-tight-latin-wght-normal.woff2").as_uri()
BASE = f"""<style>@font-face{{font-family:I;src:url({FONT}) format('woff2');font-weight:100 900}}
*{{margin:0;box-sizing:border-box}}body{{font-family:I,sans-serif;background:#fff;color:#0A0E1C}}
.lk svg{{display:block;width:100%;height:auto}}</style>"""


def _art() -> str:
    return (BRAND_DIR / "celeste-primary-navy.svg").read_text()


def og_html() -> str:
    """Link preview: the navy artwork on crisp white, with one line of what we do."""
    return BASE + f"""<div style="width:1200px;height:630px;display:flex;flex-direction:column;align-items:center;
  justify-content:center;gap:36px;background:radial-gradient(70% 85% at 95% 0%,#edf4fa,#fff 74%)">
  <div class="lk" style="width:550px">{_art()}</div>
  <div style="font-size:21px;font-weight:600;letter-spacing:.14em;text-transform:uppercase;color:#47566B">
    Chauffeur service · New York City &amp; New Jersey</div>
</div>"""


def logo_html() -> str:
    """The square Organization / checkout image uses the supplied North Star."""
    icon = (BRAND_DIR / "celeste-icon-navy.svg").read_text()
    return BASE + icon


NODE = """
const { chromium } = require('playwright');
(async () => {
  const jobs = JSON.parse(process.argv[1]);
  const executablePath = process.env.CHROMIUM_PATH || undefined;
  const browser = await chromium.launch({ executablePath });
  for (const j of jobs) {
    const page = await browser.newPage({ viewport: { width: j.w, height: j.h }, deviceScaleFactor: 1 });
    await page.goto('file://' + j.html);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: j.out });
  }
  await browser.close();
})();
"""


def main() -> int:
    """Renders with the Node Playwright that ships with the machine (require('playwright'))."""
    import json
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for name, html, (w, h) in [("og.png", og_html(), (1200, 630)), ("logo.png", logo_html(), (512, 512))]:
            src = Path(tmp) / (name + ".html")
            src.write_text("<!DOCTYPE html><meta charset=utf-8>" + html)
            jobs.append({"html": str(src), "out": str(ROOT / "static" / name), "w": w, "h": h})
        subprocess.run(["node", "-e", NODE, json.dumps(jobs)], check=True, cwd=tmp)
    for j in jobs:
        print("wrote", Path(j["out"]).relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
