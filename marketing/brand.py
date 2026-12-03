"""Celeste's logo, drawn in code: the Rising Star emblem, the script name and the tagline.

The emblem (a midnight disc, a horizon, a star rising over it and its reflection on the water) was supplied
as a short film, kept for reference in docs/brand/rising-star.mp4. Its geometry and choreography were
measured from that film frame by frame and fitted, so the logo renders as crisp vectors at any size and
replays the same motion. The lettering is outlined from open-licence fonts by tools/make_brand.py
(static/brand/*.svg): Pinyon Script for the name, Bodoni Moda capitals for the tagline.

    lockup("primary")        emblem over name over tagline: footer, share image
    lockup("compact")        emblem beside the name, the tagline beneath it: site and app headers
    favicon_svg(), tile_svg()   the emblem alone, for browser and home-screen icons
    fingerprint()            a digest of the artwork, recorded in the raster images drawn from it
    motion_css()             the film's choreography as CSS, inlined with the site styles (page.py)
"""
from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from html import escape as e
from pathlib import Path

BRAND_DIR = Path(__file__).resolve().parent.parent / "static" / "brand"
NAVY, PAPER = "#0A0E1C", "#FFFFFF"     # the disc and lettering; the star, horizon and light take the paper's white

# ------------------------------------------------------------------ the emblem
# Units: the disc's radius is 100 and its centre the origin, y pointing down. Measured from the film's
# 1080-pixel frames (radius 228 px there) by least-squares fits of the rendered shapes to the pixels.
HORIZON = 27.725                                    # top edge of the horizon bar, below the centre
BAR = (160.0, 4.474)                                # width, height
STAR = {"side": 45.267, "diagonal": 31.0, "top": 77.406, "inner": 10.069}   # from the star's centre, on the horizon
REFLECTIONS = ((47.149, 2.705, 84.04, .536),        # top, height, width, white opacity
               (62.135, 1.974, 36.05, .287))
# The flare, centred on the star: a broad halo and a bright core of white light that bloom outwards
# together, and two streaks. "film" is the film's light. "small" is the same light for the compact lockup,
# whose disc is only 47 to 56 pixels across in the site's header, where the film's is too faint to notice and
# its streaks are finer than a pixel: the same shapes, sizes and timing, brighter, the streaks a pixel thick.
#   halo     radius, opacity at the centre (fades linearly)
#   core     radius, opacity at the centre, falloff exponent
#   vstreak  width, length down the water, opacity at the star
#   hstreak  length along the horizon, thickness, opacity at the star
FLARE = {"film": {"halo": (65.79, .236), "core": (30.70, .755, 1.4), "vstreak": (1.754, 61.4, .77),
                  "hstreak": (179.8, 2.2, .8)},
         "small": {"halo": (65.79, .34), "core": (30.70, 1.0, 1.1), "vstreak": (4.5, 61.4, 1.0),
                   "hstreak": (179.8, 6.5, 1.0)}}
RISE = 113.6                                        # how far below its resting place the star sets out


def _n(v: float) -> str:
    """Compact SVG number: three decimals at most, no trailing zeros, no negative zero."""
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _star() -> str:
    """The star's upper half (all of it that ever rises above the horizon), around its centre."""
    spikes = {0: STAR["side"], 45: STAR["diagonal"], 90: STAR["top"], 135: STAR["diagonal"], 180: STAR["side"]}
    points = []
    for i in range(9):
        a = i * 22.5
        r = spikes.get(a, STAR["inner"])
        points.append(f"{_n(r * math.cos(math.radians(a)))} {_n(-r * math.sin(math.radians(a)))}")
    return "M" + "L".join(points) + "Z"


