#!/usr/bin/env python3
"""The tested trips: every trip the owner read Uber Premier SUV prices on, each at Uber's typical price — its Sunday
price plus the region's average rush-hour uplift, halfway between calm and rush (benchmarks/tested_trips.json) — and
what the site charges there (rates.market_cents).

    python3 tools/tested_trips.py              # work out each trip's typical price and write it into the file
    python3 tools/tested_trips.py --csv FILE   # and a spreadsheet of every tested trip, its typical price and ours
    python3 tools/tested_trips.py --check      # our price beside each trip's typical price, and on towns never read

Why Sunday: on a Sunday morning the same trip from two towns a few miles apart differs by about 10%; at rush hour by
13-20%, because Uber prices each pickup by how busy it is that minute. So a trip's typical price is its Sunday
reading (the median, if read more than once) x (1 + gap) / 2, the gap being Uber's rush price over its calm one on
the trips read both ways in the region (New Jersey; New York and Connecticut). A trip with no Sunday reading takes
its pre-dawn one ("night", a weekday at about 3 am, as calm) in its place, less the region's pre-dawn premium: Uber's
pre-dawn price over its Sunday one on the trips read both times, where at least PAIRS were (New York and Connecticut:
about 8%, few cars about at that hour); else none (New Jersey: against the Sunday readings around them, its pre-dawn
prices come out the same). A pre-dawn reading never replaces a Sunday one: at 3 am a far-out town can cost two or
three times its Sunday price. A trip read only at rush hour is taken back to Sunday by the gap, and counts less on
the site (PRICING["tested_trips"]["rush_only_weight"]). The gap applies to the fare, not the tolls. Whole cents: the
site rounds its own prices.

To add readings (another day or hour): put them in the trip's "calm", "rush" or "night" list, or add a trip with its
road miles and tolls, and run this again; the site's prices follow, around the new readings only. A no-car reading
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
PAIRS = 5                      # trips read both on a Sunday and before dawn, before a region's premium counts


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


def premiums(trips: list) -> dict:
    """Uber's pre-dawn price over its Sunday one, by region: the median over the trips read both times (the fares,
    tolls aside) where at least PAIRS were, else 1 — nothing taken off."""
    seen: dict = {}
    for t in trips:
        if t["calm"] and t.get("night"):
            tolls = t["tolls_cents"] / 100
            seen.setdefault(region(t), []).append(fare(t["night"], tolls) / fare(t["calm"], tolls))
    out = {}
    for reg in ("NJ", "NY/CT"):
        v = seen.get(reg, [])
        out[reg] = {"over_sunday": round(statistics.median(v), 3) if len(v) >= PAIRS else 1.0, "trips": len(v)}
    return out


def calm_fare(trip: dict, n: dict) -> tuple[float, str] | None:
    """The trip's calm fare on Sunday's terms, tolls aside, and what it came from: its Sunday reading; else its
    pre-dawn one less the region's pre-dawn premium (premiums); else None."""
    tolls = trip["tolls_cents"] / 100
    if trip["calm"]:
        return fare(trip["calm"], tolls), "Sunday"
    if trip.get("night"):
        return fare(trip["night"], tolls) / n[region(trip)]["over_sunday"], "pre-dawn"
    return None


def gaps(trips: list, n: dict | None = None) -> dict:
    """Uber's rush price over its calm one (calm_fare), on the trips read both ways, by region and kind of trip."""
    n = n if n is not None else premiums(trips)
    seen: dict = {}
    for t in trips:
        calm = calm_fare(t, n)
        if calm and t["rush"]:
            seen.setdefault(f"{region(t)} to {kind(t)}", []).append(fare(t["rush"], t["tolls_cents"] / 100) / calm[0])
    out = {k: {"rush_over_calm": round(statistics.median(v), 3), "trips": len(v)} for k, v in sorted(seen.items())}
    for reg in ("NJ", "NY/CT"):
        every = [x for k, v in seen.items() if k.startswith(reg + " ") for x in v]
        if every:
            out[f"{reg} to anywhere"] = {"rush_over_calm": round(statistics.median(every), 3), "trips": len(every)}
    return out


def typical(trip: dict, g: dict, n: dict) -> tuple[int, str]:
    """(Uber's typical price in cents, how it was worked out): the calm reading on Sunday's terms (calm_fare) plus
    the region's average rush uplift; a trip read only at rush hour taken back to Sunday by the region's gap first."""
    tolls = trip["tolls_cents"] / 100
    gap = g[f"{region(trip)} to anywhere"]["rush_over_calm"]
    uplift = (1 + gap) / 2
    calm = calm_fare(trip, n)
    if calm is None:
        f, how = fare(trip["rush"], tolls) / gap * uplift, "rush hour only"
    elif calm[1] == "Sunday":
        f, how = calm[0] * uplift, f"Sunday +{(uplift - 1) * 100:.0f}%"
    else:
        f = calm[0] * uplift
        how = f"pre-dawn {(uplift / n[region(trip)]['over_sunday'] - 1) * 100:+.0f}%"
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


def uber_cents(cat, trip: dict) -> int:
    """Our copy of Uber's typical price for the trip (rates.uber_cents), rounded up to $5: what the readings check."""
    from app.domain import rates
    return rates.up5(rates.uber_cents(cat, places(cat, trip), trip["road_miles"], trip["tolls_cents"]))


def site_cents(cat, trip: dict) -> int:
    """What the site charges for the trip, on the trip's own road miles and tolls: rates.market_cents, rounded up to
    $5."""
    from app.domain import rates
    return rates.up5(rates.market_cents(cat, places(cat, trip), trip["road_miles"], trip["tolls_cents"]))


