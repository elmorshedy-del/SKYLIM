"""Writes app/domain/towns.tsv: the towns and ZIP codes a typed address is matched to without Google (domain/towns.py).

Run once; the output is committed, so the site needs no download. The sources go in a folder of their own:

    curl -O https://raw.githubusercontent.com/symerio/postal-codes-data/master/data/geonames/US.txt
    pip download geonamescache==3.0.2 --no-deps && unzip -j geonamescache-*.whl geonamescache/data/cities500.json
    CENSUS=https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer
    curl -O "$CENSUS/2023_gaz_cousubs_{34,36,09,42}.txt"
    python3 tools/make_towns.py <folder>

US.txt            every ZIP code with its post office's town, county and point     (GeoNames, CC BY 4.0: the Terms page
cities500.json    towns and neighbourhoods with their centres and people            credits it)
*_cousubs_*.txt   every town, borough and township                                  (US Census Bureau, public domain)

Kept: what we serve (points.served) inside the area the address search covers (maps.SERVICE_AREA): New Jersey, New York,
Connecticut, and Philadelphia with its suburbs. Left out: census names no one writes in an address ("Montville Center",
"Mercerville-Hamilton Square"). Added by hand: PLACES, the neighbourhoods and landmarks riders name without a town.

A town's point is, in this order: the fare map's (marketing/fare_map.py TOWNS), so an address in a town on the map is
priced exactly as the map shows; its centre; the middle of its ZIP codes. A ZIP code whose point others share
(post-office boxes and single buildings, put on one spot) is listed without a point and takes its town's. The size is
the town's people, and at least MAP_SIZE for the fare map's towns, the ones asked about most ("East Hampton" is New
York's before Connecticut's).
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.domain.geo import haversine_mi  # noqa: E402
from app.domain.points import served  # noqa: E402
from app.domain.towns import FILE, KINDS, plain  # noqa: E402
from app.services.maps import SERVICE_AREA  # noqa: E402
from marketing.fare_map import TOWNS as MAP_TOWNS  # noqa: E402

LOW, HIGH = SERVICE_AREA["low"], SERVICE_AREA["high"]
SAME_TOWN_MILES = 9        # one name this near is one town; further apart, two of a name
SHARED = 3                 # this many ZIP codes of a town on one spot: no point of their own
TOWN_SIZE, PLACE_SIZE, MAP_SIZE = 10_000, 25_000, 100_000    # a town of unknown size, PLACES, the fare map's towns
CENSUS = {"center", "north", "south", "west", "village", "hamlet", "mall", "depot"}     # "Montville Center"
# names the lists spell their own way
RENAME = {"Ho Ho Kus": "Ho-Ho-Kus", "Kings Bridge": "Kingsbridge", "Saint Albans": "St. Albans",
          "Avon By The Sea": "Avon-by-the-Sea", "King Of Prussia": "King of Prussia",
          "Township Of Washington": "Washington Township"}
# priced as a whole place of the catalog (towns.CITIES), or not a name anyone uses
DROP = {"New York City", "Manhattan", "Queens", "The Bronx", "City of Milford (balance)", "Borough of Far Hills",
        "City of Orange", "South Orange Village", "County subdivisions not defined",
        "Rochester"}         # the one in Ulster County: a rider who types it means the city upstate
PLACES = [   # name (a landmark: with its town), state, county, lat, lon
    ("Upper East Side", "NY", "New York", 40.7736, -73.9566), ("Midtown East", "NY", "New York", 40.7551, -73.9687),
    ("Murray Hill", "NY", "New York", 40.7479, -73.9757), ("Hudson Yards", "NY", "New York", 40.7539, -74.0019),
    ("Chelsea", "NY", "New York", 40.7465, -74.0014), ("Greenwich Village", "NY", "New York", 40.7336, -74.0027),
    ("SoHo", "NY", "New York", 40.7233, -74.0030), ("Lower East Side", "NY", "New York", 40.7150, -73.9843),
    ("Dumbo", "NY", "Kings", 40.7033, -73.9881), ("Rowayton", "CT", "Fairfield", 41.0640, -73.4443),
    ("Penn Station, New York", "NY", "New York", 40.7506, -73.9935),
    ("Grand Central Terminal, New York", "NY", "New York", 40.7527, -73.9772),
    ("Madison Square Garden, New York", "NY", "New York", 40.7505, -73.9934),
    ("Manhattan Cruise Terminal, New York", "NY", "New York", 40.7677, -73.9968),
    ("Brooklyn Cruise Terminal, Brooklyn", "NY", "Kings", 40.6836, -74.0143),
    ("Cape Liberty Cruise Port, Bayonne", "NJ", "Hudson", 40.6646, -74.0777),
    ("Newark Penn Station, Newark", "NJ", "Essex", 40.7345, -74.1645),
    ("Prudential Center, Newark", "NJ", "Essex", 40.7335, -74.1711),
    ("MetLife Stadium, East Rutherford", "NJ", "Bergen", 40.8135, -74.0745),
    ("Yankee Stadium, Bronx", "NY", "Bronx", 40.8296, -73.9262),
    ("Citi Field, Queens", "NY", "Queens", 40.7571, -73.8458),
    ("Barclays Center, Brooklyn", "NY", "Kings", 40.6827, -73.9752),
    ("UBS Arena, Elmont", "NY", "Nassau", 40.7117, -73.7260),
    ("Woodbury Common, Central Valley", "NY", "Orange", 41.3162, -74.1256),
    ("MacArthur Airport, Islip", "NY", "Suffolk", 40.7952, -73.1002),
    ("Stewart Airport, New Windsor", "NY", "Orange", 41.5041, -74.1048),
    ("Bradley Airport, Windsor Locks", "CT", "Hartford", 41.9389, -72.6832),
    ("Atlantic City Airport, Egg Harbor Township", "NJ", "Atlantic", 39.4576, -74.5772),
    ("Mohegan Sun, Uncasville", "CT", "New London", 41.4910, -72.0907),
    ("Foxwoods, Mashantucket", "CT", "New London", 41.4740, -71.9600),
]


def kept(state: str, lat: float, lon: float) -> bool:
    return (LOW["latitude"] <= lat <= HIGH["latitude"] and LOW["longitude"] <= lon <= HIGH["longitude"]
            and served(state, lat, lon))


def spelled(name: str) -> str:
    return re.sub(r" On Hudson$", "-on-Hudson", RENAME.get(name, name))


def zip_codes(folder: Path) -> list[dict]:
    with open(folder / "US.txt", encoding="utf-8") as fh:
        rows = [f for f in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
                if kept(f[4], float(f[9]), float(f[10]))]
    return [{"zip": f[1], "name": spelled(f[2]), "state": f[4], "county": f[5].strip(),
             "at": (float(f[9]), float(f[10]))} for f in rows]


def centres(folder: Path) -> list[tuple]:
    """(name, state, point, people) of the towns and neighbourhoods."""
    found = json.loads((folder / "cities500.json").read_text(encoding="utf-8"))
    rows = [(c["name"], c.get("admin1code", ""), (float(c["latitude"]), float(c["longitude"])), int(c["population"]))
            for c in (found.values() if isinstance(found, dict) else found) if c.get("countrycode") == "US"]
    return [(spelled(name), state, at, people) for name, state, at, people in rows
            if name not in DROP and kept(state, *at)]


def municipalities(folder: Path) -> list[tuple]:
    """(name, whether it is a township, state, county number, point) of the towns, boroughs and townships."""
    out = []
    for path in sorted(folder.glob("*_cousubs_*.txt")):
        for line in path.read_text(encoding="utf-8").splitlines()[1:]:
            f = [c.strip() for c in line.split("\t")]
            first, _, last = f[3].rpartition(" ")
            name, township = (first, last == "township") if last in KINDS else (f[3], False)
            point = (float(f[9]), float(f[10]))
            if name not in DROP and last != "Reservation" and kept(f[0], *point):
                out.append((name, township, f[0], f[1][:5], point))
    return out


def main(folder: Path) -> None:
    zips = zip_codes(folder)
    crowded = Counter((z["name"], z["state"], z["at"]) for z in zips)
    towns: dict[tuple[str, str, str], dict] = {}        # (name, state, county) -> its ZIP codes, centre and people
    by_name = defaultdict(list)

    def town(name, state, county):
        key = (name, state, county)
        if key not in towns:
            towns[key] = {"zips": [], "centre": None, "people": 0}
            by_name[plain(name), state].append(key)
        return towns[key]

    def at(key):
        return towns[key]["centre"] or towns[key]["zips"][0]["at"]

    def known(name, state, point):
        """The town of this name listed already, near the point."""
        near = [(min(haversine_mi(p, point) for p in [at(k), *(z["at"] for z in towns[k]["zips"])]), k)
                for k in by_name[plain(name), state]]
        return next((k for miles, k in sorted(near) if miles <= SAME_TOWN_MILES), None)

    def nearest(state, point):
        return min((z for z in zips if z["state"] == state), key=lambda z: haversine_mi(z["at"], point))

    for z in zips:
        town(z["name"], z["state"], z["county"])["zips"].append(z)

    for name, state, point, people in centres(folder):
        key = known(name, state, point)
        if key is None:
            first, _, last = name.rpartition(" ")
            if "-" in name and "-on-" not in name or last.lower() in CENSUS and by_name.get((plain(first), state)):
                continue
            key = (name, state, nearest(state, point)["county"])
        t = town(*key)
        if t["centre"] is None or people > t["people"]:
            t["centre"], t["people"] = point, people

    listed = municipalities(folder)
    county_of = defaultdict(Counter)                    # a county's number -> its name, as most of its ZIP codes say
    for _, _, state, number, point in listed:
        county_of[number][nearest(state, point)["county"]] += 1
    for name, township, state, number, point in listed:
        if known(name, state, point) is None:
            county = nearest(state, point)["county"] if state == "CT" else county_of[number].most_common(1)[0][0]
            t = town(f"{name} Township" if township else name, state, county)
            t["centre"], t["people"] = point, TOWN_SIZE

    for name, state, county, lat, lon in PLACES:
        t = town(name, state, county)
        t["centre"], t["people"] = (lat, lon), PLACE_SIZE

    for state, rows in MAP_TOWNS.items():               # the fare map's points
        for name, lat, lon, *_ in rows:
            near = min(by_name[plain(name), state], key=lambda k: haversine_mi((lat, lon), at(k)), default=None)
            if near is None:
                raise SystemExit(f"{name}, {state} is on the fare map but in none of the lists")
            towns[near]["centre"], towns[near]["people"] = (lat, lon), max(towns[near]["people"], MAP_SIZE)

    lines = []
    for (name, state, county), t in sorted(towns.items(), key=lambda kv: (kv[0][1], kv[0][0].lower(), kv[0][2])):
        own = [z for z in t["zips"] if crowded[z["name"], z["state"], z["at"]] < SHARED]
        middle = [z["at"] for z in own or t["zips"]]
        lat, lon = t["centre"] or (sum(p[0] for p in middle) / len(middle), sum(p[1] for p in middle) / len(middle))
        codes = ";".join(z["zip"] + (f" {z['at'][0]:.4f} {z['at'][1]:.4f}" if z in own else "")
                         for z in sorted(t["zips"], key=lambda z: z["zip"]))
        lines.append("\t".join((name, state, county, f"{lat:.4f}", f"{lon:.4f}", str(t["people"]), codes)))
    head = ("# Towns, neighbourhoods, landmarks and ZIP codes of the area we serve, written by tools/make_towns.py\n"
            "# from GeoNames (www.geonames.org, CC BY 4.0) and the US Census Bureau: name, state, county, lat, lon,\n"
            "# size, ZIP codes (each with its point where it has one).\n")
    FILE.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {FILE} ({FILE.stat().st_size / 1024:.0f} KB): {len(lines)} towns, {len(zips)} ZIP codes")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
