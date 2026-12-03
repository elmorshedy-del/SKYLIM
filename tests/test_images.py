"""Photographs (marketing/images.py): each slot's file, its description and the pages that show it.

No database needed.
"""
from __future__ import annotations

import re

import pytest

import landing_pages
from marketing import images, page as site


@pytest.fixture(scope="module")
def rendered() -> dict[str, str]:
    out = {"/": site.render()}
    out.update({p["path"]: site.render_landing(p) for p in landing_pages.PAGES})
    out.update({p["path"]: site.render_menu(p) for p in landing_pages.MENU_PAGES})
    return out


def slots_on(html: str) -> list[str]:
    return re.findall(r'<img [^>]*data-slot="([^"]+)"', html)


@pytest.mark.parametrize("slot", sorted(images.SLOTS))
def test_each_slot_has_a_file_named_after_it(slot):
    photo = images.SLOTS[slot]
    stem, _, ext = photo.file.rpartition(".")
    assert stem == slot.replace(".", "-") and ext in ("jpg", "webp", "png"), photo.file
    assert photo.path.is_file(), photo.file
    width, height = photo.size
    assert width > 0 and height > 0 and 1 / 3 < width / height < 3, (photo.file, photo.size)


def test_no_file_in_the_images_folder_goes_unused():
    on_disk = {p.name for p in images.DIR.iterdir() if not p.name.startswith(".")}
    assert on_disk == {photo.file for photo in images.SLOTS.values()}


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
    """The home page shows every slot once; each landing page shows the Escalade's cabin, and no other; Pricing
    and the FAQ show none."""
    assert sorted(slots_on(rendered["/"])) == sorted(images.SLOTS)
    menu = {p["path"] for p in landing_pages.MENU_PAGES}
    for path, html in rendered.items():
        if path != "/":
            assert slots_on(html) == ([] if path in menu else ["cabin"]), path


def test_only_the_first_slide_loads_ahead_and_nothing_shifts(rendered):
    """The hero's first photograph is fetched first; the rest wait until they near the screen. Every photograph
    states its size, so the page does not move as it arrives, and its URL changes with its content."""
    for path, html in rendered.items():
        imgs = re.findall(r"<img [^>]+>", html)
        eager = [i for i in imgs if 'loading="lazy"' not in i]
        assert eager == [i for i in imgs if 'fetchpriority="high"' in i], path
        assert [slots_on(i) for i in eager] == ([["hero.1"]] if path == "/" else []), path
        for i in imgs:
            slot = slots_on(i)[0]
            w, h = images.SLOTS[slot].size
            assert f'width="{w}" height="{h}"' in i and f'src="{images.SLOTS[slot].src}"' in i, (path, slot)
            assert re.search(r'\?v=[0-9a-f]{10}"', i), (path, slot)
