"""Writes app/domain/towns.tsv: the towns and ZIP codes an address is matched to without Google (app/domain/towns.py).

Run once; the output is committed, so the site needs no download:

    pip download geonamescache==3.0.2 --no-deps -d gnc && unzip -o gnc/geonamescache-*.whl -d gnc
    curl -o US.txt https://raw.githubusercontent.com/symerio/postal-codes-data/master/data/geonames/US.txt
    python3 tools/make_towns.py US.txt gnc/geonamescache/data/cities500.json

Both files are GeoNames data (www.geonames.org, CC BY 4.0: the Terms page credits it): every ZIP code with its post
office's town, county and point, and every town or neighbourhood of 500 people or more with its centre and people.

Kept: the addresses we serve (points.served) inside the area the address search covers (maps.SERVICE_AREA): New Jersey,
New York, Connecticut, and Philadelphia with its suburbs. Left out: census names no one writes in an address ("Montville
Center", "Mercerville-Hamilton Square"). Added by hand (EXTRA): neighbourhoods and places people name that neither file
has. A town's point is, in this order: the fare map's (marketing/fare_map.py TOWNS), so an address in a town on the map is
priced exactly as the map shows; the town's centre; the middle of its ZIP codes. A ZIP code whose point is shared by
others (post-office boxes and single buildings, put on one spot) is listed without a point of its own and takes its
town's. The size is the town's people, and at least 50,000 for the fare map's towns, the ones asked about most ("East
Hampton" is New York's before Connecticut's).
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.domain.geo import haversine_mi  # noqa: E402
from app.domain.points import served  # noqa: E402
from app.domain.towns import FILE, plain  # noqa: E402
from app.services.maps import SERVICE_AREA  # noqa: E402
from marketing.fare_map import TOWNS as MAP_TOWNS  # noqa: E402

LOW, HIGH = SERVICE_AREA["low"], SERVICE_AREA["high"]
SAME_TOWN_MILES = 9        # a centre and ZIP codes of one name this near are one town; further apart, two of a name
SHARED = 3                 # this many ZIP codes of a town on one spot: no point of their own
CENSUS = ("Center", "North", "South", "West", "Village", "Hamlet", "Mall", "Depot")    # "Montville Center": a census name
# names the lists spell their own way; None: priced as a whole place of the catalog (towns.CITIES), or no one's address
RENAME = {"New York City": None, "Manhattan": None, "Queens": None, "The Bronx": None, "City of Milford (balance)": None,
          "Borough of Far Hills": None, "Kings Bridge": "Kingsbridge", "Ho Ho Kus": "Ho-Ho-Kus",
          "Saint Albans": "St. Albans"}
EXTRA = [   # name, state, county, lat, lon
    ("Upper East Side", "NY", "New York", 40.7736, -73.9566), ("Midtown East", "NY", "New York", 40.7551, -73.9687),
    ("Murray Hill", "NY", "New York", 40.7479, -73.9757), ("Hudson Yards", "NY", "New York", 40.7539, -74.0019),
    ("Chelsea", "NY", "New York", 40.7465, -74.0014), ("Greenwich Village", "NY", "New York", 40.7336, -74.0027),
    ("SoHo", "NY", "New York", 40.7233, -74.0030), ("Lower East Side", "NY", "New York", 40.7150, -73.9843),
    ("Dumbo", "NY", "Kings", 40.7033, -73.9881), ("Woodbury Common", "NY", "Orange", 41.3162, -74.1256),
    ("West Windsor", "NJ", "Mercer", 40.2983, -74.6177), ("Harding Township", "NJ", "Morris", 40.7376, -74.4932),
    ("Rowayton", "CT", "Fairfield", 41.0640, -73.4443),
]


def kept(state: str, lat: float, lon: float) -> bool:
    return (LOW["latitude"] <= lat <= HIGH["latitude"] and LOW["longitude"] <= lon <= HIGH["longitude"]
            and served(state, lat, lon))


def main(postal: str, cities: str) -> None:
    zips = []
    with open(postal, encoding="utf-8") as fh:
        for f in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            lat, lon = float(f[9]), float(f[10])
            if kept(f[4], lat, lon):
                zips.append({"zip": f[1], "name": RENAME.get(f[2], f[2]) or f[2], "state": f[4],
                             "county": f[5].strip(), "at": (lat, lon)})
    crowded = Counter((z["name"], z["state"], z["at"]) for z in zips)

    # one row per town: name, state, county -> its ZIP codes
    towns: dict[tuple[str, str, str], dict] = {}
    for z in zips:
        t = towns.setdefault((z["name"], z["state"], z["county"]), {"zips": [], "centre": None, "people": 0})
        t["zips"].append(z)

    # centres and people, for the towns above and for those with no post office of their name
    by_name = defaultdict(list)
    for key in towns:
        by_name[plain(key[0]), key[1]].append(key)
    with open(cities, encoding="utf-8") as fh:
        rows = json.load(fh)
    for c in (rows.values() if isinstance(rows, dict) else rows):
        at, state = (float(c["latitude"]), float(c["longitude"])), c.get("admin1code", "")
        name = RENAME.get(c["name"], c["name"])
        if c.get("countrycode") != "US" or name is None or not kept(state, *at):
            continue
        near = min((z for z in zips if z["state"] == state), key=lambda z: haversine_mi(z["at"], at))
        same = [(min(haversine_mi(z["at"], at) for z in towns[k]["zips"]), k)
                for k in by_name[plain(name), state] if towns[k]["zips"]]
        same = [k for d, k in sorted(same) if d <= SAME_TOWN_MILES]
        if not same and (("-" in name and not name.startswith("Hi-")) or (
                name.rpartition(" ")[2] in CENSUS and by_name.get((plain(name.rpartition(" ")[0]), state)))):
            continue
        key = same[0] if same else (name, state, near["county"])
        t = towns.setdefault(key, {"zips": [], "centre": None, "people": 0})
        if t["centre"] is None or int(c["population"]) > t["people"]:
            t["centre"], t["people"] = at, int(c["population"])

    for name, state, county, lat, lon in EXTRA:
        towns.setdefault((name, state, county), {"zips": [], "centre": (lat, lon), "people": 20_000})

    # the fare map's points
    for state, listed in MAP_TOWNS.items():
        for name, lat, lon, *_ in listed:
            keys = [k for k in towns if k[1] == state and plain(k[0]) == plain(name)]
            if not keys:
                raise SystemExit(f"{name}, {state} is on the fare map but in neither list")
            near = min(keys, key=lambda k: haversine_mi((lat, lon), towns[k]["centre"] or towns[k]["zips"][0]["at"]))
            towns[near]["centre"], towns[near]["people"] = (lat, lon), max(towns[near]["people"], 50_000)

    lines = []
    for (name, state, county), t in sorted(towns.items(), key=lambda kv: (kv[0][1], kv[0][0].lower(), kv[0][2])):
        own = [z for z in t["zips"] if crowded[z["name"], z["state"], z["at"]] < SHARED]
        points = [z["at"] for z in own] or [z["at"] for z in t["zips"]]
        lat, lon = t["centre"] or (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))
        codes = ";".join(z["zip"] + (f" {z['at'][0]:.4f} {z['at'][1]:.4f}" if z in own else "")
                         for z in sorted(t["zips"], key=lambda z: z["zip"]))
        lines.append("\t".join((name, state, county, f"{lat:.4f}", f"{lon:.4f}", str(t["people"]), codes)))
    head = ("# Towns, neighbourhoods and ZIP codes of the area we serve, from GeoNames (www.geonames.org, CC BY 4.0).\n"
            "# Written by tools/make_towns.py: name, state, county, lat, lon, size, ZIP codes (each with its point "
            "where it has one).\n")
    FILE.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {FILE} ({FILE.stat().st_size / 1024:.0f} KB): {len(lines)} towns, {len(zips)} ZIP codes")


if __name__ == "__main__":
    main(*sys.argv[1:3])
