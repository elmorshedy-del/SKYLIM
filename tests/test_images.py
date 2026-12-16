"""Photographs (marketing/images.py): each slot's file, its description and the pages that show it.

No database needed.
"""
from __future__ import annotations

import re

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
    """The home page shows its slots once, those of the section the server adds on each request included
    (images.LIVE: Celeste Stars, in place of page.STARS_SLOT while the program is on); each landing page shows the
    Escalade's cabin photographs, and no other; Pricing and the FAQ show none."""
    from app.services import rewards
    from app.web import site as served

    assert served.STARS_SLOT == site.STARS_SLOT and rendered["/"].count(site.STARS_SLOT) == 1
    live = stars_section.render(rewards.default(), rewards.Switches(True, True, True))
    assert slots_on(live) == list(images.LIVE)
    assert sorted(slots_on(rendered["/"].replace(site.STARS_SLOT, live))) == sorted(set(images.SLOTS) - {"cabin.1", "cargo"})
    assert not set(slots_on(rendered["/"])) & set(images.LIVE)
    menu = {p["path"] for p in landing_pages.MENU_PAGES}
    for path, html in rendered.items():
        if path != "/":
            assert slots_on(html) == ([] if path in menu else ["cabin.1", "cargo"]), path


def test_static_cabin_and_cargo_photos(rendered):
    assert images.slides("cabin") == ["cabin.1"]
    menu = {p["path"] for p in landing_pages.MENU_PAGES}
    for path, html in rendered.items():
        if path in menu or path == "/":
            continue
        cabin = re.search(r'<figure class="gallery cabin-photo">.*?</figure>', html, re.S).group()
        assert slots_on(cabin) == ["cabin.1"]
        assert 'data-gallery' not in html and not thumbs_on(html)
        fits = html.split('id="fits"', 1)[1].split('See every onboard amenity', 1)[0]
        cargo = re.search(r'<figure class="fit-cargo">.*?</figure>', fits, re.S).group()
        assert slots_on(cargo) == ["cargo"]
        assert 'Shown with the third row folded.' in cargo


def test_home_escalade_uses_the_approved_layout_and_reserve_link(rendered):
    home = rendered["/"]
    assert home.index('id="services"') < home.index('id="cabin"')
    section = re.search(r'<section class="escalade-reference".*?</section>', home, re.S).group()
    assert slots_on(section) == ["escalade.cabin", "escalade.exterior", "escalade.cargo"]
    assert 'href="#reserve"' in section and 'Check rates &amp; reserve' in section
    assert all(images.SLOTS[slot].size[0] >= 1500 for slot in slots_on(section))
    assert '<table aria-label="Seating and luggage capacity">' in section
    assert '<h3>A private lounge, <em>curb to curb.</em></h3>' in section
    assert '<dt>First-class amenities</dt>' in section
    assert 'A Private Lounge That Happens to Move.' in section


def test_only_the_first_slide_loads_ahead_and_nothing_shifts(rendered):
    """The hero's first photograph is fetched first; the rest wait until they near the screen. Every photograph
    states its size, so the page does not move as it arrives, and its URL changes with its content."""
    for path, html in rendered.items():
        imgs = [i for i in re.findall(r"<img [^>]+>", html) if slots_on(i) or thumbs_on(i)]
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
