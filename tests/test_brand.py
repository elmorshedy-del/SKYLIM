"""The logo (marketing/brand.py): its lettering, proportions and motion, and the images drawn from it.

No database needed.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest

import data
from marketing import brand

STATIC = Path(__file__).resolve().parent.parent / "static"
RASTERS = {"og.png": (1200, 630), "logo.png": (512, 512), "apple-touch-icon.png": (180, 180),
           "icon-192.png": (192, 192), "icon-512.png": (512, 512), "email-logo.png": (600, 196)}
FAVICON_SIZES = [16, 32, 48]


def png_info(blob: bytes) -> tuple[int, int, dict[str, str]]:
    """Width, height and tEXt entries of a PNG."""
    assert blob[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", blob[16:24])
    text, i = {}, 8
    while i < len(blob):
        length, kind = struct.unpack(">I4s", blob[i:i + 8])
        if kind == b"tEXt":
            key, value = blob[i + 8:i + 8 + length].split(b"\0", 1)
            text[key.decode("latin-1")] = value.decode("latin-1")
        i += 12 + length
    return width, height, text


def ico_frames(blob: bytes) -> list[tuple[int, bytes]]:
    """(size, image bytes) of each frame of a Windows icon, in file order."""
    _, kind, count = struct.unpack("<HHH", blob[:6])
    assert kind == 1
    frames = []
    for j in range(count):
        w, _, _, _, _, _, size, offset = struct.unpack("<BBBBHHII", blob[6 + 16 * j:22 + 16 * j])
        frames.append((w or 256, blob[offset:offset + size]))
    return frames


def test_lettering_spells_the_brand():
    """tools/make_brand.py outlined the current name and tagline; run it again after changing data.BRAND."""
    assert brand.art("wordmark")["text"] == data.BRAND["short"]
    assert brand.art("tagline")["text"] == data.BRAND["tagline"].upper()


def test_lockups_keep_the_films_proportions():
    """Full lockup: the name 1.28 times the disc's width and the tagline exactly as wide, stacked disc, name,
    tagline without touching. Compact lockup: the tagline exactly as wide as the name and under it, the disc
    0.92 times the height of the two lines, centred on them and clear of them on their left."""
    w, t = brand.art("wordmark"), brand.art("tagline")
    p = brand.layout("primary")
    disc = 200 * p["emblem"][2]
    (_, word_y, ks), (_, tag_y, kt) = p["word"], p["tag"]
    assert (w["x1"] - w["x0"]) * ks == pytest.approx(1.28 * disc)
    assert (t["x1"] - t["x0"]) * kt == pytest.approx(disc)
    assert disc / 2 < word_y + w["y0"] * ks < word_y + w["y1"] * ks < tag_y + t["y0"] * kt

    c = brand.layout("compact")
    cx, cy, k = c["emblem"]
    (word_x, word_y, kw), (tag_x, tag_y, kt) = c["word"], c["tag"]
    left = word_x + w["x0"] * kw
    assert (t["x1"] - t["x0"]) * kt == pytest.approx((w["x1"] - w["x0"]) * kw)
    assert tag_x + t["x0"] * kt == pytest.approx(left)
    assert word_y + w["y1"] * kw < tag_y + t["y0"] * kt
    top, bottom = word_y + w["y0"] * kw, tag_y + t["y1"] * kt
    assert 200 * k == pytest.approx(.92 * (bottom - top))
    assert cy == pytest.approx((top + bottom) / 2)
    assert cx + 100 * k < left


@pytest.mark.parametrize("kind", ["primary", "compact"])
def test_every_moving_part_rests_where_its_motion_ends(kind):
    """Each animated part is drawn once, with no transform attribute of its own (a CSS transform would replace
    it), and its own style is where its motion ends: the flare hidden, everything else in place. So the logo
    is finished wherever the motion does not run."""
    svg = brand.lockup(kind, motion="intro")
    for name, keys in brand.MOTION:
        tags = re.findall(rf'<[a-z]+ class="cl-{name}"[^>]*>', svg)
        assert len(tags) == 1, name
        assert " transform=" not in tags[0], name
        end = keys[-1][1]
        assert ('opacity="0"' in tags[0]) == (end.get("opacity") == 0), name
        assert end.get("transform", "none") == "none", name


def test_the_header_logo_shows_the_films_flare_brighter():
    """The compact lockup is only ever shown small (the site's header), where the film's light is too faint to
    notice. Its flare has the film's shapes and sizes, so it is no larger and no hazier, only brighter, with the
    streaks a pixel thick; the full lockup keeps the film's own."""
    film, small = brand.FLARE["film"], brand.FLARE["small"]
    assert small["halo"][0] == film["halo"][0] and small["core"][0] == film["core"][0]
    assert small["vstreak"][1] == film["vstreak"][1] and small["hstreak"][0] == film["hstreak"][0]
    assert small["halo"][1] > film["halo"][1] and small["core"][1] > film["core"][1]
    assert small["vstreak"][2] >= film["vstreak"][2] and small["hstreak"][2] >= film["hstreak"][2]
    assert small["vstreak"][0] > film["vstreak"][0] and small["hstreak"][1] > film["hstreak"][1]
    for kind, light in (("compact", small), ("primary", film)):
        streak = re.search(r'<rect class="cl-vs"[^>]* width="([\d.]+)"', brand.lockup(kind, motion="intro"))
        assert float(streak.group(1)) == light["vstreak"][0], kind


@pytest.mark.parametrize("kind", ["primary", "compact"])
def test_a_still_logo_has_no_motion_hooks(kind):
    svg = brand.lockup(kind)
    assert 'class="cl-' not in svg and "brand-" not in svg and " id=" not in svg


def test_motion_runs_forward_and_ends_with_the_film():
    """Keyframes move forward in time, nothing eases out of the last one, and all is still within four seconds
    (the length of docs/brand/rising-star.mp4)."""
    for name, keys in brand.MOTION:
        times = [t for t, _, _ in keys]
        assert times[0] >= 0 and times == sorted(set(times)), name
        assert keys[-1][2] is None, name
    assert max(keys[-1][0] for _, keys in brand.MOTION) <= 4.0


def test_reduced_motion_shows_the_finished_logo():
    """With reduced motion every animated part stops, through the motion's own selector (so with the same
    specificity) placed after it, and a footer logo waiting for its reveal is shown at once."""
    css = brand.motion_css()
    reduced = css.index("@media (prefers-reduced-motion:reduce)")
    assert f"{brand.PLAYING} [class^=cl-]{{animation:none}}" in css[reduced:]
    assert ".brand-reveal.pre{visibility:visible}" in css[reduced:]
    for name, _ in brand.MOTION:
        assert css.index(f"{brand.PLAYING} .cl-{name}{{animation:cl-{name} ") < reduced, name


def test_logos_on_one_page_keep_their_ids_apart():
    """Header and footer logos share a page: each one's ids carry its own prefix and its references stay inside it."""
    for prefix, svg in (("hd", brand.lockup("compact", motion="intro", ids="hd")),
                        ("ft", brand.lockup("primary", motion="reveal", ids="ft"))):
        ids = re.findall(r'\sid="([^"]+)"', svg)
        assert ids and all(i.startswith(prefix + "-") for i in ids), prefix
        assert set(re.findall(r"url\(#([^)]+)\)", svg)) <= set(ids), prefix


def test_favicon_svg_is_the_emblem():
    """build.py writes static/favicon.svg from the logo."""
    assert (STATIC / "favicon.svg").read_text() == brand.favicon_svg()


def test_raster_images_are_drawn_from_the_current_logo():
    """tools/make_images.py records brand.fingerprint() in every image it draws; run it again after changing the logo."""
    mark = brand.fingerprint()
    for name, size in RASTERS.items():
        width, height, text = png_info((STATIC / name).read_bytes())
        assert (width, height) == size, name
        assert text.get("Source") == mark, f"static/{name} shows an older logo: run python3 tools/make_images.py"
    frames = ico_frames((STATIC / "favicon.ico").read_bytes())
    assert [size for size, _ in frames] == FAVICON_SIZES
    for size, png in frames:
        width, height, text = png_info(png)
        assert (width, height) == (size, size)
        assert text.get("Source") == mark, "static/favicon.ico shows an older logo: run python3 tools/make_images.py"


def test_serif_type_is_set_in_cuts_whose_hairlines_show():
    """Bodoni Moda's display cuts, which the browser picks at heading sizes, thin its hairlines to a fifth of a pixel
    (static/site.css, hairlines). Every rule that sets the serif with the font shorthand, which resets the optical
    size, is followed by an optical size of 18 or less for each of its selectors: in the same rule or a later one."""
    for name in ("site.css", "app.css"):
        css = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(), flags=re.S)
        rules = [([s.strip() for s in m.group(1).split(",")], m.group(2)) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css)]
        for i, (selectors, body) in enumerate(rules):
            font = re.search(r"(?:^|;)\s*font:[^;]*var\(--serif\)", body)
            if not font:
                continue
            for s in selectors:
                after = [body[font.end():]] + [b for later, b in rules[i + 1:] if s in later]
                sizes = [int(n) for b in after for n in re.findall(r'font-variation-settings:\s*"opsz" (\d+)', b)]
                assert sizes and sizes[-1] <= 18, f"{name}: {s} has no optical size after its font shorthand"


