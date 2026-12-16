"""The Pricing page's fare map: "From Your Town, All-In."

New Jersey, New York and Connecticut, each with its main towns pinned. Choose a state (the map zooms to it) and where
to — Newark, JFK or Midtown — and every pin shows the all-in fare from that town; a tap opens a card that pre-fills the
reservation. Beside the map, the same towns A to Z (on phones the map keeps the bigger towns, the list has them all).

Prices are the site's own, worked out here at build time, the same way a quote is (rates.journey on the town's
centre, with the launch offer): no price is typed in. A journey the site doesn't book online — a route the licences
switched on in data.OPERATIONS["authority"] don't cover (from New Jersey, New York's suburbs or Connecticut to Newark,
while those are off), or one quoted personally because it is so long — shows "On request" and its card opens Contact us.

Built into the page: the section (section()), its styles (static/fare-map.css, inlined), its data (a JSON script) and
its script (static/fare-map.js). The outlines come from marketing/fare_map_geo.json (tools/make_fare_map_geo.py).
To take the map off the page, remove fare_map.section() from landing._pricing.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from html import escape as e
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

K = 500 / math.radians(1)          # one degree of longitude = 500 map units


def xy(lon: float, lat: float) -> tuple[float, float]:
    """The map's one Mercator projection (also used by tools/make_fare_map_geo.py for the outlines)."""
    return math.radians(lon) * K, -math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * K


# ------------------------------------------------------------------ the towns
# (name, lat, lon, the catalog area it is priced and booked from, label side r/l/t/b, minor)
# minor: left off the map on phones (the list has it) and placed last on wider screens.
TOWNS = {
    "NJ": [
        ("Newton", 41.0582, -74.7527, "sussex", "l", 1),
        ("Ridgewood", 40.9793, -74.1165, "bergen", "r", 0),
        ("Montclair", 40.8259, -74.2090, "essex", "l", 0),
        ("Morristown", 40.7968, -74.4815, "morris", "l", 0),
        ("Short Hills", 40.7479, -74.3254, "essex", "b", 1),
        ("Bridgewater", 40.5940, -74.6049, "somerset", "l", 1),
        ("Flemington", 40.5123, -74.8593, "hunterdon", "l", 0),
        ("New Brunswick", 40.4862, -74.4518, "middlesex", "r", 0),
        ("Princeton", 40.3573, -74.6672, "mercer", "r", 0),
        ("Trenton", 40.2206, -74.7597, "mercer", "l", 1),
        ("Red Bank", 40.3471, -74.0643, "monmouth", "r", 0),
        ("Toms River", 39.9537, -74.1979, "ocean", "r", 0),
        ("Cherry Hill", 39.9348, -75.0307, "camden", "l", 0),
        ("Atlantic City", 39.3643, -74.4229, "atlantic", "r", 0),
        ("Cape May", 38.9351, -74.9060, "cape-may", "r", 0),
    ],
    "NY": [
        ("Kingston", 41.9270, -73.9974, "ulster", "l", 0),
        ("Poughkeepsie", 41.7004, -73.9210, "dutchess", "r", 0),
        ("Newburgh", 41.5034, -74.0104, "orange-ny", "l", 0),
        ("Middletown", 41.4459, -74.4229, "orange-ny", "l", 1),
        ("Brewster", 41.3973, -73.6171, "putnam", "r", 1),
        ("Mount Kisco", 41.2043, -73.7271, "westchester", "r", 0),
        ("New City", 41.1476, -73.9896, "rockland", "l", 1),
        ("White Plains", 41.0340, -73.7629, "westchester", "l", 0),
        ("Great Neck", 40.8007, -73.7285, "nassau", "t", 1),
        ("Garden City", 40.7268, -73.6343, "nassau", "b", 0),
        ("Huntington", 40.8682, -73.4257, "suffolk", "t", 0),
        ("Stony Brook", 40.9257, -73.1409, "suffolk", "t", 1),
        ("Southampton", 40.8843, -72.3895, "hamptons", "b", 0),
        ("East Hampton", 40.9634, -72.1848, "hamptons", "t", 0),
        ("Montauk", 41.0359, -71.9545, "hamptons", "b", 1),
    ],
    "CT": [   # Hartford, Storrs, Old Saybrook and Mystic sit outside the catalog's three CT areas: the nearest one
        ("Greenwich", 41.0262, -73.6282, "fairfield", "b", 0),
        ("Stamford", 41.0534, -73.5387, "fairfield", "t", 1),
        ("Westport", 41.1415, -73.3579, "fairfield", "b", 0),
        ("Danbury", 41.3948, -73.4540, "fairfield", "l", 0),
        ("Bridgeport", 41.1865, -73.1952, "fairfield", "b", 1),
        ("New Haven", 41.3083, -72.9279, "new-haven", "b", 0),
        ("Waterbury", 41.5582, -73.0515, "new-haven", "l", 1),
        ("Litchfield", 41.7473, -73.1887, "litchfield", "l", 0),
        ("Hartford", 41.7658, -72.6734, "litchfield", "r", 0),
        ("Old Saybrook", 41.2918, -72.3762, "new-haven", "b", 0),
        ("Storrs", 41.8084, -72.2495, "litchfield", "r", 1),
        ("Mystic", 41.3543, -71.9665, "new-haven", "t", 0),
    ],
}
NAMES = {"NJ": "New Jersey", "NY": "New York", "CT": "Connecticut"}
# the part of the map each state's view must show (lon0, lon1, lat0, lat1); the rest of the box shows the neighbours
FRAMES = {"NJ": (-75.66, -73.60, 38.86, 41.42), "NY": (-74.80, -71.78, 40.50, 42.05),
          "CT": (-74.12, -71.72, 40.48, 42.16)}
