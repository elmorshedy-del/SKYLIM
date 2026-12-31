#!/usr/bin/env python3
"""Pricing plan for owner review: every price before and after the area pricing (the formula, times the level Uber
Premier SUV's typical price sits at around each town — its Sunday price, or its pre-dawn one where none was read, plus
the region's rush-hour uplift), from the same code that prices live quotes and the website.

    python3 tools/rate_model.py            # print the plan
    python3 tools/rate_model.py --write    # write pricing-proposal.md

The rules are in data.PRICING (the formula and the introductory offer); this plan, the website and live quotes
change together. "Before" is benchmarks/prices_before_premier_suv.json: every route, each direction, priced by the
previous formula and its cost floor (2026-12-08, the owner's one-formula draft), kept so the change can be read route
by route. The tested trips and how close the site sits to them: tools/tested_trips.py.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import data  # noqa: E402
from app.config import LOCAL_TZ  # noqa: E402
from app.domain import pricing, rates  # noqa: E402
from app.domain.catalog import Catalog  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import price_plans  # noqa: E402
import tested_trips  # noqa: E402

BEFORE = ROOT / "benchmarks" / "prices_before_premier_suv.json"
CITY = ["manhattan", "jfk", "lga"]
REGIONS = ["New Jersey", "Long Island", "Westchester & Hudson Valley", "Connecticut"]
# The plan's examples: (tested pickup, as named in the plan, drop-offs), the Princeton area first.
EXAMPLES = (("Nassau Inn", "Princeton", ("jfk", "Penn Station", "ewr")),
            ("Princeton Junction", "Princeton Junction", ("jfk", "Penn Station", "ewr")),
            ("Princeton Forrestal", "Plainsboro", ("jfk", "Penn Station", "ewr")),
            ("Quaker Bridge", "Lawrenceville", ("jfk", "Penn Station", "ewr")),
            ("Brunswick Square", "East Brunswick", ("jfk",)),
            ("Paterson", "Paterson", ("jfk",)),
            ("Hyatt Regency Morristown", "Morristown", ("jfk", "ewr")),
            ("White Plains", "White Plains", ("jfk", "lga")),
            ("Garden City", "Garden City", ("jfk",)),
            ("Stamford", "Stamford", ("lga",)))


def money(c: int | float | None) -> str:
    return "on request" if c is None else f"${c / 100:,.0f}"


def cents2(c: float) -> str:
    return f"${c / 100:,.2f}"


def pct(a: float, b: float) -> str:
    return f"{(a - b) / b * 100:+.0f}%"


class Model:
    """Every route's price now, beside its price before."""

    def __init__(self):
        self.cat = cat = Catalog.from_module(data)
        self.p = cat.params
        self.places = cat.places
        self.during = dt.datetime(2026, 12, 15, 12, tzinfo=LOCAL_TZ)        # while the introductory offer runs
        self.before = json.loads(BEFORE.read_text())
        self.limit = self.p["max_committed_min_for_instant_price"]

    def name(self, code: str) -> str:
        return self.places[code].short

    def online(self, a: str, b: str) -> bool:
        """Booked online today: a licence switched on covers it (pricing.licensed)."""
        return pricing.licensed(self.cat, pricing.route_class(self.cat, a, b))

    def now(self, a: str, b: str) -> dict:
        """The route's price now, as the site prices it (the pricing module's rules), with its estimate beside."""
        e = rates.journey(self.cat, self.places[a], self.places[b])
        instant = not pricing.quoted_personally(self.cat, e)
        fare = pricing.with_offer(self.cat, e.cents, self.during)
        return {"est": e, "list": fare.list_cents if instant else None, "today": fare.cents if instant else None,
                "offer": fare.offer if instant else None, "tolls": e.tolls_cents}

    def then(self, a: str, b: str) -> dict:
        r = self.before["routes"].get(f"{a}>{b}")
        if not r:
            return {"list": None, "today": None, "rule": None}
        return {"list": r["list_cents"] if r["instant"] else None, "today": r["today_cents"] if r["instant"] else None,
                "rule": r.get("rule")}

    def routes(self):
        """Every journey, each direction on its own (one price both ways now; before, an airport pickup could cost
        more than the drop-off)."""
        for a in self.places:
            for b in self.places:
                if a != b:
                    yield a, b


