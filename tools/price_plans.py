#!/usr/bin/env python3
"""Every price plan side by side, and how one trip's price is built. docs/PRICING.md explains the plans.

    python3 tools/price_plans.py                                   # the usual trips under every plan
    python3 tools/price_plans.py --trip "Greenwich, CT" jfk        # one trip: each step, then every plan
    python3 tools/price_plans.py --write                           # write docs/PRICE-PLANS.md

A place is an airport or county code (jfk, bergen), or a town as a client types it. Prices are what clients pay today,
all-in, 1-2 guests / 3-6 guests, from the code that prices live quotes. Changing the plan in use is one word in
data.py, PRICING["plan"], then a deploy.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.domain import points, rates, towns  # noqa: E402
from app.domain.catalog import Catalog, Place, get_catalog  # noqa: E402

FILE = ROOT / "docs" / "PRICE-PLANS.md"
KEY = points.signing_key("price plans")        # its codes only price a journey here
GROUPS = {"unread": "New York City to or from Newark, JFK and LaGuardia; New Jersey to or from LaGuardia",
          "shore": "The Jersey Shore",
          "new_jersey": "The rest of New Jersey, and Pennsylvania",
          "elsewhere": "Long Island, Westchester, the Hudson Valley, Connecticut, and within the city"}
TRIPS = (("Montclair, NJ", "ewr"), ("Montclair, NJ", "jfk"), ("Hackensack, NJ", "jfk"), ("Princeton, NJ", "jfk"),
         ("Princeton, NJ", "manhattan"), ("Morristown, NJ", "manhattan"), ("Summit, NJ", "lga"), ("ewr", "jfk"),
         ("Red Bank, NJ", "ewr"), ("Red Bank, NJ", "jfk"), ("Atlantic City, NJ", "manhattan"),
         ("Garden City, NY", "manhattan"), ("Huntington, NY", "jfk"), ("Southampton, NY", "jfk"),
         ("lga", "Southampton, NY"), ("East Hampton, NY", "manhattan"), ("White Plains, NY", "manhattan"),
         ("White Plains, NY", "jfk"), ("Greenwich, CT", "manhattan"), ("Greenwich, CT", "jfk"),
         ("Westport, CT", "manhattan"), ("New Haven, CT", "jfk"), ("Huntington, NY", "Greenwich, CT"),
         ("lga", "jfk"), ("brooklyn", "jfk"), ("queens", "ewr"),
         ("ewr", "manhattan"), ("jfk", "manhattan"), ("lga", "manhattan"))


def place(cat: Catalog, typed: str) -> Place:
    """The place a code names, or the one the address box takes for what is typed."""
    if typed in cat.places:
        return cat.places[typed]
    found = [x for x in towns.search(cat, typed, KEY)["suggestions"] if x["sure"]]
    if not found:
        raise SystemExit(f"Not one place we know: {typed!r}. A town needs its state, like \"Summit, NJ\".")
    return cat.places[found[0]["code"]]


def money(cents: float) -> str:
    return f"${cents / 100:,.0f}"


def pair(cat: Catalog, a: Place, b: Place) -> str:
    est = rates.journey(cat, a, b)
    return f"{money(est.small_party_cents)} / {money(est.cents)}"


def label(cat: Catalog, text: str) -> str:
    return cat.places[text].short if text in cat.places else text


def explain(cat: Catalog, start: str, end: str) -> str:
    """One trip, step by step, under the plan in use; then under every plan."""
    a, b = place(cat, start), place(cat, end)
    ends, miles = (a, b), rates.road_miles(cat, a, b)
    tolls = rates.trip_tolls_cents(cat, ends)
    uber, elite = (f(cat, ends, miles, tolls) for f in (rates.uber_cents, rates.elite_cents))
    at, group, share = rates.position(cat, ends), rates.plan_group(cat, ends), cat.params["sedan_share"]
    out = [f"{label(cat, start)} to {label(cat, end)}: {miles:.1f} road miles, {money(tolls)} in tolls",
           f"  Uber's Premier SUV, typical, before a tip      {money(uber)}   (its sedan {money(uber * share)})",
           f"  Elite Rides NJ, its sedan's fare / {share:g}         {money(elite)}   (its sedan {money(elite * share)})",
           f"  Plan \"{cat.params['plan']}\", {GROUPS[group]}: position {at:g}",
           f"  3-6 guests: {money(uber)} + {at:g} x ({money(elite)} - {money(uber)}), at least "
           f"{money(rates.minimum_cents(cat))}, up to the next $5 = {money(rates.journey(cat, a, b).cents)}",
           f"  1-2 guests: {share:.0%} of that = {money(rates.journey(cat, a, b).small_party_cents)}", "",
           "  1-2 / 3-6 guests under every plan:"]
    out += [f"    {name:10} {pair(cat.on_plan(name), a, b)}" + ("   <- in use" if name == cat.params["plan"] else "")
            for name in cat.params["plans"]]
    return "\n".join(out)


def table(cat: Catalog) -> str:
    """The usual trips under every plan, as a page of the docs."""
    plans, used = cat.params["plans"], cat.params["plan"]
    names = [used] + [n for n in plans if n != used]
    head = [f"{n} (in use)" if n == used else n for n in names]
    out = ["# The price plans, side by side", "",
           "Written by `python3 tools/price_plans.py --write` from the code that prices live quotes; "
           "tests/test_price_plans.py fails when it is out of date. What the plans are and why: [PRICING.md](PRICING.md).",
           "", "## Where each plan sits", "", "0 is Uber's price, 1 is Elite Rides NJ's, 0.5 halfway.", "",
           "| Journeys | " + " | ".join(head) + " |", "|---" * (len(names) + 1) + "|"]
    out += [f"| {words} | " + " | ".join(f"{plans[n][group]:g}" for n in names) + " |" for group, words in GROUPS.items()]
    out += ["", "## What clients would pay", "",
            "One way, either way round, tolls and tip included: 1–2 guests / 3–6 guests. Uber is its Premier SUV's "
            "typical price before a tip; Elite is its sedan's price ÷ "
            f"{cat.params['sedan_share']:g}, which puts it on an SUV's footing.", "",
            "| Trip | Uber | Elite | " + " | ".join(head) + " |", "|---" * (len(names) + 3) + "|"]
    for start, end in TRIPS:
        a, b = place(cat, start), place(cat, end)
        miles, tolls = rates.road_miles(cat, a, b), rates.trip_tolls_cents(cat, (a, b))
        fixed = [money(f(cat, (a, b), miles, tolls)) for f in (rates.uber_cents, rates.elite_cents)]
        out.append(f"| {label(cat, start)} – {label(cat, end)} | " + " | ".join(fixed) + " | "
                   + " | ".join(pair(cat.on_plan(n), a, b) for n in names) + " |")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trip", nargs=2, metavar=("FROM", "TO"), help="show how one trip's price is built")
    ap.add_argument("--write", action="store_true", help=f"write {FILE.relative_to(ROOT)}")
    args = ap.parse_args()
    cat = get_catalog()
    if args.trip:
        print(explain(cat, *args.trip))
    elif args.write:
        FILE.write_text(table(cat), encoding="utf-8")
        print(f"wrote {FILE.relative_to(ROOT)}")
    else:
        print(table(cat))


if __name__ == "__main__":
    main()