def _summary(gaps: list) -> dict:
    return {"count": len(gaps), "mean": statistics.mean(gaps), "median": statistics.median(gaps),
            "within10": sum(g <= 10 for g in gaps) / len(gaps) * 100,
            "within15": sum(g <= 15 for g in gaps) / len(gaps) * 100, "max": max(gaps)}


def accuracy(cat, rows: list | None = None, price=formula_cents) -> dict:
    """How far `price` (the formula alone by default; uber_cents for our whole copy of Uber's price) is from each tested trip's typical
    price, in percent of it."""
    rows = rows if rows is not None else trips()
    return _summary([abs(price(cat, t) - t["price_cents"]) / t["price_cents"] * 100 for t in rows])


def unseen(cat, rows: list | None = None) -> dict:
    """Our copy of Uber's price on towns it never saw: each tested town priced with its own readings left out (every other reading
    counting as usual), beside its typical price. Trips to an airport or Manhattan read calm, on a Sunday or before
    dawn: the steady ones."""
    from dataclasses import replace
    rows = rows if rows is not None else trips()
    cfg = cat.params["tested_trips"]
    gaps = []
    for here in sorted({(t["lat"], t["lon"]) for t in rows}):
        rest = tuple(t for t in cfg["trips"] if (t["lat"], t["lon"]) != here)
        without = replace(cat, params={**cat.params, "tested_trips": {**cfg, "trips": rest}})
        for t in rows:
            if (t["lat"], t["lon"]) == here and (t["calm"] or t.get("night")) and kind(t) != "elsewhere":
                gaps.append(abs(uber_cents(without, t) - t["price_cents"]) / t["price_cents"] * 100)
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
    ours, alone, new = accuracy(cat, rows, uber_cents), accuracy(cat, rows), unseen(cat, rows)
    line = lambda a: (f"{a['mean']:.1f}% on average (median {a['median']:.1f}%), within 10% on {a['within10']:.0f}%, "  # noqa: E731
                      f"within 15% on {a['within15']:.0f}%, at most {a['max']:.0f}%")
    out = [f"{len(rows)} tested trips, each at Uber's typical price (Sunday, or pre-dawn in its place, plus the "
           f"region's rush uplift).",
           f"- Our copy of Uber's price there (the area's level): {line(ours)}.",
           f"- On towns it never saw (each tested town with its own readings left out, {new['count']} trips to an "
           f"airport or Manhattan read on a Sunday or before dawn): {line(new)}.",
           f"- The formula alone: {line(alone)}.", "",
           f"Ours: what the site charges on the plan in use, {cat.params['plan']}.", "",
           "| From | To | Road miles | Tolls | Uber Sunday | Uber rush | Uber pre-dawn | Uber typical | Our copy of it | "
           "Ours | Ours over Uber | Formula alone |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in rows:
        s, f = site_cents(cat, t), formula_cents(cat, t)
        out.append(f"| {t['pickup']} | {drop_off(t)} | {t['road_miles']:.1f} | ${t['tolls_cents'] / 100:,.2f} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['calm']) or '-'} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t['rush']) or '-'} | "
                   f"{' / '.join(f'${x:,.0f}' for x in t.get('night', [])) or '-'} | ${t['price_cents'] / 100:,.0f} | "
                   f"${uber_cents(cat, t) / 100:,.0f} | ${s / 100:,.0f} | {(s - t['price_cents']) / t['price_cents'] * 100:+.0f}% | ${f / 100:,.0f} |")
    return "\n".join(out)


def write(doc: dict) -> None:
    """One trip per line, so a change shows as a changed line."""
    trips = doc["trips"]
    lines = ["{", f' "about": {json.dumps(doc["about"], ensure_ascii=False)},', f' "gaps": {json.dumps(doc["gaps"])},',
             f' "pre_dawn": {json.dumps(doc["pre_dawn"])},', ' "trips": [']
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
    doc["pre_dawn"] = premiums(trips)
    doc["gaps"] = gaps(trips, doc["pre_dawn"])
    for t in trips:
        t["price_cents"], t["how"] = typical(t, doc["gaps"], doc["pre_dawn"])
    doc["trips"] = trips
    write(doc)
    print(f"{len(trips)} tested trips at their typical price; Uber's rush over calm price, on the trips read both ways "
          f"(the region's, over all its trips, sets the uplift):")
    for k, v in doc["gaps"].items():
        print(f"  {k:28} x{v['rush_over_calm']:.2f}  ({v['trips']} trips)")
    print("Uber's pre-dawn over Sunday price, on the trips read both times (taken off a pre-dawn reading where a "
          f"region had at least {PAIRS}):")
    for k, v in doc["pre_dawn"].items():
        print(f"  {k:28} x{v['over_sunday']:.2f}  ({v['trips']} trips)")
    if args.csv:
        import data
        from app.domain.catalog import Catalog
        cat = Catalog.from_module(data)
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["pickup", "drop-off", "road miles", "tolls $", "Uber Sunday $", "Uber rush $",
                        "Uber pre-dawn $", "Uber typical $", "worked out from", "our price $", "formula alone $",
                        "Uber showed no car"])
            for t in trips:
                w.writerow([t["pickup"], drop_off(t), t["road_miles"], t["tolls_cents"] / 100,
                            " / ".join(f"{x:.0f}" for x in t["calm"]), " / ".join(f"{x:.0f}" for x in t["rush"]),
                            " / ".join(f"{x:.0f}" for x in t.get("night", [])),
                            round(t["price_cents"] / 100), t["how"], site_cents(cat, t) // 100,
                            formula_cents(cat, t) // 100, "yes" if t["no_car"] else ""])


if __name__ == "__main__":
    main()
