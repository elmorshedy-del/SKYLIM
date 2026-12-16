#!/usr/bin/env python3
"""Pricing plan for owner review: every price before and after the halfway pricing (the trips Uber Premier SUV was
read on at their halfway price, a formula for every other journey), from the same code that prices live quotes and
the website.

    python3 tools/rate_model.py            # print the plan
    python3 tools/rate_model.py --write    # write pricing-proposal.md

The rules are in data.PRICING (the formula and the introductory offer); this plan, the website and live quotes
change together. "Before" is benchmarks/prices_before_premier_suv.json: every route, each direction, priced by the
previous formula and its cost floor (2026-12-08, the owner's one-formula draft), kept so the change can be read route
by route. The tested trips and how close the formula sits to their prices: tools/tested_trips.py.
"""
from __future__ import annotations

import datetime as dt
import json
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
import tested_trips  # noqa: E402

BEFORE = ROOT / "benchmarks" / "prices_before_premier_suv.json"
CITY = ["manhattan", "jfk", "lga"]
REGIONS = ["New Jersey", "Long Island", "Westchester & Hudson Valley", "Connecticut"]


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
        """Booked online today: the licence covers it (pricing.route_class) and it is instantly priced."""
        return self.cat.authority.get(pricing.route_class(self.cat, a, b), False)

    def now(self, a: str, b: str) -> dict:
        e = rates.journey(self.cat, self.places[a], self.places[b])
        instant = e.committed_minutes <= self.limit
        today, offer = rates.introductory(self.cat, e.cents, self.during)
        return {"est": e, "list": e.cents if instant else None, "today": today if instant else None,
                "offer": offer if instant else None, "tolls": e.tolls_cents}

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
    fit = tested_trips.accuracy(cat, trips)
    tested = p["tested_trips"]
    shore = ", ".join(m.places[code].short for code in t["shore_counties"])
    offer_cfg = p["introductory"]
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
    readings = sum(len(x["calm"]) + len(x["rush"]) for x in trips)

    out = [
        "# Pricing plan — Celeste Luxury Limo", "",
        f"Version `{p['version']}`. {status}", "",
        "## 1. How every price is set", "",
        "In the server's quote code (`app/domain/rates.py`), for every route and every exact address. One price at any "
        "hour, any day: halfway between Uber Premier SUV's calm price and its rush-hour price (Uber's rush price runs "
        f"20-46% above its calm one into New York). From {readings} prices the owner read off the Uber app (Sunday "
        "December 13, 2026 in the morning, calm; Tuesday December 15 at 5:30-6 pm, rush; before promotions and tip): "
        f"{len(trips)} trips from {pickups} pickups in New Jersey, on Long Island, in Westchester and in Connecticut "
        "to Penn Station, JFK, LaGuardia, Newark and Philadelphia airport, and across New Jersey.", "",
        f"1. **The tested towns** (`benchmarks/tested_trips.json`, `tools/tested_trips.py`): from an exact address "
        f"within {tested['full_mi']:g} miles of where a trip was read, to the same drop-off, the price is that "
        "trip's halfway price, whatever the address's own miles (the nearest tested pickup decides). From "
        f"{tested['full_mi']:g} to {tested['fade_mi']:g} miles out the formula is moved part of the way toward it. "
        "The same both ways.",
        "2. **Every other journey, the formula:** in New Jersey and Pennsylvania (and between two airports) "
        f"{tariff_line(cat, t['nj'])}; in New York, the city included, and Connecticut "
        f"{tariff_line(cat, t['ny_ct'])}. Passenger road miles, the journey itself (Google's for an exact "
        f"address). x {t['shore_factor']:g} where any place of the journey is on the Jersey Shore ({shore}); "
        f"x {t['manhattan_factor']:g} where any place is in Manhattan and neither end is a commercial airport. "
        "+ the journey's tolls, rounded up to the next $5. The same both ways. The formula alone is "
        f"{fit['mean']:.0f}% from the tested trips' prices on average, within 10% on {fit['within10']:.0f}% of them "
        f"and within 15% on {fit['within15']:.0f}%.",
        "3. **Tolls:** Google's toll estimate for the route at E-ZPass rates where the pickup and drop-off are exact "
        "addresses (the Turnpike, the Parkway, the Atlantic City Expressway, every bridge and tunnel); otherwise the "
        "crossings the journey makes (the Hudson, an MTA crossing, the Manhattan congestion charge, the Delaware). "
        "All-in: tolls, congestion charges, airport parking and gratuity."
        + (f" Never below {money(t['minimum_cents'])}." if t.get("minimum_cents") else ""),
        "4. **No cost floor:** the price is the market's, and a discount takes off what it says.",
        f"5. **{offer_cfg['label']}:** {offer_cfg['percent_off']}% off (rounded down to $5) until "
        f"{ends:%B %-d, %Y}. " + ("Active." if offer_cfg["active"] else "Not active."),
        "6. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer "
        "(the friend gets only what their discount adds beyond it).",
        f"7. **By the hour:** {money(p['hourly_cents'])}/hour all-in, {p['hourly_min_hours']}-hour minimum "
        "(unchanged).",
        f"8. Journeys that commit the car for more than {m.limit / 60:.0f} hours are quoted personally, as before.", "",
    ]

    def reading(x: dict | None) -> str:
        if not x:
            return "not read"
        calm = " / ".join(f"${v:,.0f}" for v in x["calm"]) or "not read"
        rush = " / ".join(f"${v:,.0f}" for v in x["rush"]) or "not read"
        return f"Uber calm {calm}, rush {rush} → **{money(x['price_cents'])}** both ways"

    out += ["## 2. Examples", ""]
    for town, county, label in (("Hyatt Regency Morristown", "morris", "Morristown"),
                                ("Nassau Inn", "mercer", "Princeton")):
        for to in ("jfk", "ewr"):
            x = tested_trips.find(trips, town, to)
            whole = m.now(county, to)
            out.append(f"- {label} → {m.name(to)}: {reading(x)}. {m.places[county].name} as a whole, no exact "
                       f"address (the formula): {money(whole['list'])}.")
    out.append("")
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
        "Levers, all in `data.PRICING`: the formula (`tariff`: each region's base, rates per mile and airport "
        "amounts, the shore and Manhattan factors, the minimum), the tested trips (`tested_trips`: how far a tested "
        "town reaches) and the introductory offer (`introductory`).", "",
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
            "- Add Uber Premier SUV readings to `benchmarks/tested_trips.json` (in a trip's calm or rush list, or a "
            "new trip with its road miles and tolls) and run `python3 tools/tested_trips.py`: the tested trips' "
            "prices follow; `--check` shows how close the formula sits to them.",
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
