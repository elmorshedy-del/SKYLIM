"""The Pricing page's fare map: "From Your Town, All-In."

New Jersey, New York and Connecticut, each with its main towns pinned. Choose a state (the map zooms to it), where to —
Newark, JFK or Midtown — and how many are riding, and every pin shows the all-in fare from that town for that party; a
tap opens a card with both parties' fares that pre-fills the reservation. Below the map, the same towns A to Z, a column
for each party (on phones the map keeps the bigger towns, the list has them all), and what the two fares are.

Prices are the site's own, worked out at build time by the function every page and every quote uses
(marketing/prices.py, which asks app.domain.pricing.journey_fare: the formula on the town's centre, with the launch
offer): no price is typed in, and a price changed in data.PRICING changes here at the next deploy. The parties are
prices.parties(): with the Solo & Couples Rate switched off there is one, and the choice and its column go. A journey the site
doesn't book online — a route the licences switched on in data.OPERATIONS["authority"] don't cover (from New Jersey, New
York's suburbs or Connecticut to Newark, while those are off), or one quoted personally because it is so long — shows
"On request" and its card opens Contact us. The launch offer is explained once on the page, in the Pricing page's lede
(sections.fares_note); the map strikes regular prices through as the rest of the page does.

Built into the page: the section (section()), its styles (static/fare-map.css, inlined), its data (a JSON script) and
its script (static/fare-map.js). The outlines come from marketing/fare_map_geo.json (tools/make_fare_map_geo.py).
To take the map off the page, remove fare_map.section() from landing._pricing.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from html import escape as e
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

K = 500 / math.radians(1)          # one degree of longitude = 500 map units


def xy(lon: float, lat: float) -> tuple[float, float]:
    """The map's one Mercator projection (also used by tools/make_fare_map_geo.py for the outlines)."""
    return math.radians(lon) * K, -math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * K


