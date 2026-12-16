#!/usr/bin/env python3
"""The tested trips: every trip the owner read Uber Premier SUV prices on, each at Uber's typical price — its Sunday
price plus the region's average rush-hour uplift, halfway between calm and rush (benchmarks/tested_trips.json) — and
what the site charges there (rates.area_level: the area's level, from the trips read around it).

    python3 tools/tested_trips.py              # work out each trip's typical price and write it into the file
    python3 tools/tested_trips.py --csv FILE   # and a spreadsheet of every tested trip, its typical price and ours
    python3 tools/tested_trips.py --check      # our price beside each trip's typical price, and on towns never read

Why Sunday: on a Sunday morning the same trip from two towns a few miles apart differs by about 10%; at rush hour by
13-20%, because Uber prices each pickup by how busy it is that minute. So a trip's typical price is its Sunday
reading (the median, if read more than once) x (1 + gap) / 2, the gap being Uber's rush price over its calm one on
the trips read both ways in the region (New Jersey; New York and Connecticut) — about +10% and +15%. A trip read only
at rush hour is taken back to Sunday by the same gap, and counts less on the site (PRICING["tested_trips"]
["rush_only_weight"]). The gap applies to the fare, not the tolls. Whole cents: the site rounds its own prices.

To add readings (another day or hour): put them in the trip's "calm" or "rush" list, or add a trip with its road
miles and tolls, and run this again; the site's prices follow, around the new readings only. A no-car reading
("no_car") is a price Uber showed with no car available.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "benchmarks" / "tested_trips.json"
sys.path.insert(0, str(ROOT))
AIRPORTS = {"jfk": "JFK", "lga": "LaGuardia", "ewr": "Newark airport", "phl": "Philadelphia airport"}


def kind(trip: dict) -> str:
    to = trip["to"]
    if isinstance(to, str):
        return "JFK/LaGuardia" if to in ("jfk", "lga") else "Newark/Philadelphia"
    return "Manhattan" if to.get("county") == "manhattan" else "elsewhere"


def region(trip: dict) -> str:
    return "NY/CT" if trip["state"] in ("NY", "CT") else "NJ"


def drop_off(trip: dict) -> str:
    to = trip["to"]
    return AIRPORTS[to] if isinstance(to, str) else to["name"]


def fare(prices: list, tolls: float) -> float:
    """The median reading, less the tolls (Uber's price includes them; a rush premium doesn't apply to them)."""
    return statistics.median(prices) - tolls


def gaps(trips: list) -> dict:
    seen: dict = {}
    for t in trips:
        if t["calm"] and t["rush"]:
            tolls = t["tolls_cents"] / 100
            seen.setdefault(f"{region(t)} to {kind(t)}", []).append(fare(t["rush"], tolls) / fare(t["calm"], tolls))
    out = {k: {"rush_over_calm": round(statistics.median(v), 3), "trips": len(v)} for k, v in sorted(seen.items())}
    for reg in ("NJ", "NY/CT"):
        every = [x for k, v in seen.items() if k.startswith(reg + " ") for x in v]
        if every:
            out[f"{reg} to anywhere"] = {"rush_over_calm": round(statistics.median(every), 3), "trips": len(every)}
    return out


def typical(trip: dict, g: dict) -> tuple[int, str]:
    """(Uber's typical price in cents, how it was worked out): the Sunday reading plus the region's average rush
    uplift; a trip read only at rush hour taken back to Sunday by the region's gap first."""
    tolls = trip["tolls_cents"] / 100
    gap = g[f"{region(trip)} to anywhere"]["rush_over_calm"]
    uplift = (1 + gap) / 2
    if trip["calm"]:
        f, how = fare(trip["calm"], tolls) * uplift, f"Sunday +{(uplift - 1) * 100:.0f}%"
    else:
        f, how = fare(trip["rush"], tolls) / gap * uplift, "rush hour only"
    return int(round((f + tolls) * 100)), how


def trips() -> list:
    return json.loads(FILE.read_text(encoding="utf-8"))["trips"]


def places(cat, trip: dict) -> tuple:
    """The trip as the site prices it: its pickup an exact address where it was read, its drop-off the airport or an
    exact address at the drop-off point."""
    from app.domain import points
    key = points.signing_key("tested-trips")
    a = points.encode(lat=trip["lat"], lon=trip["lon"], state=trip["state"], county=trip["county"],
                      label=trip["pickup"], key=key)
    to = trip["to"]
    if isinstance(to, str):
        return cat.places[a], cat.places[to]
    b = points.encode(lat=to["lat"], lon=to["lon"], state=cat.places[to["county"]].state, county=to["county"],
                      label=to["name"], key=key)
    return cat.places[a], cat.places[b]


def formula_cents(cat, trip: dict) -> int:
    """The formula alone on the trip's own road miles and tolls, rounded up to $5 (no reading counted)."""
    from app.domain import rates
    return rates.up5(rates.tariff_cents(cat, places(cat, trip), trip["road_miles"]) + trip["tolls_cents"])


def site_cents(cat, trip: dict) -> int:
    """What the site charges for the trip, on its own road miles and tolls: the formula without the shore factor x
    the area's level there (rates.area_level), rounded up to $5."""
    from app.domain import rates
    here = places(cat, trip)
    fare = rates.tariff_cents(cat, here, trip["road_miles"], with_shore=False) * rates.area_level(cat, here)
    return rates.up5(max(fare + trip["tolls_cents"], cat.params["tariff"].get("minimum_cents", 0)))


def _summary(gaps: list) -> dict:
    return {"count": len(gaps), "mean": statistics.mean(gaps), "median": statistics.median(gaps),
            "within10": sum(g <= 10 for g in gaps) / len(gaps) * 100,
            "within15": sum(g <= 15 for g in gaps) / len(gaps) * 100, "max": max(gaps)}


def accuracy(cat, rows: list | None = None, price=formula_cents) -> dict:
    """How far `price` (the formula alone by default; site_cents for the site) is from each tested trip's typical
    price, in percent of it."""
    rows = rows if rows is not None else trips()
    return _summary([abs(price(cat, t) - t["price_cents"]) / t["price_cents"] * 100 for t in rows])


def unseen(cat, rows: list | None = None) -> dict:
    """The site on towns it never saw: each tested town priced with its own readings left out (every other reading
    counting as usual), beside its typical price. Trips to an airport or Manhattan read on a Sunday: the steady ones."""
    from dataclasses import replace
    rows = rows if rows is not None else trips()
    cfg = cat.params["tested_trips"]
    gaps = []
    for here in sorted({(t["lat"], t["lon"]) for t in rows}):
        rest = tuple(t for t in cfg["trips"] if (t["lat"], t["lon"]) != here)
        without = replace(cat, params={**cat.params, "tested_trips": {**cfg, "trips": rest}})
        for t in rows:
            if (t["lat"], t["lon"]) == here and t["calm"] and kind(t) != "elsewhere":
                gaps.append(abs(site_cents(without, t) - t["price_cents"]) / t["price_cents"] * 100)
    return _summary(gaps)


def find(rows: list, pickup: str, to: str) -> dict | None:
    """The tested trip from a pickup whose name starts with `pickup` to an airport code or a named drop-off."""
    for t in rows:
        if t["pickup"].startswith(pickup) and (t["to"] == to or (isinstance(t["to"], dict) and t["to"]["name"] == to)):
            return t
    return None


def check() -> str:
    import data
    from app.domain.catalog import Catalog
    cat = Catalog.from_module(data)
    rows = trips()
    ours, alone, new = accuracy(cat, rows, site_cents), accuracy(cat, rows), unseen(cat, rows)
    line = lambda a: (f"{a['mean']:.1f}% on average (median {a['median']:.1f}%), within 10% on {a['within10']:.0f}%, "  # noqa: E731
                      f"within 15% on {a['within15']:.0f}%, at most {a['max']:.0f}%")
    out = [f"{len(rows)} tested trips, each at Uber's typical price (Sunday plus the region's rush uplift).",
           f"- Our price there (the area's level): {line(ours)}.",
           f"- On towns it never saw (each tested town with its own readings left out, {new['count']} Sunday trips to an "
           f"airport or Manhattan): {line(new)}.",
           f"- The formula alone: {line(alone)}.", "",
           "| From | To | Road miles | Tolls | Uber Sunday | Uber rush | Uber typical | Ours | Gap | Formula alone |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for t in rows:
        s, f = site_cents(cat, t), formula_cents(cat, t)
        out.append(f"| {t['pickup']} | {drop_off(t)} | {t['road_miles']:.1f} | ${t['tolls_cents'] / 100:,.2f} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['calm']) or '-'} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['rush']) or '-'} | ${t['price_cents'] / 100:,.0f} | "
                   f"${s / 100:,.0f} | {(s - t['price_cents']) / t['price_cents'] * 100:+.0f}% | ${f / 100:,.0f} |")
    return "\n".join(out)


def write(doc: dict) -> None:
    """One trip per line, so a change shows as a changed line."""
    trips = doc["trips"]
    lines = ["{", f' "about": {json.dumps(doc["about"], ensure_ascii=False)},', f' "gaps": {json.dumps(doc["gaps"])},',
             ' "trips": [']
    lines += [f"  {json.dumps(t, ensure_ascii=False)}{',' if i < len(trips) - 1 else ''}" for i, t in enumerate(trips)]
    lines += [" ]", "}"]
    FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--csv", help="also write a spreadsheet of every tested trip and its price")
    ap.add_argument("--check", action="store_true", help="only show the formula beside each trip's price")
    args = ap.parse_args()
    if args.check:
        print(check())
        return
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    trips = sorted(doc["trips"], key=lambda t: (region(t), t["pickup"], kind(t), drop_off(t)))
    doc["gaps"] = gaps(trips)
    for t in trips:
        t["price_cents"], t["how"] = typical(t, doc["gaps"])
    doc["trips"] = trips
    write(doc)
    print(f"{len(trips)} tested trips at their typical price; Uber's rush over calm price, on the trips read both ways "
          f"(the region's, over all its trips, sets the uplift):")
    for k, v in doc["gaps"].items():
        print(f"  {k:28} x{v['rush_over_calm']:.2f}  ({v['trips']} trips)")
    if args.csv:
        import data
        from app.domain.catalog import Catalog
        cat = Catalog.from_module(data)
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["pickup", "drop-off", "road miles", "tolls $", "Uber Sunday $", "Uber rush $", "Uber typical $",
                        "worked out from", "our price $", "formula alone $", "Uber showed no car"])
            for t in trips:
                w.writerow([t["pickup"], drop_off(t), t["road_miles"], t["tolls_cents"] / 100,
                            " / ".join(f"{x:.0f}" for x in t["calm"]), " / ".join(f"{x:.0f}" for x in t["rush"]),
                            round(t["price_cents"] / 100), t["how"], site_cents(cat, t) // 100,
                            formula_cents(cat, t) // 100, "yes" if t["no_car"] else ""])


if __name__ == "__main__":
    main()
