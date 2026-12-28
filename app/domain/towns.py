"""The town, ZIP code, borough or airport in what a rider types: how the address box works without Google.

    search(cat, "12 prospect ave, montclair", key)  ->  [{"code": "pt.…", "main": "12 Prospect Ave, Montclair, NJ",
                                                          "secondary": "Essex County", "sure": True,
                                                          "address": "12 Prospect Ave, Montclair, NJ"}]

A price needs where an address is, not its house number: the town stands for it (the ZIP code, when one is typed), as
on the Pricing page's fare map, whose towns have the same point here and so the same price. What is typed before the
town is kept as the address for the reservation. Google's address search (app/services/maps.py) takes over the moment a
key is set, and this list answers whenever Google can't.

Each suggestion carries the place to quote: a signed point code (domain/points.py), or the catalog's own place for an
airport, a borough, Philadelphia, the Hamptons or a county by name, which keep the prices the pages show. `sure` marks
the one place the text can mean; the box takes it without a tap when the rider moves on.

The towns, their centres and ZIP codes: app/domain/towns.tsv, written by tools/make_towns.py from GeoNames.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import geo, points
from .catalog import Catalog

FILE = Path(__file__).resolve().parent / "towns.tsv"
LIMIT = 5
NOTE_FROM = 6                     # letters typed before the box says what is missing
ADD_TOWN = "Add the town or ZIP code."
ELSEWHERE = f"Online we reserve trips in {points.WHERE}. For anywhere else, please contact us."

STATES = {"nj": "NJ", "new jersey": "NJ", "ny": "NY", "new york": "NY", "ct": "CT", "conn": "CT", "connecticut": "CT",
          "pa": "PA", "penn": "PA", "pennsylvania": "PA"}
COUNTRY = {"usa", "us", "united states", "united states of america"}
SHORT = {"mt": "mount", "st": "saint", "ft": "fort", "hts": "heights", "twp": "township", "n": "north", "s": "south",
         "e": "east", "w": "west", "intl": "international"}
# the last word of a street: a town may follow it without a comma ("12 Prospect Ave Mont…")
STREET = set("st street ave av avenue rd road dr drive ln lane blvd boulevard ct court pl place ter terrace way cir "
             "circle hwy highway pkwy parkway tpke turnpike pike plz plaza sq square trl trail path row broadway".split())
# words that belong to a town's name, not to a street, when they are all that comes before it ("South Hackensack")
PART_OF_NAME = set("north south east west upper lower old new the city town village borough township of near in".split())

# places the catalog prices as a whole, by the names people write
CITIES = {"manhattan": "manhattan", "new york": "manhattan", "new york city": "manhattan", "nyc": "manhattan",
          "midtown": "manhattan", "midtown manhattan": "manhattan", "brooklyn": "brooklyn", "queens": "queens",
          "bronx": "bronx", "the bronx": "bronx", "staten island": "staten", "philadelphia": "philadelphia",
          "philly": "philadelphia", "hamptons": "hamptons", "the hamptons": "hamptons"}
POSTAL = {"manhattan": "New York", "bronx": "Bronx", "staten": "Staten Island", "hamptons": "The Hamptons"}
BOROUGHS = {"New York": "manhattan", "Kings": "brooklyn", "Queens": "queens", "Bronx": "bronx", "Richmond": "staten"}
AIRPORTS = {     # code: (names that are the airport by themselves, names that are once "airport" follows)
    "ewr": (("ewr", "newark liberty"), ("newark",)),
    "jfk": (("jfk", "john f kennedy"), ("kennedy",)),
    "lga": (("lga", "laguardia", "la guardia"), ()),
    "teb": (("teb", "teterboro"), ()),
    "hpn": (("hpn",), ("westchester", "westchester county", "white plains")),
    "mmu": (("mmu",), ("morristown", "morristown municipal")),
    "phl": (("phl",), ("philadelphia",)),
}
AIRPORT_ZIPS = {"11430": "jfk", "11371": "lga", "07608": "teb"}


def _airport_names() -> dict[str, str]:
    out = {}
    for code, (alone, before) in AIRPORTS.items():
        for name in alone:
            out |= {f"{name}{more}": code for more in ("", " airport", " international", " international airport")}
        for name in before:
            out |= {f"{name}{more}": code for more in (" airport", " international", " international airport")}
    return out


AIRPORT_NAMES = _airport_names()


@dataclass(frozen=True)
class Town:
    name: str
    state: str
    county: str              # "Essex"; a borough of New York City by its county: "New York", "Kings", ...
    lat: float
    lon: float
    size: int                # its people; at least 50,000 for the fare map's towns (tools/make_towns.py)
    zips: tuple[str, ...] = ()


@dataclass(frozen=True)
class Found:
    """One place the text can mean: a town, or a place of the catalog (its code)."""
    street: str = ""         # what comes before it: "12 Prospect Ave", "The Plaza"; at an airport, the terminal
    town: Optional[Town] = None
    place: str = ""
    zip: str = ""
    full: bool = False       # its whole name (or its ZIP code) is typed, not only the beginning


@dataclass(frozen=True)
class Word:
    plain: str
    start: int
    end: int


# ------------------------------------------------------------------ words
def plain(text: str) -> str:
    """A name as it is compared: lower case, no punctuation, short forms written out (Mt. Kisco, Ft Lee)."""
    text = re.sub(r"[.'’`]", "", text.lower().replace("&", " and "))
    return " ".join(SHORT.get(w, w) for w in re.findall(r"[a-z0-9]+", text))


def _words(text: str) -> list[Word]:
    """The words of the text and where they stand in it. A hyphen joins an address number (41-17) and parts a name
    (Ho-Ho-Kus)."""
    out = []
    for m in re.finditer(r"\d[\w-]*|[^\s,;/()-]+", text):
        if plain(m.group()):
            out.append(Word(plain(m.group()), m.start(), m.end()))
    return out


def _phrase(words: list[Word]) -> str:
    return " ".join(w.plain for w in words)


def _ends_with(words: list[Word], names) -> int:
    """How many of the last words are one of `names`, taking the longest; 0 for none."""
    return next((n for n in (4, 3, 2, 1) if len(words) >= n and _phrase(words[-n:]) in names), 0)


def _tidy(street: str) -> str:
    """A capital for each word typed without one ("12 prospect ave"), small words aside."""
    small = "of the at and on in by".split()
    return " ".join(w if i and w in small else re.sub(r"^\W*[a-z]", lambda m: m.group().upper(), w)
                    for i, w in enumerate(street.split(" ")))


def _before(text: str, words: list[Word], name: int) -> Optional[str]:
    """What stands before the last `name` words, as a street: "" for nothing, None when it can't be one (a number
    alone: the words were the street's own name, as in "12 Prospect Park West")."""
    lead = words[:-name] if name else words
    if not lead or all(w.plain in PART_OF_NAME for w in lead):
        return ""
    end = words[-name].start if name else lead[-1].end
    street = text[lead[0].start:end].strip(" ,;-")
    return None if len(lead) == 1 and lead[0].plain[0].isdigit() else _tidy(street)