def _scene(p: str = "", animated: bool = False, light: str = "film") -> str:
    """Everything on the disc: reflections, horizon, star and, when animated, the flare.

    Animated elements carry the cl-* classes that motion_css() drives; each one's transform origin is its
    local origin (the disc's centre, or the star's on the horizon), and none has a transform attribute of
    its own, which a CSS transform would replace. `p` prefixes ids, unique per logo on a page; `light` picks
    the flare (FLARE).
    """
    bw, bh = BAR
    sea = "".join(f'<rect x="{_n(-w / 2)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill-opacity="{a}"/>'
                  for y, h, w, a in REFLECTIONS)
    bar = f'<rect x="{_n(-bw / 2)}" width="{_n(bw)}" height="{_n(bh)}"/>'
    star = f'<path d="{_star()}"/>'
    if not animated:
        return f'<g fill="{PAPER}">{sea}<g transform="translate(0 {_n(HORIZON)})">{bar}{star}</g></g>'

    f = FLARE[light]
    (hr, ha), (cr, ca, ce), (vw, vl, va), (hl, ht, hla) = f["halo"], f["core"], f["vstreak"], f["hstreak"]
    stop = lambda o, a: f'<stop offset="{_n(o)}" stop-color="{PAPER}" stop-opacity="{_n(a)}"/>'  # noqa: E731
    defs = (f'<defs><clipPath id="{p}sky"><rect x="-100" y="{_n(-100 - HORIZON)}" width="200" '
            f'height="{_n(100 + HORIZON)}"/></clipPath>'
            f'<radialGradient id="{p}halo" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="{_n(hr)}">'
            f'{stop(0, ha)}{stop(1, 0)}</radialGradient>'
            f'<radialGradient id="{p}core" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="{_n(cr)}">'
            + "".join(stop(o, ca * (1 - o) ** ce) for o in (0, .2, .4, .6, .8, 1)) + '</radialGradient>'
            f'<linearGradient id="{p}vs" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="{_n(vl)}">'
            f'{stop(0, va)}{stop(1, 0)}</linearGradient>'
            f'<linearGradient id="{p}hs" gradientUnits="userSpaceOnUse" x1="{_n(-hl / 2)}" y1="0" x2="{_n(hl / 2)}" y2="0">'
            f'{stop(0, 0)}{stop(.5, hla)}{stop(1, 0)}</linearGradient></defs>')
    return (defs + f'<g class="cl-sea" fill="{PAPER}">{sea}</g>'
            f'<g transform="translate(0 {_n(HORIZON)})">'
            f'<g class="cl-bloom"><g class="cl-glow" opacity="0"><circle r="{_n(hr)}" fill="url(#{p}halo)"/>'
            f'<circle r="{_n(cr)}" fill="url(#{p}core)"/></g></g>'
            f'<rect class="cl-vs" opacity="0" x="{_n(-vw / 2)}" width="{_n(vw)}" height="{_n(vl)}" fill="url(#{p}vs)"/>'
            f'<rect class="cl-hs" opacity="0" x="{_n(-hl / 2)}" y="{_n(-ht / 2)}" width="{_n(hl)}" height="{_n(ht)}" '
            f'fill="url(#{p}hs)"/>'
            f'<g class="cl-bar" fill="{PAPER}">{bar}</g>'
            f'<g clip-path="url(#{p}sky)"><g class="cl-rise"><g class="cl-pulse" fill="{PAPER}">{star}</g></g></g>'
            f'</g>')


def _emblem(p: str = "", animated: bool = False, light: str = "film") -> str:
    disc = f'<circle r="100" fill="{NAVY}"/>'
    return (f'<g class="cl-disc">{disc}</g>' if animated else disc) + _scene(p, animated, light)


# ------------------------------------------------------------------ lettering and layouts
@lru_cache(maxsize=None)
def art(name: str) -> dict:
    """Outlined lettering from static/brand/<name>.svg: path data plus the data-* metrics make_brand.py wrote."""
    svg = (BRAND_DIR / f"{name}.svg").read_text()
    meta: dict = {k: float(v) for k, v in re.findall(r'data-([a-z0-9]+)="(-?[\d.]+)"', svg)}
    meta["text"] = re.search(r'data-text="([^"]*)"', svg).group(1)
    meta["d"] = re.search(r' d="([^"]+)"', svg).group(1)
    return meta


PAD = 2.0          # breathing room around the artwork, in emblem units, so antialiased edges are never cut


