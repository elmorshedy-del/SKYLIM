"""The town, ZIP code, borough or airport in what a rider types: how the address box works without Google.

    search(cat, "12 prospect ave, montclair", key)
        ->  {"suggestions": [{"code": "pt.…", "main": "12 Prospect Ave, Montclair, NJ", "secondary": "Essex County",
                              "address": "12 Prospect Ave, Montclair, NJ", "sure": True}], "note": ""}

A price needs where an address is, not its house number: the town stands for it (the ZIP code, when one is typed), as
on the Pricing page's fare map, whose towns have the same point here and so the same price. What is typed with the
town is kept as the address for the reservation. Google's address search takes over the moment a key is set
(app/services/maps.py), and this list answers whenever Google can't.

Each suggestion carries the place to quote: a signed point code (domain/points.py), or the catalog's own place for an
airport, a borough or Philadelphia, which keep the prices the pages show. A county, Long Island or the Hamptons is too
wide to price: its towns are offered instead. `sure` marks the one the text means; the box takes it without a tap when
the rider moves on.

The towns, their centres and ZIP codes: app/domain/towns.tsv, written by tools/make_towns.py.
"""
from __future__ import annotations

import difflib
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Optional

from . import geo, points
from .catalog import Catalog

FILE = Path(__file__).resolve().parent / "towns.tsv"
LIMIT = 5                         # suggestions shown
CLOSE_FROM, CLOSE = 5, 0.84       # letters before a misspelled name is guessed, and how alike the two must be
MUCH_LIKELIER = 10                # "Greenwich" is Connecticut's, not New Jersey's hamlet, without asking
AREA_FROM = 4                     # letters typed before a region is offered by its towns ("hamp")
LARGE = 30_000                    # a town of this size is meant before the county of the same name ("Union")
ADD_TOWN = "Add the town or ZIP code."
FAR_AWAY = "That is outside the area we reserve online. Please contact us to arrange it."

STATES = {"nj": "NJ", "new jersey": "NJ", "ny": "NY", "new york": "NY", "ct": "CT", "conn": "CT", "connecticut": "CT",
          "pa": "PA", "penn": "PA", "pennsylvania": "PA"}
OTHER_STATES = set("AL AK AZ AR CA CO DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NM NC ND OH "
                   "OK OR RI SC SD TN TX UT VT VA WA WV WI WY".split())
# well-known places outside the area, which a rider may type without the state (or with one of ours: "Albany, NY")
FAR = {"albany", "buffalo", "rochester", "syracuse", "ithaca", "binghamton", "utica", "schenectady", "troy", "elmira",
       "plattsburgh", "oneonta", "cooperstown", "saratoga springs", "glens falls", "lake placid", "lake george",
       "niagara falls", "allentown", "scranton", "wilkes barre", "harrisburg", "hershey", "lancaster", "pittsburgh",
       "poconos", "boston", "cambridge", "nantucket", "marthas vineyard", "cape cod", "providence", "newport ri",
       "baltimore", "washington dc", "wilmington", "miami", "los angeles", "chicago"}
COUNTRY = {"usa", "us", "united states", "united states of america"}
KINDS = ("township", "borough", "village", "town", "city")      # what may follow a town's name ("Montclair Township")
SHORT = {"mt": "mount", "st": "saint", "ft": "fort", "hts": "heights", "twp": "township", "boro": "borough",
         "n": "north", "s": "south", "e": "east", "w": "west", "intl": "international"}
# the last word of a street: a town may follow it without a comma ("12 Prospect Ave Mont…")
STREET = set("st street saint ave av avenue rd road dr drive ln lane blvd boulevard ct court pl place ter terrace way "
             "cir circle hwy highway pkwy parkway tpke turnpike pike plz plaza sq square trl trail path row "
             "broadway".split())
# words that belong to a town's name, not to a street, when they are all that comes before it ("Town of Greenwich")
PART_OF_NAME = {*KINDS, *"north south east west upper lower old new the of near in".split()}