# ------------------------------------------------------------------ the towns
# (name, lat, lon, the catalog area it is priced and booked from, the side its label prefers r/l/t/b, its weight)
# weight: "key" — labelled first and the last to give way where towns crowd (the towns most asked about);
#         "main" — labelled where it fits;
#         "desk" — a main town on a computer's map; on a phone's (a third the size) it would sit on a neighbour that
#                  stands for it, so it is left to the list there;
#         "minor" — an open dot, its fare on hover, left off the map on phones.
# Every town is in the list beside the map. The positions are the towns' real centres, and each label sits beside its
# own dot (static/fare-map.js), so the map reads true.
TOWNS = {
    "NJ": [
        ("Newton", 41.0582, -74.7527, "sussex", "l", "minor"),
        ("Ridgewood", 40.9793, -74.1165, "bergen", "l", "main"),
        ("Montclair", 40.8259, -74.2090, "essex", "t", "desk"),
        ("Morristown", 40.7968, -74.4815, "morris", "l", "main"),
        ("Summit", 40.7168, -74.3576, "union", "b", "key"),           # the Summit, Short Hills, Livingston corridor
        ("Bridgewater", 40.5940, -74.6049, "somerset", "l", "minor"),
        ("Flemington", 40.5123, -74.8593, "hunterdon", "l", "main"),
        ("New Brunswick", 40.4862, -74.4518, "middlesex", "r", "main"),
        ("Princeton", 40.3573, -74.6672, "mercer", "r", "key"),
        ("Trenton", 40.2206, -74.7597, "mercer", "l", "minor"),
        ("Red Bank", 40.3471, -74.0643, "monmouth", "l", "main"),
        ("Toms River", 39.9537, -74.1979, "ocean", "l", "main"),
        ("Cherry Hill", 39.9348, -75.0307, "camden", "r", "main"),
        ("Atlantic City", 39.3643, -74.4229, "atlantic", "r", "main"),
        ("Cape May", 38.9351, -74.9060, "cape-may", "r", "main"),
    ],
    "NY": [
        ("Kingston", 41.9270, -73.9974, "ulster", "r", "main"),
        ("Poughkeepsie", 41.7004, -73.9210, "dutchess", "r", "main"),
        ("Newburgh", 41.5034, -74.0104, "orange-ny", "l", "main"),
        ("Middletown", 41.4459, -74.4229, "orange-ny", "r", "minor"),
        ("Brewster", 41.3973, -73.6171, "putnam", "r", "minor"),
        ("Mount Kisco", 41.2043, -73.7271, "westchester", "r", "desk"),
        ("New City", 41.1476, -73.9896, "rockland", "l", "minor"),
        ("White Plains", 41.0340, -73.7629, "westchester", "l", "key"),   # stands for Westchester's commuter towns
        ("Great Neck", 40.8007, -73.7285, "nassau", "l", "key"),          # the North Shore: labels either side of the bay
        ("Port Washington", 40.8257, -73.6982, "nassau", "r", "desk"),
        ("Garden City", 40.7268, -73.6343, "nassau", "b", "main"),
        ("Huntington", 40.8682, -73.4257, "suffolk", "b", "main"),
        ("Stony Brook", 40.9257, -73.1409, "suffolk", "t", "minor"),
        ("Southampton", 40.8843, -72.3895, "hamptons", "b", "main"),
        ("East Hampton", 40.9634, -72.1848, "hamptons", "t", "main"),
        ("Montauk", 41.0359, -71.9545, "hamptons", "b", "minor"),
    ],
    "CT": [   # western Connecticut, close enough for the Gold Coast's towns to be read; Hartford books from the nearest
              # catalog area (Litchfield County)
        ("Greenwich", 41.0262, -73.6282, "fairfield", "t", "key"),        # the Gold Coast, along the shore
        ("Stamford", 41.0534, -73.5387, "fairfield", "b", "key"),
        ("Darien", 41.0787, -73.4693, "fairfield", "t", "key"),
        ("Norwalk", 41.1177, -73.4082, "fairfield", "b", "key"),
        ("Westport", 41.1415, -73.3579, "fairfield", "t", "desk"),
        ("Danbury", 41.3948, -73.4540, "fairfield", "r", "main"),
        ("Bridgeport", 41.1865, -73.1952, "fairfield", "b", "minor"),
        ("New Haven", 41.3083, -72.9279, "new-haven", "r", "main"),
        ("Waterbury", 41.5582, -73.0515, "new-haven", "l", "minor"),
        ("Litchfield", 41.7473, -73.1887, "litchfield", "l", "main"),
        ("Hartford", 41.7658, -72.6734, "litchfield", "l", "main"),
    ],
}
NAMES = {"NJ": "New Jersey", "NY": "New York", "CT": "Connecticut"}
# the part of the map each state's view must show (lon0, lon1, lat0, lat1); the rest of the box shows the neighbours.
# On phones New York shows a closer frame: its smaller towns (left off there) set the wider one's edges.
FRAMES = {"NJ": (-75.62, -73.62, 38.84, 41.39), "NY": (-74.55, -71.88, 40.52, 42.03),
          "CT": (-74.06, -72.58, 40.60, 41.83)}
PHONE_FRAMES = {"NY": (-74.40, -72.05, 40.52, 42.03)}
# destination: (catalog place, label, small label, lat, lon, icon)
DEST = {"ewr": ("ewr", "Newark", "EWR", 40.6895, -74.1745, "plane"),
        "jfk": ("jfk", "JFK", "JFK", 40.6413, -73.7781, "plane"),
        "manhattan": ("manhattan", "Midtown", "Manhattan", 40.7549, -73.9840, "city")}
# which destination a state opens on: the first of these its towns are booked online to
PREFER = {"NJ": ("ewr", "jfk", "manhattan"), "NY": ("jfk", "manhattan", "ewr"), "CT": ("jfk", "manhattan", "ewr")}
# where each destination's name goes beside its mark, in each state's view
DPOS = {"NJ": {"ewr": "b", "manhattan": "r", "jfk": "b"}, "NY": {"jfk": "b", "manhattan": "l", "ewr": "l"},
        "CT": {"jfk": "r", "manhattan": "l", "ewr": "r"}}
# quiet place names, shown in the matching state's view where they fit: (text, lat, lon, kind)
LABELS = {
    "NJ": [("Atlantic Ocean", 39.78, -73.78, "water"), ("Delaware Bay", 39.10, -75.25, "water"),
           ("Pennsylvania", 40.62, -75.48, "land"), ("New York", 41.30, -74.05, "land"),
           ("New Jersey", 40.06, -74.62, "state")],
    "NY": [("Long Island Sound", 41.06, -73.05, "water"), ("Atlantic Ocean", 40.58, -72.85, "water"),
           ("Connecticut", 41.62, -73.30, "land"), ("New Jersey", 40.98, -74.45, "land"),
           ("New York", 41.78, -74.52, "state")],
    "CT": [("Long Island Sound", 41.03, -73.02, "water"), ("New York", 41.62, -73.66, "land"),
           ("Long Island", 40.80, -73.20, "land"), ("Connecticut", 41.56, -72.86, "state")],
}


