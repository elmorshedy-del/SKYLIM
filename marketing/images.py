"""The site's photographs, each in a named slot: the place on the page where it appears.

A slot's file lives in static/images/ and is named after the slot ("services.airport" -> services-airport.webp),
so a photograph can be found from the page (every <img> carries data-slot) and the page from the file.

To replace a photograph, overwrite its file (or add one in another format and change `file`), then update its
alt text and focal point here. Width and height are read from the file, and its URL changes with its content,
so browsers never show the old one. To add a photograph, add a slot here and show it from the section it
belongs to with img(slot). A service shows a photo card when it has a services.<code> slot; the others are
listed in text. The hero takes its slides in order: hero.1, hero.2, …; the Escalade's cabin carousel likewise
takes cabin.1, cabin.2, …, each with a small copy for its thumbnail (cabin-1-thumb.webp), a label and a title.

tests/test_images.py checks every slot: its file exists and is named after it, the alt text describes it, it
appears on the pages that show its section, and no file in static/images goes unused.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from html import escape as e
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "static" / "images"
CENTRE = "50% 50%"
DRAFT = "AI-generated concept image from the Celeste Christmas design draft (December 2026)"
CABIN_DRAFT = ("AI-generated concept image from the Celeste Escalade cabin design draft, Cabin First "
               "(December 2026)")


@dataclass(frozen=True)
class Photo:
    file: str                 # in static/images/, named after its slot
    alt: str                  # what it shows, for screen readers and search engines
    focus: str = CENTRE       # the point kept in view when a frame crops it, as a CSS position
    caption: str = ""         # a short line set over the photograph, or a carousel slide's title
    source: str = ""          # provenance: photographer and licence, or how it was made
    label: str = ""           # a carousel slide's name, on its thumbnail and over its title
    thumb: str = ""           # a carousel slide's thumbnail: a small copy, named after the slot with -thumb

    @property
    def path(self) -> Path:
        return DIR / self.file

    @property
    def size(self) -> tuple[int, int]:
        return image_size(self.path)

    @property
    def src(self) -> str:
        return f"/static/images/{self.file}?v={_digest(self.path)}"

    @property
    def thumb_path(self) -> Path:
        return DIR / self.thumb


# Slots shown by a section the server adds to the home page only while its feature is on (static pages carry
# a placeholder): the Celeste Stars section (marketing/stars_section.py).
LIVE = ("stars",)

SLOTS: dict[str, Photo] = {
    # Home page hero: the slides take turns in this order (static/site.js)
    "hero.1": Photo(
        "hero-1.webp",
        "A chauffeur holds the rear door of a black Cadillac Escalade for a guest on Fifth Avenue, "
        "the Rockefeller Center Christmas tree beyond",
        focus="50% 56%", caption="Fifth Avenue · Rockefeller Center",
        source=f"{DRAFT}. Layout referenced, as visual references only, “Rockefeller Center Christmas Tree "
               "2021” by Anthony Quintano (CC BY 2.0) and a 2024 photograph of 30 Rockefeller Plaza from Fifth "
               "Avenue (Wikimedia Commons)."),
    "hero.2": Photo(
        "hero-2.webp",
        "A black Cadillac Escalade on Fifth Avenue at dusk, the Channel Gardens and the Rockefeller Center "
        "Christmas tree beyond",
        focus="64% 62%", caption="Fifth Avenue · Rockefeller Center",
        source=f"{DRAFT}. Composition referenced, as visual references only, a 2024 photograph of 30 "
               "Rockefeller Plaza viewed from Fifth Avenue (Wikimedia Commons) and “Rockefeller Center Christmas "
               "Tree 2021” by Anthony Quintano (CC BY 2.0)."),
    # The Celeste Standard
    "standard": Photo(
        "standard.jpg",
        "A chauffeur in an overcoat and gloves holds the car door open for a guest beneath a lit marquee",
        focus="50% 56%", source=DRAFT),
    # Celeste Stars on the home page, while the program is on. Campaign imagery: Celeste issues no physical card
    # and needs no invitation (docs/design-drafts/celeste-stars-and-referrals)
    "stars": Photo(
        "stars.webp",
        "A silver-embossed Celeste Stars launch invitation resting on a black leather Escalade seat",
        focus="50% 51%", source="Campaign image from the Celeste Stars design draft (December 2026)"),
    # Services: one photo card per service that has a slot, in the order of data.SERVICES
    "services.airport": Photo(
        "services-airport.webp",
        "A chauffeur stands at the door of a black Escalade on the tarmac beside a private jet at sunset",
        focus="50% 40%", source="Photograph supplied by the owner (December 2026), cropped to the card's frame; "
                                "photographer and licence to be recorded"),
    "services.hourly": Photo(
        "services-hourly.jpg",
        "A black Escalade waits outside a New York townhouse at dusk",
        focus="50% 60%", source=DRAFT),
    "services.transfer": Photo(
        "services-transfer.webp",
        "A black Cadillac Escalade on a winding two-lane road through pine woods in the low evening sun",
        focus="50% 62%", source="Photograph supplied by the owner (December 2026), cropped to the card's frame; "
                                "photographer and licence to be recorded"),
    "services.events": Photo(
        "services-events.webp",
        "Guests step into a black Escalade at the curb on Broadway at night, beneath the Hamilton marquee at the "
        "Richard Rodgers Theatre",
        focus="50% 30%", source="Photograph supplied by the owner (December 2026), cropped to the card's frame; "
                                "photographer and licence to be recorded"),
    # The Cadillac Escalade (home page and every landing page): the cabin carousel's slides, in this order
    "cabin.1": Photo(
        "cabin-1.webp",
        "Sunlight through the Escalade’s panoramic roof falling on two black leather captain’s chairs",
        label="The Cabin", caption="Settle In.", thumb="cabin-1-thumb.webp", source=CABIN_DRAFT),
    "cabin.2": Photo(
        "cabin-2.webp",
        "A traveler using a laptop on their lap in an Escalade captain’s chair, viewed through the open rear door",
        label="Work", caption="Use the Time Between Meetings.", thumb="cabin-2-thumb.webp", source=CABIN_DRAFT),
    "cabin.3": Photo(
        "cabin-3.webp",
        "A passenger watching the waterfront at sunset from a rear captain’s chair",
        label="Unwind", caption="Take a Moment for Yourself.", thumb="cabin-3-thumb.webp", source=CABIN_DRAFT),
    "cabin.4": Photo(
        "cabin-4.webp",
        "A chilled bottle of VOSS water, a folded towel, and a pack of Sahale cashews, with an airport softly "
        "out of focus",
        label="Refresh", caption="Something Chilled After the Flight.", thumb="cabin-4-thumb.webp",
        source="Image supplied by the owner (December 2026), replacing the cabin draft's Refresh image; "
               "licence to be recorded"),
}


def slides(name: str) -> list[str]:
    """A carousel's slots in order: <name>.1, <name>.2, …"""
    return sorted((s for s in SLOTS if s.startswith(f"{name}.")), key=lambda s: int(s.split(".")[1]))