# places the catalog prices as a whole, by the names people write
CITIES = {"manhattan": "manhattan", "new york": "manhattan", "new york city": "manhattan", "nyc": "manhattan",
          "ny": "manhattan", "midtown": "manhattan", "midtown manhattan": "manhattan", "brooklyn": "brooklyn",
          "queens": "queens", "bronx": "bronx", "the bronx": "bronx", "staten island": "staten",
          "philadelphia": "philadelphia", "philly": "philadelphia"}
POSTAL = {"manhattan": "New York", "bronx": "Bronx", "staten": "Staten Island"}
# regions by the names people write, and the catalog's areas in them; the counties add their own names (_areas)
REGIONS = {**dict.fromkeys(("hamptons", "the hamptons", "hampton", "east end"), ("hamptons",)),
           "long island": ("nassau", "suffolk"), "hudson valley": ("orange-ny", "dutchess", "ulster")}
BOROUGHS = {"New York": "manhattan", "Kings": "brooklyn", "Queens": "queens", "Bronx": "bronx", "Richmond": "staten"}
ALSO = {"ues": "upper east side", "uws": "upper west side", "fidi": "financial district", "lic": "long island city"}
AIRPORTS = {     # code: (names that are the airport by themselves, names that are once "airport" follows)
    "ewr": (("ewr", "newark liberty"), ("newark",)),
    "jfk": (("jfk", "john f kennedy"), ("kennedy",)),
    "lga": (("lga", "laguardia", "la guardia"), ()),
    "teb": (("teb", "teterboro"), ()),
    "hpn": (("hpn",), ("westchester", "westchester county", "white plains")),
    "mmu": (("mmu",), ("morristown", "morristown municipal")),
    "phl": (("phl",), ("philadelphia",)),
}
AIRPORT_NAMES = {f"{name}{more}": code for code, (alone, before) in AIRPORTS.items()
                 for names, endings in ((alone, ("", " airport", " international", " international airport")),
                                        (before, (" airport", " international", " international airport")))
                 for name in names for more in endings}
AIRPORT_ZIPS = {"11430": "jfk", "11371": "lga", "07608": "teb"}


@dataclass(frozen=True)
class Town:
    name: str                # a landmark carries its town: "MetLife Stadium, East Rutherford"
    state: str
    county: str              # "Essex"; a borough of New York City by its county: "New York", "Kings", ...
    lat: float
    lon: float
    size: int                # its people, or more for the fare map's towns (tools/make_towns.py)


@dataclass(frozen=True)
class Found:
    """One place the text can mean: a town, or a place of the catalog (its code)."""
    street: str = ""         # what is typed with it: "12 Prospect Ave", "The Plaza"; at an airport, the terminal
    town: Optional[Town] = None
    place: str = ""
    zip: str = ""
    full: bool = False       # its whole name (or its ZIP code) is typed, not only the beginning
    of_area: bool = False    # one of the towns of the county or region typed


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
    found = (Word(plain(m.group()), m.start(), m.end()) for m in re.finditer(r"\d[\w-]*|[^\s,;/()-]+", text))
    return [w for w in found if w.plain]


def _phrase(words: list[Word]) -> str:
    return " ".join(w.plain for w in words)


def _ends_with(words: list[Word], names) -> int:
    """How many of the last words are one of `names`, taking the longest; 0 for none."""
    return next((n for n in (4, 3, 2, 1) if len(words) >= n and _phrase(words[-n:]) in names), 0)


def _part(text: str, words: list[Word]) -> str:
    """These words as they were typed, with a capital for each word that lacks one."""
    small = "of the at and on in by".split()
    typed = text[words[0].start:words[-1].end] if words else ""
    return " ".join(w if i and w in small else re.sub(r"^\W*[a-z]", lambda m: m.group().upper(), w)
                    for i, w in enumerate(typed.split(" ")))


