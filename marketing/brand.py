"""The logo, composed from outlined lettering (static/brand/*.svg, made by tools/make_brand.py)
and a line drawing of the vehicle: the Escalade in side profile (marketing/escalade.py).

Geometry follows the design's layout: wordmark 112 px with line-height 1.05 and 14 px top
padding; the car's art box stretched to the lockup width and pulled up 6 px; tagline row 20 px
below, 20 px Jost tracked 0.46em between two 1 px rules with 14 px gaps. Colours are the
design's: navy #0A0E1C, ice #9FD8E6, cream #F4F1EA.
"""
from __future__ import annotations

import re
from functools import lru_cache
from html import escape as e
from pathlib import Path

import data
from .escalade import ART_H, ART_W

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


# stroke width, opacity and animation length (pathLength, matching the dash values in static/site.css)
_STYLE = {"body": (2, 1, 900), "window": (1.3, .65, 600), "wheel": (2, 1, 120), "fade": (1.3, .6, 0),
          "glint": (3, 1, 450), "ground": (1.2, 1, 500)}
_ORDER = ("ground", "body", "window", "fade", "wheel")       # wheels last but one: their fill hides what is behind


def _suv(i: str) -> str:
    """The vehicle: the Escalade in side profile (marketing/escalade.py), front to the right, the star on its
    headlamp and a beam ahead. viewBox 0 0 ART_W ART_H. `i` prefixes ids, unique per logo; class names drive
    the draw-on animation (static/site.css)."""
    from . import escalade as E
    paths = E.paths()

    def tag(name: str) -> str:
        role, d = paths[name]
        width, opacity, length = _STYLE[role]
        extra = f' pathLength="{length}"' if length else ""
        if role == "ground":
            extra += f' stroke="url(#{i}gg)"'
        elif role == "glint":
            extra += f' stroke="#fff" filter="url(#{i}soft)"'
        elif opacity != 1:
            extra += f' stroke-opacity="{opacity}"'
        if role == "wheel":
            extra += f' fill="{NAVY}"'
        return f'<path class="cl-{role}" d="{d}" stroke-width="{width}"{extra}/>'

    on_wheel = [n for n in paths if n[:3] in ("rim", "spo", "hub")]
    names = sorted((n for n in paths if n not in on_wheel and paths[n][0] != "glint"),
                   key=lambda n: _ORDER.index(paths[n][0]))
    names += on_wheel + ["glint"]
    sx, sy = E.star()
    return f"""<defs>
<linearGradient id="{i}gg" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{ART_W:g}" y2="0"><stop offset="0" stop-color="{ICE}" stop-opacity="0"/><stop offset=".5" stop-color="{ICE}" stop-opacity=".5"/><stop offset="1" stop-color="{ICE}" stop-opacity="0"/></linearGradient>
<linearGradient id="{i}bg" gradientUnits="userSpaceOnUse" x1="{sx + 4:.1f}" y1="0" x2="{ART_W - 2:g}" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<filter id="{i}glow" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="4"/></filter>
<filter id="{i}soft" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="1.3"/></filter>
</defs>
<g fill="none" stroke="{ICE}" stroke-linecap="round" stroke-linejoin="round">
""" + "\n".join(tag(n) for n in names) + f"""
<path class="cl-beam" d="M{sx + 4:.1f} {sy:.1f}L{ART_W - 2:g} {sy - 3:.1f}" stroke="url(#{i}bg)" stroke-width="3"/>
</g>
<g transform="translate({sx:.1f} {sy:.1f})"><g class="cl-star"><circle r="10" fill="{ICE}" opacity=".5" filter="url(#{i}glow)"/>
<path d="M0-9C.81-2.52 2.52-.81 9 0 2.52.81.81 2.52 0 9-.81 2.52-2.52.81-9 0-2.52-.81-.81-2.52 0-9Z" fill="#fff"/></g></g>"""


@lru_cache(maxsize=None)
def layout() -> dict:
    """Positions in the design's pixel space (origin: top-left of the lockup)."""
    w, t = art("wordmark"), art("tagline")
    tag_w = t["advance"] + 0.46 * t["size"]                          # tracking + text-indent
    width = max(w["advance"], tag_w + 60)                           # 16 px rule + 14 px gap, both sides
    line = 1.05 * w["size"]
    word_base = 14 + (line - (w["ascent"] + w["descent"])) / 2 + w["ascent"]
    s = width / ART_W
    suv_top, suv_h = 14 + line - 6, ART_H * s
    row_top = suv_top + suv_h + 20
    rule = (width - 28 - tag_w) / 2
    tag_base = row_top + (20 - (t["ascent"] + t["descent"])) / 2 + t["ascent"]
    top = min(0.0, word_base + w["y0"])
    return {"width": width, "top": top, "height": row_top + 20 - top, "word_x": (width - w["advance"]) / 2,
            "word_base": word_base, "suv": (round((width - ART_W * s) / 2, 3), round(suv_top, 3), round(s, 5)),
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