@lru_cache(maxsize=None)
def layout(kind: str) -> dict:
    """Where the parts of a lockup sit, as (x, y, scale) placements in emblem units, plus its viewBox.

    primary: the name 1.28 times as wide as the disc and the tagline exactly as wide, as in the film; the
             gaps (0.15 and 0.16 of the disc's diameter) follow the film's spacing, opened slightly for the
             script's ascenders and the flourish of its C.
    compact: the tagline beneath the name, exactly as wide and centred under it, its top a tenth of the
             name's width below the name's baseline; the disc 0.92 times the height of the two lines,
             centred on them, a fifth of its diameter to their left.
    """
    w = art("wordmark")
    if kind == "primary":
        t = art("tagline")
        ks = 1.28 * 200 / (w["x1"] - w["x0"])
        base = 100 + .15 * 200 - w["y0"] * ks
        kt = 200 / (t["x1"] - t["x0"])
        tag_base = base + .16 * 200 + t["cap"] * kt
        parts = {"emblem": (0.0, 0.0, 1.0), "word": (-(w["x0"] + w["x1"]) / 2 * ks, base, ks),
                 "tag": (-(t["x0"] + t["x1"]) / 2 * kt, tag_base, kt)}
        x0, x1 = min(-100, -(w["x1"] - w["x0"]) / 2 * ks), max(100, (w["x1"] - w["x0"]) / 2 * ks)
        y0, y1 = -100, max(base + w["y1"] * ks, tag_base + t["y1"] * kt)
    elif kind == "compact":
        t = art("tagline")
        kt = (w["x1"] - w["x0"]) / (t["x1"] - t["x0"])
        tag_base = .1 * (w["x1"] - w["x0"]) - t["y0"] * kt
        top, bottom = w["y0"], tag_base + t["y1"] * kt
        d = .92 * (bottom - top)
        cx, cy = w["x0"] - .2 * d - d / 2, (top + bottom) / 2
        parts = {"emblem": (cx, cy, d / 200), "word": (0.0, 0.0, 1.0),
                 "tag": ((w["x0"] + w["x1"]) / 2 - (t["x0"] + t["x1"]) / 2 * kt, tag_base, kt)}
        x0, x1 = cx - d / 2, w["x1"]
        y0, y1 = min(top, cy - d / 2), max(bottom, cy + d / 2)
    else:
        raise ValueError(f"unknown lockup {kind!r}")
    pad = PAD * parts["emblem"][2]
    return {**parts, "box": (x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad)}


MOTIONS = {"static": "", "intro": " brand-intro", "reveal": " brand-reveal"}


def lockup(kind: str = "primary", cls: str = "lockup", *, motion: str = "static", ids: str = "cl",
           label: str = "") -> str:
    """The logo as inline SVG: navy on white, no font requests, crisp at any size.

    kind    "primary" (emblem over name over tagline) or "compact" (emblem beside the name and tagline).
    motion  "static": the finished logo. "intro": plays the film as the page loads (header).
            "reveal": plays it once, when the logo scrolls into view (footer; static/site.js starts it).
    ids     prefixes the logo's internal ids; give each logo on a page its own.
    label   names the logo for assistive technology; leave empty inside a link that is already named.
    """
    L, w = layout(kind), art("wordmark")
    animated = motion != "static"
    hook = (lambda name: f' class="cl-{name}"') if animated else (lambda name: "")
    place = lambda xyk: f'translate({_n(xyk[0])} {_n(xyk[1])}) scale({xyk[2]:.5f})'  # noqa: E731
    a11y = f'role="img" aria-label="{e(label)}"' if label else 'aria-hidden="true" focusable="false"'
    light = "small" if kind == "compact" else "film"
    body = (f'<g transform="{place(L["emblem"])}">{_emblem(ids + "-", animated, light)}</g>'
            f'<g transform="{place(L["word"])}"><path{hook("word")} fill="{NAVY}" d="{w["d"]}"/></g>'
            f'<g transform="{place(L["tag"])}"><path{hook("tag")} fill="{NAVY}" d="{art("tagline")["d"]}"/></g>')
    box = " ".join(_n(v) for v in L["box"])
    return f'<svg class="{e(cls)}{MOTIONS[motion]}" viewBox="{box}" {a11y}>{body}</svg>'


def favicon_svg() -> str:
    """Browser-tab icon: the emblem alone."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 200 200">{_emblem()}</svg>\n'


def tile_svg() -> str:
    """Home-screen and app icons: the emblem's night filling a square (platforms round its corners)."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 200 200">'
            f'<rect x="-100" y="-100" width="200" height="200" fill="{NAVY}"/>{_scene()}</svg>\n')