# ------------------------------------------------------------------ the list
@lru_cache(maxsize=1)
def _load() -> tuple[tuple[Town, ...], dict[str, tuple[Town, Optional[tuple[float, float]]]]]:
    """The towns, and each ZIP code's town and point (None where it has none of its own)."""
    listed, zips = [], {}
    for line in FILE.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        name, state, county, lat, lon, size, codes = line.split("\t")
        rows = [c.split() for c in codes.split(";") if c]
        town = Town(name, state, county, float(lat), float(lon), int(size), tuple(r[0] for r in rows))
        listed.append(town)
        zips.update({code: (town, (float(at[0]), float(at[1])) if at else None) for code, *at in rows})
    return tuple(listed), zips


def towns() -> tuple[Town, ...]:
    return _load()[0]


MIDTOWN = (40.7549, -73.9840)


def _likely(t: Town) -> float:
    """How likely riders mean this town rather than another: its size, less the further it is from Midtown."""
    return (t.size or 1000) / (1 + (geo.haversine_mi((t.lat, t.lon), MIDTOWN) / 30) ** 2)


@lru_cache(maxsize=1)
def _names() -> dict[str, tuple[Town, ...]]:
    """Towns by their plain name, the likeliest of a name first. New York, its boroughs and Philadelphia are CITIES:
    the list holds them for their ZIP codes."""
    out = defaultdict(list)
    for t in towns():
        if plain(t.name) not in CITIES:
            out[plain(t.name)].append(t)
    return {k: tuple(sorted(v, key=_likely, reverse=True)) for k, v in out.items()}


@lru_cache(maxsize=4096)
def _begin(phrase: str) -> tuple[Town, ...]:
    """Towns whose name begins with the phrase ("mont": Montclair), then those with a later word that does
    ("hampton": East Hampton)."""
    first = [t for name, same in _names().items() if name.startswith(phrase) for t in same]
    later = [t for name, same in _names().items() if f" {phrase}" in name and not name.startswith(phrase) for t in same]
    return tuple(sorted(first, key=_likely, reverse=True) + sorted(later, key=_likely, reverse=True))