# ------------------------------------------------------------------ prices
def _town(cat, name: str, lat: float, lon: float, state: str, area: str):
    """The town's centre as a place to price from: an address there, in its county (`area`, one of data.PLACES)."""
    from app.domain.catalog import Place
    from app.domain.points import KIND
    home = cat.places[area]
    return Place(code=f"map:{name.lower().replace(' ', '-')}", name=name, short=name, kind=KIND, state=state,
                 group="", lat=lat, lon=lon, crossing_min=home.crossing_min, mta=home.mta, region=home.region,
                 nyc=home.nyc, county=area)


def fares(town, dest: str, now: datetime) -> dict[str, list[int]] | None:
    """{party: [regular, today]} in dollars from the town's centre to the destination, for each of prices.parties(): the
    price every page and every quote gives the journey (prices.journey); None where it is arranged on request (a route
    no licence switched on covers, or one quoted personally)."""
    from . import prices
    found = {p.id: prices.journey(town, dest, now, small_party=p.small) for p in prices.parties()}
    return {k: [f.list_cents // 100, f.cents // 100] for k, f in found.items()} if all(found.values()) else None


def _frame(f: tuple[float, float, float, float]) -> list[float]:
    """A frame (lon0, lon1, lat0, lat1) as the view box it asks for: [x, y, width, height] in map units."""
    lon0, lon1, lat0, lat1 = f
    (x0, y1), (x1, y0) = xy(lon0, lat0), xy(lon1, lat1)
    return [round(x0, 1), round(y0, 1), round(x1 - x0, 1), round(y1 - y0, 1)]


def map_data(now: datetime | None = None) -> dict:
    """Everything the script draws: the towns with their fares, the parties the fares are for, the destinations, each
    state's view and names."""
    from app.domain.catalog import get_catalog
    from . import prices
    cat = get_catalog()
    now = now or prices.now()
    offer = prices.offer(now)
    doc = {"states": {}, "dest": {}, "names": NAMES, "defaultTo": {}, "offerEnds": offer["ends"] if offer else None,
           "parties": [{"id": p.id, "guests": p.guests, "range": [p.first, p.last]} for p in prices.parties()]}
    for code, (_, label, sub, lat, lon, glyph) in DEST.items():
        x, y = xy(lon, lat)
        doc["dest"][code] = {"label": label, "sub": sub, "x": round(x, 1), "y": round(y, 1), "glyph": glyph}
    for st, towns in TOWNS.items():
        pins = []
        for name, lat, lon, area, pos, weight in towns:
            town = _town(cat, name, lat, lon, st, area)
            x, y = xy(lon, lat)
            pins.append({"name": name, "from": area, "x": round(x, 1), "y": round(y, 1), "pos": pos,
                         "minor": int(weight == "minor"), "key": int(weight == "key"), "desk": int(weight == "desk"),
                         "fares": {to: fares(town, DEST[to][0], now) for to in DEST}})
        doc["defaultTo"][st] = next((to for to in PREFER[st] if any(p["fares"][to] for p in pins)), PREFER[st][0])
        labels = []
        for text, lat, lon, kind in LABELS[st]:
            x, y = xy(lon, lat)
            labels.append({"text": text, "x": round(x, 1), "y": round(y, 1), "kind": kind})
        doc["states"][st] = {"frame": _frame(FRAMES[st]), "pins": pins, "labels": labels, "dpos": DPOS[st]}
        if st in PHONE_FRAMES:
            doc["states"][st]["pframe"] = _frame(PHONE_FRAMES[st])
    return doc


# ------------------------------------------------------------------ the section
def _css() -> str:
    css = (ROOT / "static" / "fare-map.css").read_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.sub(r"\s*\n\s*", "", css)


def _outlines() -> tuple[str, str]:
    geo = json.loads((ROOT / "marketing" / "fare_map_geo.json").read_text())
    land = "".join(f'<path class="land ctx" d="{d}"/>' for d in geo["neighbours"])
    land += "".join(f'<path class="land st" data-st="{st}" d="{d}"/>' for st, d in geo["states"].items())
    mesh = "".join(f'<path class="mesh" data-st="{st}" d="{d}"/>' for st, d in geo["counties"].items())
    return land, mesh


def _choices(kind: str, label: str, items: list[tuple[str, str, bool]]) -> str:
    """A row of choices, one picked (static/fare-map.js): `kind` names what is chosen ("to", "party"), `label` reads
    before them, and each item is (value, its text as HTML, picked)."""
    buttons = "".join(f'<button type="button" role="radio" data-{kind}="{value}" aria-checked="{str(on).lower()}">'
                      f'{text}</button>' for value, text, on in items)
    return (f'<div class="pm-pick" role="radiogroup" aria-labelledby="pm-{kind}-l">'
            f'<span class="pm-pick-l" id="pm-{kind}-l">{label}</span>{buttons}</div>')


def _notes(asks: bool) -> str:
    """What the fares are, under the list: one line a party, then what every fare includes."""
    from . import prices
    rate = prices.rate_words()
    rows = []
    if rate:
        small, standard = prices.parties()
        rows = [(small.guests, f"Our {rate['name']}: a lower fare for {rate['covers']}, in the same Cadillac Escalade."),
                (standard.guests, "The standard fare. It also applies to a smaller party with more large bags.")]
    included = ("Tolls, congestion charges and gratuity are included. Fares are from the town’s center; your exact "
                "address sets the final price when you reserve.")
    if asks:
        included += " Journeys marked On request we arrange personally: ask us and we will confirm a price."
    rows.append(("Every fare", included))
    return "".join(f"<div><dt>{e(term)}</dt><dd>{e(text)}</dd></div>" for term, text in rows)


def section(version: str = "") -> str:
    """The section as it sits on the Pricing page (HTML)."""
    from . import prices
    doc = map_data()
    land, mesh = _outlines()
    first = "NJ"
    to = doc["defaultTo"][first]
    states = "".join(f'<button type="button" role="tab" data-st="{st}" aria-selected="{str(st == first).lower()}">'
                     f'{e(name)}</button>' for st, name in NAMES.items())
    dests = _choices("to", "To", [(k, e(v[1]) + (f"<small>{e(v[2])}</small>" if k == "ewr" else ""), k == to)
                                  for k, v in DEST.items()])
    who = prices.parties()
    guests = _choices("party", "For", [(p.id, e(p.guests), p is who[0]) for p in who]) if len(who) > 1 else ""
    asks = any(f is None for s in doc["states"].values() for p in s["pins"] for f in p["fares"].values())
    data_json = json.dumps(doc, separators=(",", ":")).replace("</", "<\\/")
    v = f"?v={version}" if version else ""
    return f"""
<section class="sec frame pm" id="fares-by-town" aria-labelledby="pm-h">
  <style>{_css()}</style>
  <div class="sec-head">
    <div><p class="kicker">Fares by town</p><h2 id="pm-h" class="h2">From Your Town, All-In.</h2></div>
    <div class="sec-aside"><p>Choose your state, where you are headed{" and how many are riding" if guests else ""}. The
      map and the list below show your fare.</p></div>
  </div>
  <div class="pm-states" role="tablist" aria-label="State">{states}</div>
  <div class="pm-bar">{dests}{guests}
    <p class="pm-asknote" id="pm-asknote" aria-live="polite" hidden></p>
  </div>
  <div class="pm-map" id="pm-map">
    <svg id="pm-svg" preserveAspectRatio="none" aria-hidden="true">
      <defs><filter id="pm-lift" x="-10%" y="-10%" width="120%" height="120%" color-interpolation-filters="sRGB">
        <feDropShadow id="pm-sh" dx="0" dy="3" stdDeviation="6" flood-color="#101219" flood-opacity=".13"/></filter></defs>
      <rect class="water" x="-60000" y="-60000" width="120000" height="120000"/>
      <g id="pm-land">{land}</g>
      <g id="pm-mesh">{mesh}</g>
      <g id="pm-arcs"></g>
    </svg>
    <svg id="pm-leads" aria-hidden="true"></svg>
    <div id="pm-geo"></div>
    <div id="pm-dests"></div>
    <div id="pm-pins"></div>
    <div class="pm-pop" id="pm-pop" role="dialog" aria-label="Fare" hidden></div>
  </div>
  <div class="pm-side">
    <h3 class="kicker" id="pm-cap"></h3>
    <div class="pm-list" id="pm-list"></div>
    <dl class="pm-notes">{_notes(asks)}</dl>
  </div>
  <script id="pm-data" type="application/json">{data_json}</script>
  <script src="/static/fare-map.js{v}" defer></script>
</section>"""