def test_emails_are_set_in_the_sites_type():
    """Every email extends one layout. Its headings carry the site's "booking confirmed" settings (.done h3), cut of
    Bodoni Moda included, and its text the site's own font lists (static/tokens.css), with no fonts of its own."""
    folder = STATIC.parent / "app" / "templates" / "email"
    layout = (folder / "_layout.html").read_text()
    tokens = (STATIC / "tokens.css").read_text()
    flat = lambda v: re.sub(r"\s*,\s*", ",", v.strip())
    ff, serif = (flat(re.search(rf"--{n}:([^;]+);", tokens).group(1)) for n in ("ff", "serif"))
    done = re.search(r"\.done h3\{[^}]*font:(\d+)[^}]*letter-spacing:-?(\.\d+)em", (STATIC / "site.css").read_text())
    rule = re.search(r"\.serif \{([^}]*)\}", layout).group(1)
    assert flat(re.search(r"font-family:([^;]+);", rule).group(1)) == serif
    assert f"font-weight: {done.group(1)};" in rule and f"letter-spacing: -0{done.group(2)}em;" in rule
    assert "font-optical-sizing: none;" in rule and 'font-variation-settings: "opsz" 12;' in rule
    used = {flat(f) for f in re.findall(r"font-family:([^;]+);", re.sub(r"@font-face \{[^}]*\}", "", layout))}
    assert used == {ff, serif}
    for page in folder.glob("*.html"):
        if page.name != "_layout.html":
            assert '{% extends "_layout.html" %}' in page.read_text() and "font-family" not in page.read_text(), page.name