# ------------------------------------------------------------------ reading the text
def _whole(cat: Catalog) -> dict[str, str]:
    """The catalog's places by the names people write: CITIES, and its counties ("bergen county")."""
    counties = {plain(re.split(r"[(,]", p.name)[0]): c for c, p in cat.places.items() if p.kind == "area"}
    return {name: code for name, code in counties.items() if name.endswith(" county")} | CITIES


def read(cat: Catalog, text: str) -> list[Found]:
    """What an address typed so far can mean, whole names before names being typed."""
    words, whole = _words(text), _whole(cat)
    n = _ends_with(words, COUNTRY)
    words = words[:-n] if n else words
    # a ZIP code (or ZIP+4) at the end; fewer digits after a place are one being typed
    code, last = "", text[words[-1].start:words[-1].end] if words else ""
    if re.fullmatch(r"\d{5}(-\d{0,4})?", last):
        code, words = last[:5], words[:-1]
    elif re.fullmatch(r"\d{1,4}", last) and any(_ends_with(words[:-1], known) for known in (STATES, whole, _names())):
        words = words[:-1]
    n = _ends_with(words, STATES)
    state, rest = (STATES[_phrase(words[-n:])], words[:-n]) if n else ("", words)

    if code in _load()[1]:
        return [_at_zip(text, code, state, rest)]
    if not words or code and not state:
        return []                                             # nothing yet, or a ZIP code we don't serve
    airports = _airports(text, rest or words, typing=not state)
    if any(f.full for f in airports):
        return airports
    found = _towns(cat, text, rest, state, whole)
    if state and not any(f.full for f in found):              # "350 5th Ave, New York": the city, not the state
        found = _towns(cat, text, words, "", whole) or found
    return sorted(airports + found, key=lambda f: not f.full)


def _airports(text: str, words: list[Word], *, typing: bool) -> list[Found]:
    """An airport by any of its names, with what follows it (its terminal) kept; while typing, the airports whose name
    begins so."""
    said = _phrase(words)
    whole = max((n for n in AIRPORT_NAMES if said == n or said.startswith(f"{n} ")), key=len, default="")
    if whole:
        after = words[len(whole.split()):]
        if after and (after[0].plain in STREET or after[0].plain == "saint"):
            return []                                         # JFK Blvd
        return [Found(_tidy(text[after[0].start:after[-1].end]) if after else "", place=AIRPORT_NAMES[whole], full=True)]
    codes = dict.fromkeys(c for n, c in AIRPORT_NAMES.items() if typing and len(said) >= 2 and n.startswith(said))
    return [Found(place=c) for c in codes]


def _towns(cat: Catalog, text: str, words: list[Word], state: str, whole: dict[str, str]) -> list[Found]:
    """The towns, or the place of the catalog, the words end with: a whole name, else a name being typed."""
    def here(found):
        return [t for t in found if state in ("", t.state)]

    def places(name, street):
        """Those of the catalog whose name begins so; a street in a county needs its town."""
        codes = dict.fromkeys(c for full, c in whole.items() if full.startswith(name) and (full in CITIES or not street))
        return [Found(street, place=c) for c in codes if state in ("", cat.places[c].state)]

    for n in (4, 3, 2, 1):
        if len(words) < n:
            continue
        name, street = _phrase(words[-n:]), _before(text, words, n)
        if street is None:
            continue
        if name in whole and state in ("", cat.places[whole[name]].state) and (name in CITIES or not street):
            inner = _in_borough(text, words[:-n], whole[name])      # "Park Slope, Brooklyn"
            return [inner or Found(street, place=whole[name], full=True)]
        same = here(_names().get(name, ()))
        if same:
            others = [] if street or state else places(name, "") + [Found(town=t) for t in _begin(name) if t not in same]
            return [Found(street, t, full=True) for t in same] + others

    # a name being typed: the whole text ("short h"), or what follows a comma or a street ("12 Prospect Ave mont")
    for n in (3, 2, 1):
        lead = text[:words[-n].start].rstrip() if len(words) > n else ""
        if len(words) < n or lead and lead[-1] not in ",;" and lead.split()[-1].lower().strip(".") not in STREET:
            continue
        name, street = _phrase(words[-n:]), _before(text, words, n)
        if len(name) < (3 if lead else 2) or street is None or lead and words[-1].plain in STREET:
            continue
        found = places(name, street) + [Found(street, t) for t in here(_begin(name))]
        if found:
            return found
    return []


