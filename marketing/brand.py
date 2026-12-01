"""The logo, composed from outlined lettering (static/brand/*.svg, made by tools/make_brand.py)
and a line drawing of the vehicle — a full-size luxury SUV in Escalade proportions.

Geometry reproduces the design's layout exactly: wordmark 112 px with line-height 1.05 and
14 px top padding; the SUV artwork (viewBox 420 x 104) stretched to the lockup width and
pulled up 6 px; tagline row 24 px below, 20 px Jost tracked 0.46em between two 1 px rules
with 14 px gaps. Colours are the design's: navy #0A0E1C, ice #9FD8E6, cream #F4F1EA.
"""
from __future__ import annotations

import re
from functools import lru_cache
from html import escape as e
from pathlib import Path

import data

BRAND_DIR = Path(__file__).resolve().parent.parent / "static" / "brand"
NAVY, ICE, CREAM = "#0A0E1C", "#9FD8E6", "#F4F1EA"


@lru_cache(maxsize=None)
def art(name: str) -> dict:
    svg = (BRAND_DIR / f"{name}.svg").read_text()
    meta = {k: float(v) for k, v in re.findall(r'data-([a-z0-9]+)="([-\d.]+)"', svg)}
    meta["d"] = re.search(r' d="([^"]+)"', svg).group(1)
    meta["viewBox"] = re.search(r'viewBox="([^"]+)"', svg).group(1)
    return meta


def wordmark(cls: str = "wm") -> str:
    """The wordmark alone, inheriting the text colour (header, app pages)."""
    w = art("wordmark")
    return (f'<svg class="{cls}" viewBox="{w["viewBox"]}" aria-hidden="true" focusable="false">'
            f'<path fill="currentColor" d="{w["d"]}"/></svg>')


def _spokes(cx: float, cy: float, r0: float = 7.5, r1: float = 14, n: int = 6) -> str:
    """Path data for a multi-spoke wheel (22-inch style)."""
    import math
    out = []
    for k in range(n):
        a = math.radians(90 + k * 360 / n)
        out.append(f"M{cx + r0 * math.cos(a):.1f} {cy - r0 * math.sin(a):.1f}"
                   f"L{cx + r1 * math.cos(a):.1f} {cy - r1 * math.sin(a):.1f}")
    return "".join(out)


def _suv(i: str) -> str:
    """The vehicle: a full-size luxury SUV in profile, drawn in the proportions of the Cadillac Escalade —
    upright tailgate, long flat roof with rails, tall flat hood and blunt nose, big multi-spoke wheels, the
    vertical tail-lamp and L-shaped LED headlamp signatures (no badge). viewBox 0 0 420 104, front to the
    right. `i` prefixes ids, unique per logo; class names drive the draw-on animation (static/site.css)."""
    roof = ("M80 52L80 24C80 16 84 12 92 12L244 11C249 11 252 12.5 254.5 15.5L272 38C273.6 40 276 41 279.5 41.1"
            "L328 42.5C334 42.7 338 45.5 339 50.5")
    return f"""<defs>
<linearGradient id="{i}gg" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="420" y2="0"><stop offset="0" stop-color="{ICE}" stop-opacity="0"/><stop offset=".5" stop-color="{ICE}" stop-opacity=".5"/><stop offset="1" stop-color="{ICE}" stop-opacity="0"/></linearGradient>
<linearGradient id="{i}bg" gradientUnits="userSpaceOnUse" x1="343" y1="0" x2="418" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<filter id="{i}glow" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="4"/></filter>
<filter id="{i}soft" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="1.3"/></filter>
</defs>
<g fill="none" stroke="{ICE}" stroke-linecap="round" stroke-linejoin="round">
<path class="cl-ground" d="M0 97H420" stroke="url(#{i}gg)" stroke-width="1.2"/>
<path class="cl-fade" d="M102 12V9.5H232V12" stroke-opacity=".65" stroke-width="1.3"/>
<path class="cl-body" d="M92 84C85 84 81 80 81 74L80 24C80 16 84 12 92 12L244 11C249 11 252 12.5 254.5 15.5L272 38C273.6 40 276 41 279.5 41.1L328 42.5C334 42.7 338 45.5 339 50.5L340 75C340 80.5 337 84 331.5 84H319A24 24 0 0 0 271 84H170A24 24 0 0 0 122 84Z" stroke-width="2"/>
<path class="cl-window" d="M104 19L241 18.2C244 18.2 246.5 19 248.5 21.2L265 42L99 42.6Z" stroke-opacity=".65" stroke-width="1.3"/>
<path class="cl-fade" d="M200 18.5V42.3M146 18.8V42.5M265 42L269 35.5H277V41.5" stroke-opacity=".65" stroke-width="1.3"/>
<path class="cl-fade" d="M86 51H333M188 56H197M246 56H255" stroke-opacity=".5" stroke-width="1.3"/>
<path class="cl-fade" d="M176 90H265" stroke-opacity=".65" stroke-width="1.6"/>
<path class="cl-fade" d="M84.5 18V60" stroke-width="2.6"/>
<path class="cl-fade" d="M321 46H333.5C335.2 46 336.4 47.2 336.4 48.9V70" stroke-width="2.2"/>
<circle class="cl-wheel" cx="146" cy="79" r="18" fill="{NAVY}" stroke-width="2"/>
<circle class="cl-fade" cx="146" cy="79" r="7" stroke-opacity=".65" stroke-width="1.3"/>
<path class="cl-fade" d="{_spokes(146, 79)}" stroke-opacity=".5" stroke-width="1.3"/>
<circle class="cl-wheel" cx="295" cy="79" r="18" fill="{NAVY}" stroke-width="2"/>
<circle class="cl-fade" cx="295" cy="79" r="7" stroke-opacity=".65" stroke-width="1.3"/>
<path class="cl-fade" d="{_spokes(295, 79)}" stroke-opacity=".5" stroke-width="1.3"/>
<path class="cl-glint" d="{roof}" stroke="#fff" stroke-width="3" filter="url(#{i}soft)"/>
<path class="cl-beam" d="M343 52L418 49" stroke="url(#{i}bg)" stroke-width="3"/>
</g>
<g transform="translate(336.4 49.5)"><g class="cl-star"><circle r="10" fill="{ICE}" opacity=".5" filter="url(#{i}glow)"/>
<path d="M0-9C.81-2.52 2.52-.81 9 0 2.52.81.81 2.52 0 9-.81 2.52-2.52.81-9 0-2.52-.81-.81-2.52 0-9Z" fill="#fff"/></g></g>"""