# destination: (catalog place, label, small label, lat, lon, icon)
DEST = {"ewr": ("ewr", "Newark", "EWR", 40.6895, -74.1745, "plane"),
        "jfk": ("jfk", "JFK", "JFK", 40.6413, -73.7781, "plane"),
        "manhattan": ("manhattan", "Midtown", "Manhattan", 40.7549, -73.9840, "city")}
# which destination a state opens on: the first of these its towns are booked online to
PREFER = {"NJ": ("ewr", "jfk", "manhattan"), "NY": ("jfk", "manhattan", "ewr"), "CT": ("jfk", "manhattan", "ewr")}
# where each destination's name goes beside its mark, in each state's view
DPOS = {"NJ": {"ewr": "b", "manhattan": "r", "jfk": "b"}, "NY": {"jfk": "b", "manhattan": "l", "ewr": "l"},
        "CT": {"jfk": "r", "manhattan": "r", "ewr": "r"}}
# quiet place names, shown in the matching state's view where they fit: (text, lat, lon, kind)
LABELS = {
    "NJ": [("Atlantic Ocean", 39.78, -73.78, "water"), ("Delaware Bay", 39.10, -75.25, "water"),
           ("Pennsylvania", 40.62, -75.48, "land"), ("New York", 41.30, -74.05, "land"),
           ("New Jersey", 40.06, -74.62, "state")],
    "NY": [("Long Island Sound", 41.06, -73.05, "water"), ("Atlantic Ocean", 40.58, -72.85, "water"),
           ("Connecticut", 41.62, -73.30, "land"), ("New Jersey", 40.98, -74.45, "land"),
           ("New York", 41.78, -74.52, "state")],
    "CT": [("Long Island Sound", 41.10, -72.62, "water"), ("Massachusetts", 42.125, -72.75, "land"),
           ("New York", 41.70, -73.80, "land"), ("Long Island", 40.84, -72.98, "land"),
           ("Connecticut", 41.55, -72.62, "state")],
}


# ------------------------------------------------------------------ prices
def _town(cat, name: str, lat: float, lon: float, state: str, area: str):
    from app.domain.catalog import Place
    from app.domain.points import KIND
    home = cat.places[area]
    return Place(code=f"map:{name.lower().replace(' ', '-')}", name=name, short=name, kind=KIND, state=state,
                 group="", lat=lat, lon=lon, crossing_min=home.crossing_min, mta=home.mta, region=home.region,
                 nyc=False, county=area)