def _in_borough(text: str, words: list[Word], borough: str) -> Optional[Found]:
    """The neighbourhood named before its borough."""
    for n in (3, 2, 1):
        for t in _names().get(_phrase(words[-n:]), ()) if len(words) >= n else ():
            street = _before(text, words, n)
            if BOROUGHS.get(t.county) == borough and street is not None:
                return Found(street, t, full=True)
    return None


def _at_zip(text: str, code: str, state: str, words: list[Word]) -> Found:
    """The ZIP code's point, under the town's name as it was typed (Upper Montclair, NJ 07043)."""
    town, at = _load()[1][code]
    if code in AIRPORT_ZIPS:
        return Found(_before(text, words, 0) or "", place=AIRPORT_ZIPS[code], zip=code, full=True)
    named, n = town, _ends_with(words, CITIES)
    for k in (4, 3, 2, 1):
        same = [t for t in _names().get(_phrase(words[-k:]), ()) if len(words) >= k and t.state in (state, town.state)]
        if same:
            near = min(same, key=lambda t: geo.haversine_mi((t.lat, t.lon), (town.lat, town.lon)))
            named, n = near if near.county == town.county else town, k
            break
    borough = BOROUGHS.get(town.county) if at is None and town.state == "NY" else None
    lat, lon = at or (town.lat, town.lon)
    return Found(_before(text, words, n) or "", replace(town, name=named.name, lat=lat, lon=lon), place=borough or "",
                 zip=code, full=True)


# ------------------------------------------------------------------ places to quote
def _suggestion(cat: Catalog, f: Found, key: bytes) -> tuple[str, str, str, str]:
    """(code, main, secondary, address) for one place."""
    if f.place and not f.town:
        p = cat.places[f.place]
        if p.is_airport:
            address = f"{p.name}, {f.street}" if f.street else ""
            return p.code, p.name, f.street, address
        if not f.street:
            return p.code, p.name, "New York, NY" if p.code == "manhattan" else "", ""
        address = f"{f.street}, {POSTAL.get(p.code, p.short)}, {p.state}"
        return p.code, address, p.short if p.code in POSTAL else "", address
    t = f.town
    county = points.county_code(cat, t.state, f"{t.county} County", t.lat, t.lon)
    name = f"{t.name}, {t.state}"
    code = f.place or points.encode(lat=t.lat, lon=t.lon, state=t.state, county=county, label=name, key=key)
    main = (f"{f.street}, " if f.street else "") + name + (f" {f.zip}" if f.zip else "")
    home = cat.places.get(county)
    return code, main, home.short if home and home.nyc else f"{t.county} County", main if f.street else ""


def search(cat: Catalog, text: str, key: bytes, limit: int = LIMIT) -> list[dict]:
    """Up to `limit` places for what the rider has typed, ready for the address box and the quote:
    {"code", "main", "secondary", "address", "sure"} (address: only when a street, or a terminal, was typed)."""
    found = read(cat, " ".join(text.split()))
    sure = sum(f.full for f in found) == 1 and not any(f.place == "ewr" and not f.full for f in found)
    out = {}                                                  # (Newark is a city and an airport: the rider chooses)
    for f in found:
        code, main, secondary, address = _suggestion(cat, f, key)
        out.setdefault((code, main), {"code": code, "main": main[:120], "secondary": secondary[:120],
                                      "address": address[:200], "sure": sure and f.full})
        if len(out) >= limit:
            break
    return list(out.values())


def hint(text: str) -> str:
    """What to tell a rider whose text matches nothing yet: what to add, or that we don't go there."""
    text = " ".join(text.split())
    code = re.search(r"\b(\d{5})(-\d{4})?$", text)
    state = re.search(r",\s*([A-Za-z]{2})(\s+\d{5}(-\d{4})?)?$", text)
    if code and code.group(1) not in _load()[1] or state and state.group(1).upper() in OTHER_STATES:
        return ELSEWHERE
    return ADD_TOWN if len(text) >= NOTE_FROM else ""


OTHER_STATES = set("AL AK AZ AR CA CO DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NM NC ND OH "
                   "OK OR RI SC SD TN TX UT VT VA WA WV WI WY".split())


def find(cat: Catalog, name: str, state: str, key: bytes) -> Optional[dict]:
    """One town by its name and state, as the fare map names it: {"code", "label"}, or None."""
    town = next((t for t in _names().get(plain(name), ()) if t.state == state), None)
    if town is None:
        return None
    code, label, _, _ = _suggestion(cat, Found(town=town), key)
    return {"code": code, "label": label}