def fingerprint() -> str:
    """A short digest of the finished artwork. The raster images record the fingerprint they were drawn from
    (tools/make_images.py), so tests/test_brand.py can tell when they need drawing again."""
    return hashlib.sha256((favicon_svg() + tile_svg() + lockup("primary")).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ motion
# The film's choreography, per element: keyframes at seconds from the start, each easing to the next with
# the cubic-bezier fitted to the film's 30 frames a second (None: linear, used for holds). Entrances all
# follow easeOutCubic; the flare's curves were fitted freely. The finished state is each element's own
# style, so the logo is complete wherever animation is unavailable or reduced motion is preferred.
EASE_OUT = (.33, 1, .68, 1)
MOTION: tuple[tuple[str, tuple[tuple[float, dict, tuple | None], ...]], ...] = (
    ("disc", ((0.0, {"opacity": 0, "transform": "scale(.94)"}, EASE_OUT), (.5, {"opacity": 1, "transform": "none"}, None))),
    ("bar", ((.25, {"transform": "scaleX(0)"}, EASE_OUT), (.95, {"transform": "none"}, None))),
    ("rise", ((.34, {"transform": f"translateY({_n(RISE)}px)"}, EASE_OUT), (1.54, {"transform": "none"}, None))),
    ("sea", ((.6, {"opacity": 0}, EASE_OUT), (1.1, {"opacity": 1}, None))),
    ("bloom", ((1.26, {"transform": "scale(.55)"}, (.5, 1, .89, 1)), (1.98, {"transform": "none"}, None))),
    ("glow", ((1.345, {"opacity": 0}, (.5, 1, .89, 1)), (1.626, {"opacity": 1}, None),
              (1.811, {"opacity": 1}, (.522, 0, .37, 1)), (2.574, {"opacity": 0}, None),
              (3.0, {"opacity": 0}, EASE_OUT), (3.32, {"opacity": .48}, None),                 # a last twinkle
              (3.349, {"opacity": .48}, (.516, 0, .423, .872)), (3.948, {"opacity": 0}, None))),
    ("pulse", ((1.463, {"transform": "none"}, (.631, 1.21, .551, .779)), (1.714, {"transform": "scale(1.06)"}, None),
               (1.717, {"transform": "scale(1.06)"}, (.489, 0, .476, .973)), (1.978, {"transform": "none"}, None))),
    ("vs", ((1.565, {"opacity": 0}, (.4, 0, .2, 1)), (1.79, {"opacity": 1}, None),
            (1.83, {"opacity": 1}, (.596, 0, .512, 1)), (2.061, {"opacity": 0}, None))),
    ("hs", ((1.617, {"opacity": 0}, (.5, 1, .89, 1)), (1.754, {"opacity": 1}, (0, 0, 1, .123)),
            (1.904, {"opacity": 0}, None))),
    ("word", ((1.6, {"opacity": 0, "transform": "translateY(4.5px)"}, EASE_OUT),
              (2.4, {"opacity": 1, "transform": "none"}, None))),
    ("tag", ((1.9, {"opacity": 0}, EASE_OUT), (2.6, {"opacity": 1}, None))),
)


PLAYING = ":is(.brand-intro,.brand-reveal.play)"   # a logo whose motion runs


def motion_css() -> str:
    """Keyframes and rules for MOTION. A logo plays when it carries .brand-intro, or .brand-reveal plus .play;
    .brand-reveal.pre hides it until then; reduced motion shows the finished logo at once."""
    rules = []
    for name, keys in MOTION:
        t0, t1 = keys[0][0], keys[-1][0]
        frames = []
        for t, props, ease in keys:
            decl = ";".join(f"{k}:{v}" for k, v in props.items())
            if ease and t < t1:
                decl += f";animation-timing-function:cubic-bezier({','.join(_n(c) for c in ease)})"
            frames.append(f"{_n(100 * (t - t0) / (t1 - t0))}%{{{decl}}}")
        rules.append(f"@keyframes cl-{name}{{{''.join(frames)}}}")
        rules.append(f"{PLAYING} .cl-{name}{{animation:cl-{name} {_n(t1 - t0)}s linear {_n(t0)}s both}}")
    rules.append(".brand-reveal.pre{visibility:hidden}")
    # The same selector as the motion's, so the same specificity: coming last, it wins.
    rules.append(f"@media (prefers-reduced-motion:reduce){{{PLAYING} [class^=cl-]{{animation:none}}"
                 ".brand-reveal.pre{visibility:visible}}")
    return "".join(rules)