def _street(text: str, words: list[Word], name: int) -> Optional[str]:
    """What stands before the last `name` words, as a street ("The Mall at Short Hills" stays whole): "" for nothing,
    None when it can't be one (a number alone: the words were the street's own name, "12 Prospect Park West")."""
    lead = words[:-name] if name else words
    if all(w.plain in PART_OF_NAME for w in lead):
        return ""
    if len(lead) == 1 and lead[0].plain[0].isdigit():
        return None
    return _part(text, words if lead[-1].plain in ("at", "of", "the") else lead)


# ------------------------------------------------------------------ the list
@lru_cache(maxsize=1)
def _load() -> tuple[tuple[Town, ...], dict[str, tuple[Town, Optional[tuple[float, float]]]]]:
    """The towns, and each ZIP code's town and point (None where it has none of its own)."""
    listed, zips = [], {}
    for line in FILE.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, state, county, lat, lon, size, codes = line.split("\t")
            listed.append(Town(name, state, county, float(lat), float(lon), int(size)))
            for code, *at in (c.split() for c in codes.split(";") if c):
                zips[code] = listed[-1], (float(at[0]), float(at[1])) if at else None
    return tuple(listed), zips


def towns() -> tuple[Town, ...]:
    return _load()[0]


MIDTOWN = (40.7549, -73.9840)


def _likely(t: Town) -> float:
    """How likely riders mean this town rather than another: its size, less the further it is from Midtown."""
    return (t.size or 1000) / (1 + (geo.haversine_mi((t.lat, t.lon), MIDTOWN) / 30) ** 2)


@lru_cache(maxsize=1)
def _names() -> dict[str, tuple[Town, ...]]:
    """Towns by their plain name, the likeliest of a name first; a landmark without its town, a township without the
    word. New York, its boroughs and Philadelphia are CITIES: the list holds them for their ZIP codes."""
    out = defaultdict(list)
    for t in towns():
        name = plain(t.name.split(",")[0])
        for n in {name, name.removesuffix(" township")} - set(CITIES):
            out[n].append(t)
    return {k: tuple(sorted(v, key=_likely, reverse=True)) for k, v in out.items()}


def _named(name: str) -> tuple[Town, ...]:
    """The towns of this name, with or without the kind of town ("Montclair Township")."""
    first, _, last = ALSO.get(name, name).rpartition(" ")
    return _names().get(ALSO.get(name, name), ()) or (_names().get(first, ()) if last in KINDS else ())


@lru_cache(maxsize=4096)
def _begin(phrase: str) -> tuple[Town, ...]:
    """Towns whose name begins with the phrase ("mont": Montclair), then those with a later word that does
    ("hampton": East Hampton)."""
    def ranked(names):
        return sorted(dict.fromkeys(t for n in names for t in _names()[n]), key=_likely, reverse=True)
    first = ranked(n for n in _names() if n.startswith(phrase))
    return tuple(dict.fromkeys([*first, *ranked(n for n in _names() if f" {phrase}" in n)]))


@lru_cache(maxsize=1024)
def _close(phrase: str) -> tuple[Town, ...]:
    """Towns spelled nearly so ("greenwhich")."""
    if len(phrase) < CLOSE_FROM:
        return ()
    return tuple(t for n in difflib.get_close_matches(phrase, _names(), n=3, cutoff=CLOSE) for t in _names()[n])


# ------------------------------------------------------------------ reading the text
def _areas(cat: Catalog) -> dict[str, tuple[Town, ...]]:
    """The towns to offer for a county or a region typed by name ("bergen county", "bergen", "the hamptons"): those the
    catalog lists for it (data.PLACES "towns")."""
    def town(name: str, area) -> list[Town]:
        same = [t for t in _named(plain(name)) if t.state == area.state]
        return [min(same, key=lambda t: geo.haversine_mi((t.lat, t.lon), area.point))] if same else []

    return {name: tuple(t for c in codes for listed in cat.places[c].towns for t in town(listed, cat.places[c]))
            for name, codes in {**_counties(cat), **REGIONS}.items()}