def hero_slides() -> list[str]:
    """The hero's slots in order: hero.1, hero.2, …"""
    return slides("hero")


def service_slot(code: str) -> str | None:
    """The photo slot of a data.SERVICES code, if it has one."""
    slot = f"services.{code}"
    return slot if slot in SLOTS else None


def img(slot: str, cls: str = "", *, priority: bool = False, hidden: bool = False) -> str:
    """The <img> for a slot: intrinsic size (no layout shift), alt text, focal point (--pos, used by the
    section's object-position) and lazy loading, unless it is the first thing on screen (`priority`). A
    carousel's slides after the first start `hidden`, and so are not fetched until shown (static/site.js)."""
    photo = SLOTS[slot]
    w, h = photo.size
    attrs = [f'class="{e(cls)}"'] if cls else []
    attrs += [f'src="{photo.src}"', f'width="{w}"', f'height="{h}"', f'alt="{e(photo.alt)}"']
    if photo.focus != CENTRE:
        attrs.append(f'style="--pos:{e(photo.focus)}"')
    attrs.append('fetchpriority="high"' if priority else 'loading="lazy" decoding="async"')
    if hidden:
        attrs.append("hidden")
    attrs.append(f'data-slot="{slot}"')
    return f"<img {' '.join(attrs)}>"


def thumb(slot: str) -> str:
    """A carousel slide's thumbnail: its small copy, sized and lazy; no alt text, as the button it sits in is
    named after the slide."""
    photo = SLOTS[slot]
    w, h = image_size(photo.thumb_path)
    src = f"/static/images/{photo.thumb}?v={_digest(photo.thumb_path)}"
    return (f'<img src="{src}" width="{w}" height="{h}" alt="" loading="lazy" decoding="async" '
            f'data-thumb="{slot}">')


@lru_cache(maxsize=None)
def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:10]


@lru_cache(maxsize=None)
def image_size(path: Path) -> tuple[int, int]:
    """(width, height) from the header of a JPEG, PNG or WebP file."""
    data = path.read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":                                   # extended: 24-bit canvas size minus one
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if chunk == b"VP8 ":                                   # lossy: 14-bit sizes after the start code
            return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF
        if chunk == b"VP8L":                                   # lossless: 14 bits each, minus one
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 <= len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker == 0xFF:                                 # fill byte
                i += 1
            elif marker == 0x01 or 0xD0 <= marker <= 0xD9:     # markers without a length
                i += 2
            elif 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):   # start of frame
                return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            else:
                i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    raise ValueError(f"{path.name}: not a JPEG, PNG or WebP file this reader understands")