def dollars(c: int | float) -> str:
    return f"${c / 100:,.2f}".replace(".00", "")


def tariff_line(cat: Catalog, r: dict) -> str:
    """One region's tariff in words."""
    first = r.get("first_miles")
    miles = (f"{dollars(r['per_mile_cents'])} a road mile for the first {first} miles and "
             f"{dollars(r['per_mile_after_cents'])} after" if first else f"{dollars(r['per_mile_cents'])} a road mile")
    airports = ", ".join(f"{dollars(c)} {cat.places[code].short}" for code, c in r.get("airport_cents", {}).items())
    return f"{dollars(r['base_cents'])} + {miles}" + (f", + {airports} for a trip to or from that airport" if airports
                                                     else ", nothing added for an airport")


def plan() -> str:
    m = Model()
    p, t, cat = m.p, m.p["tariff"], m.cat
    trips = tested_trips.trips()
    alone = tested_trips.accuracy(cat, trips)
    ours = tested_trips.accuracy(cat, trips, tested_trips.uber_cents)
    new = tested_trips.unseen(cat, trips)
    share, elite, plans = p["sedan_share"], p["elite"], p["plans"]
    spots = "; ".join(f"{words} {plans[p['plan']][group]:g}" for group, words in price_plans.GROUPS.items())
    gap = json.loads(tested_trips.FILE.read_text(encoding="utf-8"))["gaps"]
    uplift = {reg: ((1 + gap[f"{reg} to anywhere"]["rush_over_calm"]) / 2 - 1) * 100 for reg in ("NJ", "NY/CT")}
    tested = p["tested_trips"]
    spread = tested["spread_mi"]
    kinds = {"jfk": "JFK or LaGuardia", "ewr": "Newark airport", "phl": "Philadelphia airport", "manhattan": "Manhattan"}
    regions = {"nj": "New Jersey", "ny_ct": "New York and Connecticut"}
    order = list(kinds)
    corrected = "; ".join(f"to {kinds.get(k, k)} from {regions[reg]} x {math.exp(v):.2f}"
                          for (k, reg), v in sorted(rates.area_map(cat).prior.items(),
                                                    key=lambda kv: (kv[0][1], order.index(kv[0][0])
                                                                    if kv[0][0] in order else len(order))))
    minute = [f"{label} ${tested_trips.find(trips, town, 'jfk')['rush'][0]:,.0f}"
              for town, label in (("Princeton Junction", "Princeton Junction"), ("Quaker Bridge", "Lawrenceville"),
                                  ("Princeton Forrestal", "Plainsboro"))]
    same_minute = ", ".join(minute[:-1]) + " and " + minute[-1]
    shore = ", ".join(m.places[code].short for code in t["shore_counties"])
    offer_cfg = p["introductory"]
    hour = pricing.hourly_fare(m.cat, m.during)
    ends = dt.datetime.strptime(offer_cfg["ends_local"], "%Y-%m-%dT%H:%M")
    status = ("**Approved** — prices are firm." if p["approved"] else
              "**Awaiting owner approval** — the site shows prices as estimates until `PRICING['approved']` is True.")

    rows = []
    for a, b in m.routes():
        if not m.online(a, b):
            continue
        now, then = m.now(a, b), m.then(a, b)
        if now["list"] is None or then["list"] is None:
            continue
        rows.append((a, b, now, then))
    changes = [now["list"] / then["list"] - 1 for _, _, now, then in rows]
    up = sum(c > 0.0005 for c in changes)
    down = sum(c < -0.0005 for c in changes)
    pay_now = [now["today"] / then["today"] - 1 for _, _, now, then in rows]
    pickups = len({(x["lat"], x["lon"]) for x in trips})
    readings = sum(len(x["calm"]) + len(x["rush"]) + len(x.get("night", [])) for x in trips)
    dawn = json.loads(tested_trips.FILE.read_text(encoding="utf-8"))["pre_dawn"]
    premium = {reg: (v["over_sunday"] - 1) * 100 for reg, v in dawn.items()}

    out = [
        "# Pricing plan — Celeste Luxury Limo", "",
        f"Version `{p['version']}`. {status}", "",
        "## 1. How every price is set", "",
        "In the server's quote code (`app/domain/rates.py`), for every route and every exact address. One price at any "
        "hour, any day, the same both ways, all-in: a place between two fixed prices, Uber's and those of Elite Rides NJ, "
        "the company closest to ours. The reasons, the evidence and every decision: docs/PRICING.md. Every plan side by "
        "side: docs/PRICE-PLANS.md.", "",
        f"**Price = Uber + position × (Elite − Uber)**, rounded up to the next $5. The plan in use, `{p['plan']}`, sets "
        f"the position, from 0 (Uber) to 1 (Elite): {spots}. 1–2 guests with up to "
        f"{p['small_party']['max_large_bags']} large bags pay {share:.0%} of it, in the same car, as Uber's sedan "
        "stands to its SUV." if p.get("small_party") else "", "",
        "**Elite's price:** its sedan's, "
        f"{elite['tip']:g} × ({dollars(elite['base_cents'])} + {dollars(elite['per_mile_cents'])} a road mile + tolls + "
        "the airport's fee), or its set fare between an airport and Manhattan, ÷ "
        f"{share:g} to stand beside an SUV (`benchmarks/elite_rides_nj.json`).", "",
        "**Uber's price** is its Premier SUV's typical one: its Sunday-morning price (the steadiest) plus the "
        f"region's average rush-hour uplift, +{uplift['NJ']:.0f}% in New Jersey and +{uplift['NY/CT']:.0f}% in New "
        "York and Connecticut — halfway between calm and rush on the trips read both ways, on the fare and not the "
        "tolls. Where a trip has no Sunday price, its pre-dawn one stands in: the same as Sunday's in New Jersey "
        f"(against the Sunday prices around them), {premium['NY/CT']:.0f}% higher in New York and Connecticut (on "
        f"{dawn['NY/CT']['trips']} trips read both times: few cars are about at 3 am), which comes off. From "
        f"{readings} prices the owner read off the Uber app (Sunday December 13, 2026 in the morning, calm; Tuesday "
        "December 15 at 5:30-6 pm, rush; Wednesday December 16 at 3:15-3:30 am, pre-dawn; before promotions and tip): "
        f"{len(trips)} trips from {pickups} pickups in New Jersey, on Long Island, in Westchester and in Connecticut "
        "to Penn Station, JFK, LaGuardia, Newark and Philadelphia airport, and across New Jersey.", "",
        "**Uber's price = the formula x the area's level + the journey's tolls.**", "",
        "1. **The formula:** in New Jersey and Pennsylvania (and between two airports) "
        f"{tariff_line(cat, t['nj'])}; in New York, the city included, and Connecticut "
        f"{tariff_line(cat, t['ny_ct'])}. Passenger road miles, the journey itself (Google's for an exact "
        f"address). x {t['manhattan_factor']:g} where any place is in Manhattan and neither end is a commercial "
        f"airport; x {t['shore_factor']:g} where any place of the journey is on the Jersey Shore ({shore}), "
        "inside the area's level where one applies.",
        "2. **The area's level** (`benchmarks/tested_trips.json`, `tools/tested_trips.py`): between a town in New "
        "Jersey, New York outside the city or Connecticut (an exact address, or a whole county at its center) and an "
        "airport or Manhattan, either way, the formula is multiplied by the level Uber's typical price sits at around "
        "that town for that kind of trip (JFK and LaGuardia together; Newark; Philadelphia airport; Manhattan): the "
        "typical price, tolls aside, over the formula, on the trips read nearby. A trip read at the door counts "
        f"fully, {spread:g} miles away about {math.exp(-0.5) * 100:.0f}%, {2 * spread:g} miles "
        f"{math.exp(-2) * 100:.0f}%, past {3 * spread:g} miles not at all; a trip read only at rush hour counts "
        f"{tested['rush_only_weight'] * 100:.0f}%; a trip more than {tested['off_tolerance'] * 100:.0f}% out of "
        "line with the trips read around it counts in proportion less. Why: Uber prices each pickup by how busy it is "
        f"that minute — in the same minute on December 15 it read {same_minute} to JFK. So one area pays about the "
        "same per mile and the price moves smoothly from town to town with the miles, never a jump at a town line. "
        "The formula corrected by that kind of trip's average level in the region always counts as much as "
        f"{tested['formula_weight'] * 100:.0f}% of a trip read at the door, so far from every reading it decides: "
        f"{corrected}. Every other journey (between two addresses, within the city, other airports): the formula.",
        f"   How close our copy is to Uber's typical price: at the {ours['count']} tested trips it is "
        f"{ours['mean']:.0f}% away on average (median {ours['median']:.0f}%), within 10% on {ours['within10']:.0f}% "
        f"and within 15% on {ours['within15']:.0f}%; on towns it never saw (each tested town priced with its own "
        f"readings left out, {new['count']} trips read on a Sunday or before dawn) {new['mean']:.0f}% (median "
        f"{new['median']:.0f}%), within "
        f"10% on {new['within10']:.0f}% and within 15% on {new['within15']:.0f}%. The formula alone: "
        f"{alone['mean']:.0f}%, within 10% on {alone['within10']:.0f}% and within 15% on {alone['within15']:.0f}%.",
        "3. **Tolls:** Google's toll estimate for the route at E-ZPass rates where the pickup and drop-off are exact "
        "addresses (the Turnpike, the Parkway, the Atlantic City Expressway, every bridge and tunnel); otherwise the "
        "crossings the journey makes (the Hudson, an MTA crossing, the Manhattan congestion charge, the Delaware). "
        "All-in: tolls, congestion charges, airport parking and gratuity."
        + (f" Never below {money(t['minimum_cents'])}." if t.get("minimum_cents") else ""),
        "4. **No cost floor:** the price is the market's, and a discount takes off what it says.",
        f"5. **{offer_cfg['label']}:** {offer_cfg['percent_off']}% off the regular price (rounded down to $5) until "
        f"{ends:%B %-d, %Y}. " + ("Active. " if offer_cfg["active"] else "Not active. ")
        + ("The formula gives the price clients pay while it runs; the regular price is that price ÷ "
           f"{(100 - offer_cfg['percent_off']) / 100:.2f}, rounded up to $5, and clients pay it once the offer ends."
           if offer_cfg.get("formula_gives") == "today" else "The formula gives the regular price."),
        "6. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer "
        "(the friend gets only what their discount adds beyond it).",
        f"7. **By the hour:** {money(hour.cents)}/hour all-in"
        + (f" during the offer, regular {money(hour.list_cents)}/hour" if hour.offer else "")
        + f", {p['hourly_min_hours']}-hour minimum.",
        f"8. Journeys that commit the car for more than {m.limit / 60:.0f} hours are quoted personally, as before.", "",
    ]

    def read(prices: list) -> str:
        return " / ".join(f"${v:,.0f}" for v in prices) or "-"

    out += ["## 2. Examples", "",
            "Uber's prices as read (Sunday morning; Tuesday rush hour; Wednesday before dawn), its typical price, and "
            "ours from the same "
            "address (one price both ways, before the introductory offer). The Princeton area is one area: Uber's "
            "prices there jump from pickup to pickup in the same minute; ours move only with the miles.", "",
            "| Journey | Road miles | Uber Sunday | Uber rush | Uber pre-dawn | Uber typical | Ours |",
            "|---|---|---|---|---|---|---|"]
    for town, label, drops in EXAMPLES:
        for to in drops:
            x = tested_trips.find(trips, town, to)
            out.append(f"| {label} → {tested_trips.drop_off(x)} | {x['road_miles']:.0f} | {read(x['calm'])} | "
                       f"{read(x['rush'])} | {read(x.get('night', []))} | {money(x['price_cents'])} | "
                       f"{money(tested_trips.site_cents(cat, x))} |")
    out += ["", "With no exact address, a county is priced at its center: "
            + ", ".join(f"{m.places[c].name} → {m.name(to)} {money(m.now(c, to)['list'])}"
                        for c, to in (("mercer", "jfk"), ("middlesex", "jfk"), ("morris", "jfk"),
                                      ("westchester", "lga"))) + ".", ""]
    out += [
        "## 3. Before and after, on every route booked online", "",
        f"{len(rows)} journeys (every route into or out of New York City, each direction on its own). "
        f"Before = the previous formula ({m.before['version']}): $160 + $2.90 per road mile for the first 25 "
        "miles + $4.80 after, or the cost floor where that was higher.", "",
        f"- **Regular prices:** {up} go up, {down} go down, {len(rows) - up - down} stay the same; median change "
        f"{statistics.median(changes) * 100:+.0f}% (from {min(changes) * 100:+.0f}% to {max(changes) * 100:+.0f}%).",
        f"- **What riders pay during the {offer_cfg['label'].lower()}:** median change "
        f"{statistics.median(pay_now) * 100:+.0f}% (from {min(pay_now) * 100:+.0f}% to {max(pay_now) * 100:+.0f}%).",
        "",
        "Levers, all in `data.PRICING`: the plan (`plan`, `plans`: where our price sits between Uber's and Elite's), "
        "Elite's prices (`elite`), what 1–2 guests pay (`sedan_share`), our copy of Uber's price: the formula (`tariff`: each region's base, rates per mile and airport "
        "amounts, the shore and Manhattan factors, the minimum), the area levels (`tested_trips`: `spread_mi`, how far "
        "a reading reaches; `formula_weight`, how much the corrected formula counts; `rush_only_weight`, how much a "
        "trip read only at rush hour counts; `off_tolerance`, how far out of line a reading may be before it counts "
        "less) and the introductory offer (`introductory`).", "",
    ]
    ranked = sorted(rows, key=lambda r: r[2]["list"] / r[3]["list"])
    for title, pick in (("Largest decreases", ranked[:10]), ("Largest increases", ranked[::-1][:10])):
        out += [f"### {title}", "", "| Journey | Road miles | Tolls | Before | After | Change |",
                "|---|---|---|---|---|---|"]
        for a, b, now, then in pick:
            out.append(f"| {m.name(a)} → {m.name(b)} | {now['est'].road_miles:.0f} | {money(now['tolls'])} | "
                       f"{money(then['list'])} | {money(now['list'])} | {pct(now['list'], then['list'])} |")
        out.append("")

    out += ["## 4. Popular journeys", "",
            f"| Journey | Before | After | {offer_cfg['label']} before | {offer_cfg['label']} after | Tolls |",
            "|---|---|---|---|---|---|"]
    for a, b in data.POPULAR_JOURNEYS:
        now, then = m.now(a, b), m.then(a, b)
        after = money(now["today"]) + ("" if now["offer"] else " (none)")
        out.append(f"| {m.name(a)} → {m.name(b)} | {money(then['list'])} | {money(now['list'])} | "
                   f"{money(then['today'])} | {after} | {money(now['tolls'])} |")
    out.append("")

    out += ["## 5. Every commuter county to and from the city", "",
            "One price both ways, with the price before in brackets (to the city / from the city). All of "
            "these book online. Miles are road miles to Manhattan (Midtown).", ""]
    for group in REGIONS:
        out += [f"### {group}", "", "| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |",
                "|---|---|---|---|---|"]
        for pl in m.places.values():
            if pl.kind != "area" or pl.group != group:
                continue
            cells = []
            for d in CITY:
                to, then, then_back = m.now(pl.code, d), m.then(pl.code, d), m.then(d, pl.code)
                cells.append(f"{money(to['list'])} ({money(then['list'])} / {money(then_back['list'])})"
                             if to["list"] else "on request")
            out.append(f"| {pl.name} | {rates.road_miles(cat, pl, m.places['manhattan']):.0f} | "
                       + " | ".join(cells) + " |")
        out.append("")

    bench = cat.uber
    if bench:
        pairs = sorted({tuple(sorted(k)) for k in bench.anchors}, key=lambda k: (m.places[k[0]].group, k))
        gaps = []
        lines = []
        for a, b in pairs:
            u = bench.anchors[(a, b)] * 100
            if m.places[a].nyc and not m.places[b].nyc:      # Uber's figure is for the trip from the suburb
                a, b = b, a
            now = m.now(a, b)
            gaps.append(now["est"].cents / u - 1)
            lines.append(f"| {m.name(a)} → {m.name(b)} | {money(u)} | {money(now['list'])} | "
                         f"{pct(now['est'].cents, u)} |")
        out += ["## 6. Beside Uber Black SUV (for comparison only)", "",
                f"Uber's published monthly averages (checked {bench.checked}, `benchmarks/uber_routes.json`), the "
                "trip starting outside New York City, plus a 20% tip (ours includes gratuity). Not used to set "
                f"any price. Our regular price is {min(gaps) * 100:+.0f}% to {max(gaps) * 100:+.0f}% from it "
                f"(median {statistics.median(gaps) * 100:+.0f}%).", "",
                "| Journey | Uber Black SUV + tip | Our regular price | Gap |", "|---|---|---|---|", *lines, ""]

    out += ["## 7. Beside chauffeur services on the same journeys", "",
            "All-in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where the operator "
            "does not include one.", "",
            "| Journey | Competitor | Their all-in | Our regular price | Gap | Source, checked |",
            "|---|---|---|---|---|---|"]
    for bm in data.BENCHMARKS:
        if not bm["route"]:
            continue
        a, b = bm["route"]
        now = m.now(a, b)
        theirs = money(bm["all_in_cents"]) + (f" {bm['plus']}" if bm.get("plus") else "")
        at = f" ({bm['at']})" if bm.get("at") else ""
        out.append(f"| {m.name(a)} → {m.name(b)}{at} | {bm['who']} | {theirs} | {money(now['list'])} | "
                   f"{pct(now['est'].cents, bm['all_in_cents'])} | {bm['source']}, {bm['checked']} |")
    for bm in data.BENCHMARKS:
        if bm.get("unit") == "hour":
            out.append(f"| By the hour | {bm['who']} | {money(bm['all_in_cents'])}/h | {money(p['hourly_cents'])}/h"
                       f" | {pct(p['hourly_cents'], bm['all_in_cents'])} | {bm['source']}, {bm['checked']} |")
    out += ["", "**Competitors that publish no prices** (quote or account only):", ""]
    out += [f"- **{n['who']}** — {n['how']} ({n['source']})" for n in data.COMPETITOR_NOTES]
    out += ["", "## 8. Keeping it current", "",
            "- Change a lever in `data.PRICING` and run `python3 tools/rate_model.py --write`: this plan, the "
            "website and live quotes follow together; the tests check the formula and the offers.",
            "- Add Uber Premier SUV readings to `benchmarks/tested_trips.json` (in a trip's calm, rush or night list, "
            "or a new trip with its road miles and tolls) and run `python3 tools/tested_trips.py`: each trip's typical "
            "price follows, and the site's prices around it; `--check` shows how close the site sits, on the trips "
            "read and on towns it never saw.",
            "- The most useful readings: Sunday mornings (the steadiest), from towns not read yet and from towns read "
            "only at rush hour (Summit, Livingston, Little Falls, Hoboken); a few New Jersey trips read both on a "
            "Sunday and before dawn, to measure New Jersey's pre-dawn premium (none measured yet: taken as none); and "
            "a few trips read both on a Sunday and at rush hour, to keep the uplift current.",
            "- Re-check Uber's route pages (`benchmarks/uber_routes.json`) and the chauffeur competitors in "
            "`data.BENCHMARKS` each quarter, to see where we sit.",
            "- Raise prices once a year in January, by a small step tied to real costs, with 30 days' notice. "
            "Never change a booked trip. No surge pricing.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    text = plan()
    if "--write" in sys.argv:
        (ROOT / "pricing-proposal.md").write_text(text)
        print("pricing-proposal.md written")
    else:
        print(text)
