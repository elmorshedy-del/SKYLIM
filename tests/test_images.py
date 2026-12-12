"""Photographs (marketing/images.py): each slot's file, its description and the pages that show it.

No database needed.
"""
from __future__ import annotations

import re
from html import escape

import pytest

import landing_pages
from marketing import images, page as site, stars_section


@pytest.fixture(scope="module")
def rendered() -> dict[str, str]:
    out = {"/": site.render()}
    out.update({p["path"]: site.render_landing(p) for p in landing_pages.PAGES})
    out.update({p["path"]: site.render_menu(p) for p in landing_pages.MENU_PAGES})
    return out


def slots_on(html: str) -> list[str]:
    return re.findall(r'<img [^>]*data-slot="([^"]+)"', html)


def thumbs_on(html: str) -> list[str]:
    return re.findall(r'<img [^>]*data-thumb="([^"]+)"', html)


@pytest.mark.parametrize("slot", sorted(images.SLOTS))
def test_each_slot_has_a_file_named_after_it(slot):
    photo = images.SLOTS[slot]
    stem, _, ext = photo.file.rpartition(".")
    assert stem == slot.replace(".", "-") and ext in ("jpg", "webp", "png"), photo.file
    assert photo.path.is_file(), photo.file
    width, height = photo.size
    assert width > 0 and height > 0 and 1 / 3 < width / height < 3, (photo.file, photo.size)
    if photo.thumb:
        assert photo.thumb == f"{stem}-thumb.{ext}" and photo.thumb_path.is_file(), photo.thumb
        tw, th = images.image_size(photo.thumb_path)
        assert tw < width and abs(tw / th - width / height) < 0.3, (photo.thumb, (tw, th))


def test_no_file_in_the_images_folder_goes_unused():
    on_disk = {p.name for p in images.DIR.iterdir() if not p.name.startswith(".")}
    assert on_disk == ({photo.file for photo in images.SLOTS.values()}
                       | {photo.thumb for photo in images.SLOTS.values() if photo.thumb})


def test_each_photograph_is_described_and_sourced():
    alts = [photo.alt for photo in images.SLOTS.values()]
    assert len(set(alts)) == len(alts), "two photographs share a description"
    for slot, photo in images.SLOTS.items():
        assert 30 <= len(photo.alt) <= 160, slot
        assert not re.match(r"(?i)(an? )?(image|photo|picture|photograph) of\b", photo.alt), slot
        assert re.fullmatch(r"\d{1,3}% \d{1,3}%", photo.focus), slot
        assert photo.source, f"{slot}: record where the photograph comes from"


def test_hero_slides_are_numbered_from_one_and_shown_in_order(rendered):
    slides = images.hero_slides()
    assert slides and slides == [f"hero.{i}" for i in range(1, len(slides) + 1)]
    assert slots_on(rendered["/"])[:len(slides)] == slides


def test_slots_appear_on_the_pages_that_show_their_sections(rendered):
    """The home page shows every slot once, those of the section the server adds on each request included
    (images.LIVE: Celeste Stars, in place of page.STARS_SLOT while the program is on); each landing page shows the
    Escalade's cabin photographs, and no other; Pricing and the FAQ show none."""
    from app.services import rewards
    from app.web import site as served

    assert served.STARS_SLOT == site.STARS_SLOT and rendered["/"].count(site.STARS_SLOT) == 1
    live = stars_section.render(rewards.default(), rewards.Switches(True, True, True))
    assert slots_on(live) == list(images.LIVE)
    assert sorted(slots_on(rendered["/"].replace(site.STARS_SLOT, live))) == sorted(images.SLOTS)
    assert not set(slots_on(rendered["/"])) & set(images.LIVE)
    menu = {p["path"] for p in landing_pages.MENU_PAGES}
    for path, html in rendered.items():
        if path != "/":
            assert slots_on(html) == ([] if path in menu else images.slides("cabin")), path


def test_the_cabin_carousel_shows_its_slides_in_order(rendered):
    """The Escalade's cabin photographs (sections.cabin): numbered from one, each with a label, a title and a
    thumbnail. The first is shown and the others wait, hidden, until chosen (static/site.js); each thumbnail
    carries its slide's label and title, and the caption opens on the first's."""
    slides = images.slides("cabin")
    assert slides == [f"cabin.{i}" for i in range(1, len(slides) + 1)] and len(slides) >= 2
    for slot in slides:
        photo = images.SLOTS[slot]
        assert photo.label and photo.caption and photo.thumb, slot
    menu = {p["path"] for p in landing_pages.MENU_PAGES}
    for path, html in rendered.items():
        if path in menu:
            continue
        gallery = re.search(r'<figure class="gallery".*?</figure>', html, re.S).group()
        assert slots_on(gallery) == slides and thumbs_on(gallery) == slides, path
        shown = [s for s in slides if re.search(rf'<img (?![^>]* hidden)[^>]*data-slot="{s}"', gallery)]
        assert shown == slides[:1], path
        for i, slot in enumerate(slides):
            photo = images.SLOTS[slot]
            button = re.search(rf'<button [^>]*data-slide="{i}"[^>]*>', gallery).group()
            assert f'data-label="{escape(photo.label)}"' in button and f'data-title="{escape(photo.caption)}"' in button
            assert f'aria-pressed="{"true" if i == 0 else "false"}"' in button, (path, slot)
        first = images.SLOTS[slides[0]]
        assert f"<span data-label>{escape(first.label)}</span>" in gallery and f">{escape(first.caption)}</p>" in gallery


def test_only_the_first_slide_loads_ahead_and_nothing_shifts(rendered):
    """The hero's first photograph is fetched first; the rest wait until they near the screen. Every photograph
    states its size, so the page does not move as it arrives, and its URL changes with its content."""
    for path, html in rendered.items():
        imgs = re.findall(r"<img [^>]+>", html)
        eager = [i for i in imgs if 'loading="lazy"' not in i]
        assert eager == [i for i in imgs if 'fetchpriority="high"' in i], path
        assert [slots_on(i) for i in eager] == ([["hero.1"]] if path == "/" else []), path
        for i in imgs:
            if thumbs_on(i):
                photo = images.SLOTS[thumbs_on(i)[0]]
                w, h = images.image_size(photo.thumb_path)
                assert f'width="{w}" height="{h}"' in i and f"/static/images/{photo.thumb}?v=" in i, (path, i)
                assert 'alt=""' in i, (path, i)
            else:
                slot = slots_on(i)[0]
                w, h = images.SLOTS[slot].size
                assert f'width="{w}" height="{h}"' in i and f'src="{images.SLOTS[slot].src}"' in i, (path, slot)
            assert re.search(r'\?v=[0-9a-f]{10}"', i), (path, i)
