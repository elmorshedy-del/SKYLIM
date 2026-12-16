#!/usr/bin/env python3
"""The tested trips: every trip the owner read Uber Premier SUV prices on, and what the site charges for each —
halfway between Uber's calm price and its rush-hour price (benchmarks/tested_trips.json, rates.tested_cents).

    python3 tools/tested_trips.py              # work out each trip's halfway price and write it into the file
    python3 tools/tested_trips.py --csv FILE   # and a spreadsheet of every tested trip with its price
    python3 tools/tested_trips.py --check      # the formula beside each trip's price: how close it sits

A trip read both calm and at rush costs the average of the two (the median of each when read more than once). A trip
read only one way gets the other side from Uber's measured gap for that kind of trip: rush over calm on the trips read
both ways, from New Jersey or from New York and Connecticut, to Manhattan, JFK or LaGuardia, Newark or Philadelphia,
or elsewhere (a kind never read both ways takes its region's gap over all its trips). The gap applies to the fare,
not the tolls. Rounded up to $5, as every fare is.

To add readings (another day or hour): put them in the trip's "calm" or "rush" list, or add a trip with its road
miles and tolls, and run this again. A no-car reading ("no_car") is a price Uber showed with no car available.

The site charges a tested trip's price from anywhere in its town (rates.tested_cents); every other journey is the
formula (rates.tariff_cents), and --check shows how far the formula alone is from each trip's price: the formula's
accuracy on the trips it was fitted to. On a town it never saw it does less well (data.PRICING says how much).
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


def halfway(trip: dict, g: dict) -> tuple[int, str]:
    """(the price in cents, how it was worked out)"""
    tolls = trip["tolls_cents"] / 100
    gap = (g.get(f"{region(trip)} to {kind(trip)}") or g[f"{region(trip)} to anywhere"])["rush_over_calm"]
    if trip["calm"] and trip["rush"]:
        f, how = (fare(trip["calm"], tolls) + fare(trip["rush"], tolls)) / 2, "calm and rush"
    elif trip["calm"]:
        f, how = fare(trip["calm"], tolls) * (1 + gap) / 2, "calm only"
    else:
        f, how = fare(trip["rush"], tolls) * (1 + 1 / gap) / 2, "rush only"
    return int(math.ceil(round((f + tolls) * 100) / 500) * 500), how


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
    """The formula alone on the trip's own road miles and tolls, rounded up to $5 (what the trip would cost if it
    weren't tested)."""
    from app.domain import rates
    return rates.up5(rates.tariff_cents(cat, places(cat, trip), trip["road_miles"]) + trip["tolls_cents"])


def accuracy(cat, rows: list | None = None) -> dict:
    """How far the formula alone is from each tested trip's price, in percent of the trip's price."""
    rows = rows if rows is not None else trips()
    gaps = [abs(formula_cents(cat, t) - t["price_cents"]) / t["price_cents"] * 100 for t in rows]
    return {"count": len(rows), "mean": statistics.mean(gaps), "median": statistics.median(gaps),
            "within10": sum(g <= 10 for g in gaps) / len(gaps) * 100,
            "within15": sum(g <= 15 for g in gaps) / len(gaps) * 100, "max": max(gaps)}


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
    acc = accuracy(cat, rows)
    out = [f"{acc['count']} tested trips; the formula alone is {acc['mean']:.1f}% from their price on average "
           f"(median {acc['median']:.1f}%), within 10% on {acc['within10']:.0f}%, within 15% on {acc['within15']:.0f}%, "
           f"at most {acc['max']:.0f}%.", "",
           "| From | To | Road miles | Tolls | Uber calm | Uber rush | Price | Formula alone | Gap |",
           "|---|---|---|---|---|---|---|---|---|"]
    for t in rows:
        f = formula_cents(cat, t)
        out.append(f"| {t['pickup']} | {drop_off(t)} | {t['road_miles']:.1f} | ${t['tolls_cents'] / 100:,.2f} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['calm']) or '-'} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['rush']) or '-'} | ${t['price_cents'] / 100:,.0f} | "
                   f"${f / 100:,.0f} | {(f - t['price_cents']) / t['price_cents'] * 100:+.0f}% |")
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
        t["price_cents"], t["how"] = halfway(t, doc["gaps"])
    doc["trips"] = trips
    write(doc)
    print(f"{len(trips)} tested trips priced; Uber's rush over calm price, on the trips read both ways:")
    for k, v in doc["gaps"].items():
        print(f"  {k:28} x{v['rush_over_calm']:.2f}  ({v['trips']} trips)")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["pickup", "drop-off", "road miles", "tolls $", "Uber calm $", "Uber rush $", "site price $",
                        "worked out from", "Uber showed no car"])
            for t in trips:
                w.writerow([t["pickup"], drop_off(t), t["road_miles"], t["tolls_cents"] / 100,
                            " / ".join(f"{x:.0f}" for x in t["calm"]), " / ".join(f"{x:.0f}" for x in t["rush"]),
                            t["price_cents"] // 100, t["how"], "yes" if t["no_car"] else ""])


if __name__ == "__main__":
    main()