def _counties(cat: Catalog) -> dict[str, tuple[str]]:
    names = {plain(re.split(r"[(,]", p.name)[0]): (c,) for c, p in cat.places.items() if p.kind == "area"}
    return {n: c for name, c in names.items() if name.endswith(" county") for n in (name, name.removesuffix(" county"))}


def read(cat: Catalog, text: str) -> list[Found]:
    """What an address typed so far can mean, the whole names in it before names being typed."""
    words, areas = _words(text), _areas(cat)
    words = words[:-n] if (n := _ends_with(words, COUNTRY)) else words
    # a ZIP code (or ZIP+4) at the end; fewer digits after a place are one being typed
    code, last = "", text[words[-1].start:words[-1].end] if words else ""
    if re.fullmatch(r"\d{5}(-\d{0,4})?", last):
        code, words = last[:5], words[:-1]
    elif re.fullmatch(r"\d{1,4}", last) and any(_ends_with(words[:-1], known) for known in (STATES, CITIES, _names())):
        words = words[:-1]
    n = _ends_with(words, STATES)
    state, rest = (STATES[_phrase(words[-n:])], words[:-n]) if n else ("", words)

    if code in _load()[1]:
        return [_at_zip(text, code, state, rest)]
    if not words or code and not state or _ends_with(rest, FAR):
        return []                                             # nothing yet, or somewhere we don't go
    airport = _airport(text, rest)
    if airport:
        return [airport]
    ends = _ends(cat, text, rest, state, areas)
    if ends is None:
        return []
    if state == "NY" and not ends:                            # "350 5th Ave, New York": the city, not the state
        ends = [replace(f, full=any(w.plain[0].isdigit() for w in rest) or not rest)
                for f in _ends(cat, text, words, "", areas) or ()]
    begun = _typing(cat, text, rest, state, areas, whole_text=bool(ends))
    if ends and ends[0].street:                               # "cape liberty": the cruise port, or a street in Liberty
        return begun + ends
    return ends + [f for f in begun if replace(f, full=True) not in ends] or _guess(text, rest, state)


def _airport(text: str, words: list[Word]) -> Optional[Found]:
    """An airport by any of its names, first or last in the text, with what else is typed (its terminal)."""
    for n in range(min(4, len(words)), 0, -1):
        for name, rest in ((words[:n], words[n:]), (words[-n:], words[:-n])):
            place = AIRPORT_NAMES.get(_phrase(name))
            street = bool(rest) and (rest[0].plain in STREET or rest[0].plain[0].isdigit())     # JFK Blvd, 12 Elm St
            if place and not street:
                return Found(_part(text, rest), place=place, full=True)
    return None


def _ends(cat: Catalog, text: str, words: list[Word], state: str,
          areas: dict[str, tuple[Town, ...]]) -> Optional[list[Found]]:
    """The towns, or the place of the catalog, whose whole name the words end with. For a county or a region, its towns
    to choose from; None for a street in one ("12 Main St, Bergen County"), which doesn't say where."""
    for n in (5, 4, 3, 2, 1):
        name, street = _phrase(words[-n:]), _street(text, words, n) if len(words) >= n else None
        if street is None:
            continue
        code = CITIES.get(name)
        if code and state in ("", cat.places[code].state):
            return [_in_borough(text, words[:-n], code) or Found(street, place=code, full=True)]
        same = [Found(street, t, full=True) for t in _named(name) if state in ("", t.state)]
        within = [Found(town=t, of_area=True) for t in areas.get(name, ()) if state in ("", t.state)]
        if within and not state and not any(f.town.size >= LARGE for f in same):    # "Essex": the county, or in CT
            same = [replace(f, full=False) for f in same]
        if within and not street:
            return within + same if name in REGIONS else same + within
        if same or within:
            return same or None
    return []