def fare(cat, town, area: str, dest: str, now: datetime) -> list[int] | None:
    """[regular, today] in dollars from the town's centre to the destination, as a quote prices it; None where the
    site doesn't book the journey online (a route the licences don't cover, or one quoted personally)."""
    from app.domain import pricing, rates
    if not cat.authority.get(pricing.route_class(cat, area, dest), False):
        return None
    est = rates.journey(cat, town, cat.places[dest])
    if est.committed_minutes > cat.params["max_committed_min_for_instant_price"]:
        return None
    today, _ = rates.introductory(cat, est.cents, now)
    return [est.cents // 100, today // 100]


def map_data(now: datetime | None = None) -> dict:
    """Everything the script draws: the towns with their fares, the destinations, each state's view and names."""
    from app.domain import rates
    from app.domain.catalog import get_catalog
    cat = get_catalog()
    now = now or datetime.now(timezone.utc)
    offer = rates.introductory(cat, 100000, now)[1]
    doc = {"states": {}, "dest": {}, "names": NAMES, "defaultTo": {}, "offerEnds": offer["ends"] if offer else None}
    for code, (_, label, sub, lat, lon, glyph) in DEST.items():
        x, y = xy(lon, lat)
        doc["dest"][code] = {"label": label, "sub": sub, "x": round(x, 1), "y": round(y, 1), "glyph": glyph}
    for st, towns in TOWNS.items():
        lon0, lon1, lat0, lat1 = FRAMES[st]
        (x0, y1), (x1, y0) = xy(lon0, lat0), xy(lon1, lat1)
        pins = []
        for name, lat, lon, area, pos, minor in towns:
            town = _town(cat, name, lat, lon, st, area)
            x, y = xy(lon, lat)
            pins.append({"name": name, "from": area, "x": round(x, 1), "y": round(y, 1), "pos": pos, "minor": minor,
                         "fares": {to: fare(cat, town, area, DEST[to][0], now) for to in DEST}})
        doc["defaultTo"][st] = next((to for to in PREFER[st] if any(p["fares"][to] for p in pins)), PREFER[st][0])
        labels = []
        for text, lat, lon, kind in LABELS[st]:
            x, y = xy(lon, lat)
            labels.append({"text": text, "x": round(x, 1), "y": round(y, 1), "kind": kind})
        doc["states"][st] = {"frame": [round(x0, 1), round(y0, 1), round(x1 - x0, 1), round(y1 - y0, 1)],
                             "pins": pins, "labels": labels, "dpos": DPOS[st]}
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


def _offer_line(doc: dict) -> str:
    if not doc["offerEnds"]:
        return ""
    from app.domain import rates
    from app.domain.catalog import get_catalog
    offer = rates.introductory(get_catalog(), 100000, datetime.now(timezone.utc))[1]
    ends = datetime.fromisoformat(offer["ends"])
    return (f'<span data-offer-note data-offer-ends="{e(offer["ends"])}">{e(offer["label"])}: {offer["percent_off"]}% '
            f'off our regular prices until {ends:%B} {ends.day}, {ends.year}, regular prices struck through.</span> ')


def section(version: str = "") -> str:
    """The section as it sits on the Pricing page (HTML)."""
    doc = map_data()
    land, mesh = _outlines()
    first = "NJ"
    to = doc["defaultTo"][first]
    states = "".join(f'<button type="button" role="tab" data-st="{st}" aria-selected="{str(st == first).lower()}">'
                     f'{e(name)}</button>' for st, name in NAMES.items())
    dests = "".join(f'<button type="button" role="radio" data-to="{k}" aria-checked="{str(k == to).lower()}">'
                    f'{e(v[1])}{f"<small>{e(v[2])}</small>" if k == "ewr" else ""}</button>' for k, v in DEST.items())
    asks = any(f is None for s in doc["states"].values() for p in s["pins"] for f in p["fares"].values())
    ask_line = " Journeys marked On request we arrange personally: ask us and we will confirm a price." if asks else ""
    data_json = json.dumps(doc, separators=(",", ":")).replace("</", "<\\/")
    v = f"?v={version}" if version else ""
    return f"""
<section class="sec frame pm" id="fares-by-town" aria-labelledby="pm-h">
  <style>{_css()}</style>
  <div class="sec-head">
    <div><p class="kicker">Fares by town</p><h2 id="pm-h" class="h2">From Your Town, All-In.</h2></div>
    <div class="sec-aside"><p>Choose your state and where you are headed. Every pin shows the fare from that town, tolls
      and gratuity included.</p></div>
  </div>
  <div class="pm-bar">
    <div class="pm-states" role="tablist" aria-label="State">{states}</div>
    <div class="pm-to" role="radiogroup" aria-label="Destination"><span class="pm-to-l">To</span>{dests}</div>
  </div>
  <div class="pm-body">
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
      <p class="kicker" id="pm-cap"></p>
      <ol class="pm-list" id="pm-list"></ol>
    </div>
  </div>
  <p class="pm-note">{_offer_line(doc)}Each fare is from the town's centre and includes tolls, congestion charges and
    gratuity; your exact address sets the final price when you reserve.{ask_line}</p>
  <script id="pm-data" type="application/json">{data_json}</script>
  <script src="/static/fare-map.js{v}" defer></script>
</section>"""
