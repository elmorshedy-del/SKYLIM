"""The site's photographs, each in a named slot: the place on the page where it appears.

A slot's file lives in static/images/ and is named after the slot ("services.airport" -> services-airport.webp),
so a photograph can be found from the page (every <img> carries data-slot) and the page from the file.

To replace a photograph, overwrite its file (or add one in another format and change `file`), then update its
alt text and focal point here. Width and height are read from the file, and its URL changes with its content,
so browsers never show the old one. To add a photograph, add a slot here and show it from the section it
belongs to with img(slot). A service shows a photo card when it has a services.<code> slot; the others are
listed in text. The hero takes its slides in order: hero.1, hero.2, …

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


@dataclass(frozen=True)
class Photo:
    file: str                 # in static/images/, named after its slot
    alt: str                  # what it shows, for screen readers and search engines
    focus: str = CENTRE       # the point kept in view when a frame crops it, as a CSS position
    caption: str = ""         # a short line set over the photograph, where its section shows one
    source: str = ""          # provenance: photographer and licence, or how it was made

    @property
    def path(self) -> Path:
        return DIR / self.file

    @property
    def size(self) -> tuple[int, int]:
        return image_size(self.path)

    @property
    def src(self) -> str:
        return f"/static/images/{self.file}?v={_digest(self.path)}"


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
    # The Cadillac Escalade (home page and every landing page)
    "cabin": Photo(
        "cabin.jpg",
        "Black leather captain's chairs under the panoramic roof of a Cadillac Escalade",
        focus="50% 56%", source=DRAFT),
}


def hero_slides() -> list[str]:
    """The hero's slots in order: hero.1, hero.2, …"""
    return sorted((s for s in SLOTS if s.startswith("hero.")), key=lambda s: int(s.split(".")[1]))


def service_slot(code: str) -> str | None:
    """The photo slot of a data.SERVICES code, if it has one."""
    slot = f"services.{code}"
    return slot if slot in SLOTS else None


def img(slot: str, cls: str = "", *, priority: bool = False) -> str:
    """The <img> for a slot: intrinsic size (no layout shift), alt text, focal point (--pos, used by the
    section's object-position) and lazy loading, unless it is the first thing on screen (`priority`)."""
    photo = SLOTS[slot]
    w, h = photo.size
    attrs = [f'class="{e(cls)}"'] if cls else []
    attrs += [f'src="{photo.src}"', f'width="{w}"', f'height="{h}"', f'alt="{e(photo.alt)}"']
    if photo.focus != CENTRE:
        attrs.append(f'style="--pos:{e(photo.focus)}"')
    attrs.append('fetchpriority="high"' if priority else 'loading="lazy" decoding="async"')
    attrs.append(f'data-slot="{slot}"')
    return f"<img {' '.join(attrs)}>"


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