def _in_borough(text: str, words: list[Word], borough: str) -> Optional[Found]:
    """The neighbourhood named before its borough: "Park Slope, Brooklyn"."""
    for n in range(min(3, len(words)), 0, -1):
        street = _street(text, words, n)
        for t in _named(_phrase(words[-n:])):
            if BOROUGHS.get(t.county) == borough and street is not None:
                return Found(street, t, full=True)
    return None


def _typing(cat: Catalog, text: str, words: list[Word], state: str, areas: dict[str, tuple[Town, ...]], *,
            whole_text: bool) -> list[Found]:
    """Names being typed: the whole text ("short h"), else what follows a comma or a street ("12 Prospect Ave mont").
    Airports first, then cities and towns; for a county or a region its towns ("bergen c", "hampt")."""
    for name, street in _tails(text, words):
        if whole_text and street:
            break
        begun = {code: None for n, code in AIRPORT_NAMES.items() if n.startswith(name) and not street and not state}
        cities = {code: None for n, code in CITIES.items() if n.startswith(name)}
        found = ([Found(place=c) for c in begun]
                 + [Found(street, place=c) for c in cities if state in ("", cat.places[c].state)]
                 + [Found(street, t) for t in _begin(name) if state in ("", t.state)])
        area = next((n for n in areas if n.startswith(name) and (n in REGIONS or not found)), None)
        if area and len(name) >= AREA_FROM and not street:
            found = [Found(town=t, of_area=True) for t in areas[area] if state in ("", t.state)] + found
        if found:
            return found
    return []


def _tails(text: str, words: list[Word]) -> Iterator[tuple[str, str]]:
    """The last words that can be a name on their own, and the street before them: all of the text first, then what
    follows a comma or a street."""
    for n in range(len(words), 0, -1):
        lead, name, street = words[:-n], _phrase(words[-n:]), _street(text, words, n)
        if lead and (words[-1].plain in STREET or not (
                lead[-1].plain in STREET or text[lead[-1].end:words[-n].start].strip())):
            continue
        if street is not None and len(name) >= (3 if lead else 2):
            yield name, street


def _guess(text: str, words: list[Word], state: str) -> list[Found]:
    """For a text that matches nothing: a town spelled nearly so, or a place named after its town ("Princeton
    University"). To choose from, never taken by itself."""
    for name, street in _tails(text, words):
        near = [Found(street, t) for t in _close(name) if state in ("", t.state)] if name[0].isalpha() else []
        if near:
            return near
    if not words or words[0].plain[0].isdigit() or words[-1].plain in STREET:
        return []
    for n in range(min(4, len(words) - 1), 0, -1):
        named = [Found(_part(text, words), t) for t in _named(_phrase(words[:n])) if state in ("", t.state)]
        if named:
            return named
    return []


def _at_zip(text: str, code: str, state: str, words: list[Word]) -> Found:
    """The ZIP code's point, under the town's name as it was typed (Upper Montclair, NJ 07043)."""
    town, at = _load()[1][code]
    if code in AIRPORT_ZIPS:
        return Found(_street(text, words, 0) or "", place=AIRPORT_ZIPS[code], zip=code, full=True)
    name, n = town.name, _ends_with(words, CITIES)
    for k in range(min(4, len(words)), 0, -1):
        same = [t for t in _named(_phrase(words[-k:])) if (t.state, t.county) == (town.state, town.county)]
        if same:
            name, n = same[0].name, k
            break
    lat, lon = at or (town.lat, town.lon)
    return Found(_street(text, words, n) or "", replace(town, name=name, lat=lat, lon=lon),
                 place="" if at or town.state != "NY" else BOROUGHS.get(town.county, ""), zip=code, full=True)


