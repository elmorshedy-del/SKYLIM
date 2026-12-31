#!/usr/bin/env python3
"""Measure the road miles between every town the address box knows and the places most rides go to or from: the airports
and Manhattan. Writes benchmarks/road_miles.json, which rates.road_miles reads.

    python3 tools/road_miles.py          # about a minute; run it again only when a town or an airport is added

Miles are the fastest route's (OSRM on OpenStreetMap), the average of the two directions. Only the towns' centres and
the airports' addresses are sent.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import data  # noqa: E402
from app.domain import towns  # noqa: E402

FILE = ROOT / "benchmarks" / "road_miles.json"
SERVICE = "https://router.project-osrm.org/table/v1/driving/"
HUBS = ("ewr", "jfk", "lga", "hpn", "phl", "teb", "manhattan")
MOST = 100                                           # places the service takes in one question
METRES = 1609.344


def measure(here: list[tuple[float, float]], hubs: list[tuple[float, float]]) -> list[list[float | None]]:
    """Road miles from each point to each hub, the average of both directions; None where no road leads there."""
    spots = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in hubs + here)
    for wait in (2, 5, 15, None):
        try:
            with urllib.request.urlopen(f"{SERVICE}{spots}?annotations=distance", timeout=40) as answer:
                table = json.load(answer)["distances"]
            break
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    n = len(hubs)
    both = lambda i, h: (table[n + i][h], table[h][n + i])                                 # noqa: E731
    return [[round(sum(both(i, h)) / 2 / METRES, 1) if None not in both(i, h) else None for h in range(n)]
            for i in range(len(here))]


def main() -> None:
    places = {p["code"]: p for p in data.PLACES}
    hubs = [(places[h]["lat"], places[h]["lon"]) for h in HUBS]
    points = sorted({(round(t.lat, 4), round(t.lon, 4)) for t in towns.towns()})
    step, rows = MOST - len(HUBS), []
    for i in range(0, len(points), step):
        rows += [[*p, *miles] for p, miles in zip(points[i:i + step], measure(points[i:i + step], hubs))]
        time.sleep(1)
    lines = ",\n".join("  " + json.dumps(r) for r in rows)
    about = "Road miles from each town's centre to the places in 'hubs' (tools/road_miles.py). Rows: lat, lon, miles."
    FILE.write_text(f'{{\n "about": {json.dumps(about)},\n "measured": "{time.strftime("%Y-%m-%d")}",\n'
                    f' "hubs": {json.dumps(HUBS)},\n "towns": [\n{lines}\n ]\n}}\n', encoding="utf-8")
    print(f"{len(rows)} towns, {sum(None in r for r in rows)} with no road to somewhere -> {FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