@lru_cache(maxsize=None)
def layout() -> dict:
    """Positions in the design's pixel space (origin: top-left of the lockup)."""
    w, t = art("wordmark"), art("tagline")
    tag_w = t["advance"] + 0.46 * t["size"]                          # tracking + text-indent
    width = max(w["advance"], tag_w + 60)                           # 16 px rule + 14 px gap, both sides
    line = 1.05 * w["size"]
    word_base = 14 + (line - (w["ascent"] + w["descent"])) / 2 + w["ascent"]
    suv_top, suv_h = 14 + line - 6, width * 0.2476
    s = min(width / 420, suv_h / 104)
    row_top = suv_top + suv_h + 24
    rule = (width - 28 - tag_w) / 2
    tag_base = row_top + (20 - (t["ascent"] + t["descent"])) / 2 + t["ascent"]
    top = min(0.0, word_base + w["y0"])
    return {"width": width, "top": top, "height": row_top + 20 - top, "word_x": (width - w["advance"]) / 2,
            "word_base": word_base, "suv": (round((width - 420 * s) / 2, 3), round(suv_top + (suv_h - 104 * s) / 2, 3),
                                            round(s, 5)),
            "rule_y": row_top + 9.5, "rule": rule, "tag_x": rule + 14 + 0.46 * t["size"], "tag_base": tag_base,
            "tag_w": tag_w}


MODES = {"static": "", "once": " brand-art brand-anim", "loop": " brand-art brand-loop"}


def lockup(cls: str = "lockup", mode: str = "static", ids: str = "cl-", pad: float = 8) -> str:
    """Full logo: wordmark, SUV, rules and tagline.

    mode "static": the finished logo. "once": draws itself once when scrolled into view (footer).
    "loop": the design's own 7-second cycle — draw, hold, fade, redraw (home page hero).
    `ids` must differ for each logo on the same page.
    """
    L, w, t = layout(), art("wordmark"), art("tagline")
    animated = mode != "static"
    a = (lambda c: f' class="cl-{c}"') if animated else (lambda c: "")
    x0, y0, width, height = -pad, L["top"] - pad, L["width"] + 2 * pad, L["height"] + 2 * pad
    sx, sy, s = L["suv"]
    right = L["rule"] + 28 + L["tag_w"]
    suv = _suv(ids)
    if not animated:                       # the glint only exists while animating
        suv = re.sub(r' class="cl-[a-z]+"', "", re.sub(r'<path class="cl-glint"[^>]*/>\n', "", suv))
    return (f'<svg class="{cls}{MODES[mode]}" viewBox="{x0:.2f} {y0:.2f} {width:.2f} {height:.2f}" '
            f'role="img" aria-label="{e(data.BRAND["name"])}">'
            f'<g transform="translate({L["word_x"]:.2f} {L["word_base"]:.2f})"><g{a("word")}><path fill="{CREAM}" d="{w["d"]}"/></g></g>'
            f'<g transform="translate({sx} {sy}) scale({s})">{suv}</g>'
            f'<g fill="{ICE}" opacity=".7"><rect{a("rulel")} x="0" y="{L["rule_y"]:.2f}" width="{L["rule"]:.2f}" height="1"/>'
            f'<rect{a("ruler")} x="{right:.2f}" y="{L["rule_y"]:.2f}" width="{L["width"] - right:.2f}" height="1"/></g>'
            f'<g transform="translate({L["tag_x"]:.2f} {L["tag_base"]:.2f})"><g{a("tag")}><path fill="{CREAM}" d="{t["d"]}"/></g></g>'
            f'</svg>')


def monogram_svg(size: int = 64) -> str:
    """Browser-tab icon: the script initial in cream on a navy tile."""
    m = art("monogram")
    vx, vy, vw, vh = (float(v) for v in m["viewBox"].split())
    k = 0.72 * size / max(vw, vh)
    tx, ty = (size - vw * k) / 2 - vx * k, (size - vh * k) / 2 - vy * k
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
            f'<rect width="{size}" height="{size}" rx="{size * 0.22:.0f}" fill="{NAVY}"/>'
            f'<path transform="translate({tx:.2f} {ty:.2f}) scale({k:.4f})" fill="{CREAM}" d="{m["d"]}"/></svg>\n')