# ------------------------------------------------------------------ places to quote
def _suggestion(cat: Catalog, f: Found, key: bytes) -> tuple[str, str, str, str]:
    """(code, main, secondary, address) for one place. The address is for the reservation: "" while only a town is
    typed."""
    if f.town:
        t = f.town
        county, name = points.county_code(cat, t.state, f"{t.county} County", t.lat, t.lon), f"{t.name}, {t.state}"
        code = f.place or points.encode(lat=t.lat, lon=t.lon, state=t.state, county=county, label=name, key=key)
        main = (f"{f.street}, " if f.street else "") + name + (f" {f.zip}" if f.zip else "")
        home = cat.places.get(county)
        return (code, main, home.short if home and home.nyc else f"{t.county} County",
                main if f.street or "," in t.name else "")
    p = cat.places[f.place]
    if p.is_airport:       # at a private one, the terminal (FBO) is asked for with the reservation
        name = p.name if p.kind == "airport" else ""
        return p.code, p.name, f.street or "Airport", f"{p.name}, {f.street}" if f.street else name
    if not f.street:
        return p.code, p.name, "New York, NY" if p.code == "manhattan" else "", ""
    address = f"{f.street}, {POSTAL.get(p.code, p.short)}, {p.state}"
    return p.code, address, p.short if p.code in POSTAL else "", address


def search(cat: Catalog, text: str, key: bytes) -> dict:
    """The places a rider can mean by what is typed so far, ready for the address box and the quote (at most LIMIT), and
    what to say when none is meant: {"suggestions": [{"code", "main", "secondary", "address", "sure"}], "note"}."""
    text = " ".join(text.split())
    found = read(cat, text)
    full = [f for f in found if f.full]
    sure = bool(full) and found[0].full and (
        len(full) == 1 or _likely(full[0].town) >= MUCH_LIKELIER * _likely(full[1].town))
    sure = sure and not any(f.place == "ewr" and not f.full for f in found)      # Newark, a city and an airport: ask
    out = {}
    for i, f in enumerate(found):
        code, main, secondary, address = _suggestion(cat, f, key)
        out.setdefault((code, main), {"code": code, "main": main[:120], "secondary": secondary[:120],
                                      "address": address[:200], "sure": sure and i == 0})
    which = not full and (not found or any(f.of_area for f in found))            # no match, or only a county's towns
    return {"suggestions": list(out.values())[:LIMIT], "note": _missing(text) if which else ""}


def _missing(text: str) -> str:
    """What to tell a rider whose text matches nothing yet: the town is missing, or we don't go there."""
    end = re.search(r"(?:,\s*([A-Z]{2}))?\s*(?:\b(\d{5})(?:-\d{4})?)?$", text)       # "Boston, MA", a ZIP code
    words = _words(text)
    words = words[:-n] if (n := _ends_with(words, STATES)) else words
    if end.group(2) or end.group(1) in OTHER_STATES | {"PA"} or _ends_with(words, FAR):
        return FAR_AWAY
    return ADD_TOWN


def find(cat: Catalog, name: str, state: str, key: bytes) -> Optional[dict]:
    """One town by its name and state, as the fare map names it: {"code", "label"}, or None."""
    town = next((t for t in _names().get(plain(name), ()) if t.state == state), None)
    if town is None:
        return None
    code, label, _, _ = _suggestion(cat, Found(town=town), key)
    return {"code": code, "label": label}


def stand_in(cat: Catalog, code: str, key: bytes) -> str:
    """What a stored trip keeps of an address Google found once its point must go (points.KEEP): this list's point of
    the town it is in, else the middle of its county, under the same name."""
    f = points.fields(code)
    town = find(cat, f["label"].rpartition(",")[0], f["state"], key)
    if town:
        return town["code"]
    county = f["county"] if f["county"] in cat.places else points.county_code(cat, f["state"], "", f["lat"], f["lon"])
    home = cat.places[county]
    return points.encode(lat=home.lat, lon=home.lon, state=f["state"], county=county, label=f["label"], key=key)
