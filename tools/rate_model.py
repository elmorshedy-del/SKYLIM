#!/usr/bin/env python3
"""Pricing plan for owner review: every price before and after the formula fitted to Uber Premier SUV, from the
same code that prices live quotes and the website.

    python3 tools/rate_model.py            # print the plan
    python3 tools/rate_model.py --write    # write pricing-proposal.md

The rules are in data.PRICING (the formula, the cost floor and its levers); this plan, the website and live
quotes change together. "Before" is benchmarks/prices_before_premier_suv.json: every route, each direction, priced
by the previous formula (2026-12-08, the owner's one-formula draft), kept so the change can be read route by route.
How close the formula sits to Uber Premier SUV: tools/fit_premier.py.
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
import fit_premier  # noqa: E402

BEFORE = ROOT / "benchmarks" / "prices_before_premier_suv.json"
CITY = ["manhattan", "jfk", "lga"]
REGIONS = ["New Jersey", "Long Island", "Westchester & Hudson Valley", "Connecticut"]
MARK = {"formula": "", "cost_floor": "‡"}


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
        today, offer = rates.introductory(self.cat, e.cents, self.during, e.cost_cents)
        pa, pb = self.places[a], self.places[b]
        market = rates.market_cents(self.cat, (pa, pb), rates.road_miles(self.cat, pa, pb))
        return {"est": e, "list": e.cents if instant else None, "today": today if instant else None,
                "offer": offer if instant else None, "market": market, "floor": e.cost_cents, "rule": e.rule}

    def then(self, a: str, b: str) -> dict:
        r = self.before["routes"].get(f"{a}>{b}")
        if not r:
            return {"list": None, "today": None}
        return {"list": r["list_cents"] if r["instant"] else None, "today": r["today_cents"] if r["instant"] else None}

    def routes(self):
        """Every journey, each direction on its own (an airport pickup can cost more than the drop-off)."""
        for a in self.places:
            for b in self.places:
                if a != b:
                    yield a, b


def plan() -> str:
    m = Model()
    p, t, cat = m.p, m.p["tariff"], m.cat
    fit = fit_premier.accuracy(cat)
    airports = ", ".join(f"{money(c)} {m.places[code].short}" for code, c in t["airport_cents"].items())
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
    by_floor = sum(now["rule"] == "cost_floor" for _, _, now, _ in rows)
    full = sum(bool(now["offer"]) and not now["offer"]["limited"] for _, _, now, _ in rows)
    limited = sum(bool(now["offer"]) and now["offer"]["limited"] for _, _, now, _ in rows)
    none = len(rows) - full - limited
    pay_now = [now["today"] / then["today"] - 1 for _, _, now, then in rows]

    out = [
        "# Pricing plan — Celeste Luxury Limo", "",
        f"Version `{p['version']}`. {status}", "",
        "## 1. How every price is set", "",
        "In the server's quote code (`app/domain/rates.py`), for every route and every exact address. The market "
        "target is fitted to Uber Premier SUV (`tools/fit_premier.py`: 63 prices from the Uber app, Sunday "
        "December 13, 2026, 8 AM, before promotions and tip, from 21 New Jersey towns to Newark, Philadelphia "
        f"airport, Penn Station and JFK): {fit['mean']:.0f}% from Uber's price on average, within 15% on "
        f"{fit['within15']:.0f}% of them.", "",
        f"1. **Market target:** ${t['base_cents'] / 100:.0f} + ${t['per_mile_cents'] / 100:.2f} per road mile "
        f"(passenger road miles, the journey itself; Google's for an exact address) + {airports} for a trip to "
        f"or from that airport (the larger one when both ends are airports), x {t['shore_factor']:g} where either "
        f"end is on the Jersey Shore ({shore}), + the crossing tolls of the journey (the Hudson, an MTA crossing, "
        "the Manhattan congestion charge, the Delaware). The same both ways.",
        f"2. **Cost floor:** everything the car is committed to — the drive out from "
        f"{m.places[p['price_reference']].short}, waiting at the pickup ({p['airport_wait_min']} minutes at an "
        f"airport, {p['early_arrival_min']} elsewhere), the journey with a traffic allowance, the drop-off and the "
        f"empty drive back — at ${p['floor_hourly_cents'] / 100:.0f} per committed hour, "
        f"+ {p['running_cents_per_mile']}¢ per operating mile + tolls and airport parking "
        f"+ ${p['fixed_cents_per_trip'] / 100:.0f} fixed per trip, grossed up so card fees "
        f"({p['card_fee_rate'] * 100:.1f}% + {p['card_fee_fixed_cents']}¢) and a {p['floor_margin'] * 100:.0f}% "
        "operating margin come on top. Each direction has its own floor, so an airport pickup (the longer wait, "
        "parking) can cost more than the drop-off.",
        "3. **The price is whichever is higher, rounded up to the next $5.** All-in: tolls, congestion charges, "
        "airport parking and gratuity. Marked ‡ where the floor sets it: on short trips Uber's price is below "
        "what the car's time costs us, so the floor, not Uber, sets ours.",
        f"4. **{offer_cfg['label']}:** up to {offer_cfg['percent_off']}% off (rounded down to $5) until "
        f"{ends:%B %-d, %Y}, never below the cost floor. Where the floor is close it takes off less, and none "
        "where the price is the floor; the booking card shows the exact amount before payment. "
        + ("Active." if offer_cfg["active"] else "Not active."),
        "5. **A friend's first-ride discount** (Celeste Stars referrals) doesn't stack on the introductory offer "
        "(the friend gets only what their discount adds beyond it) and never goes below the cost floor. Stars "
        "a rider spends are not held to the floor: earlier rides paid for them.",
        f"6. **By the hour:** {money(p['hourly_cents'])}/hour all-in, {p['hourly_min_hours']}-hour minimum "
        "(unchanged).",
        f"7. Journeys that commit the car for more than {m.limit / 60:.0f} hours are quoted personally, as before.", "",
    ]

    # the draft's own worked example, reproduced by the live code
    a, b = m.places["mercer"], m.places["jfk"]
    miles = rates.road_miles(cat, a, b)
    example = rates.floor_cents(cat, 269, 139.4, 3800)
    there, back = rates.transfer(cat, a, b), rates.transfer(cat, b, a)
    now, back_now = m.now("mercer", "jfk"), m.now("jfk", "mercer")
    out += [
        "## 2. The draft's example: Princeton ↔ JFK", "",
        f"- Draft inputs (269 committed minutes, 139.4 operating miles, $38 cash costs): floor "
        f"**{cents2(example)}** → **{money(rates.up5(example))}**, as in the owner's draft ($448.37 → $450).",
        f"- Live model: {miles:.1f} road miles (the draft says 62.9) → market target "
        f"{cents2(rates.market_cents(cat, (a, b), miles))} (Uber Premier SUV from Princeton: "
        f"{fit['princeton_jfk']}). Floor Princeton → JFK {cents2(there.cents)} "
        f"({there.committed_minutes} min, {there.miles} mi), JFK → Princeton {cents2(back.cents)} "
        f"({back.committed_minutes} min, {back.miles} mi, with the airport wait and parking).",
        f"- Price Princeton → JFK **{money(now['list'])}**{MARK[now['rule']]} ({offer_cfg['label'].lower()} "
        f"{money(now['today'])}); JFK → Princeton **{money(back_now['list'])}**{MARK[back_now['rule']]} "
        f"({offer_cfg['label'].lower()} {money(back_now['today'])}).", "",
    ]

    out += [
        "## 3. Before and after, on every route booked online", "",
        f"{len(rows)} journeys (every route into or out of New York City, each direction on its own). "
        f"Before = the previous formula ({m.before['version']}): $160 + $2.90 per road mile for the first 25 "
        "miles + $4.80 after, with the same cost floor.", "",
        f"- **Regular prices:** {up} go up, {down} go down, {len(rows) - up - down} stay the same; median change "
        f"{statistics.median(changes) * 100:+.0f}% (from {min(changes) * 100:+.0f}% to {max(changes) * 100:+.0f}%).",
        f"- **What riders pay during the {offer_cfg['label'].lower()}:** median change "
        f"{statistics.median(pay_now) * 100:+.0f}% (from {min(pay_now) * 100:+.0f}% to {max(pay_now) * 100:+.0f}%).",
        f"- **What sets the price:** the market target on {len(rows) - by_floor} routes, the cost floor on "
        f"{by_floor}.",
        f"- **The {offer_cfg['label'].lower()}:** the full {offer_cfg['percent_off']}% on {full} routes, less on "
        f"{limited} (the floor is close), none on {none} (the price is the floor).", "",
        "Levers, all in `data.PRICING`: the floor's rate per committed hour (`floor_hourly_cents`), the margin "
        "(`floor_margin`), where repositioning is costed from (`price_reference`), the airport wait and "
        "parking, and the market target (`tariff`).", "",
    ]
    ranked = sorted(rows, key=lambda r: r[2]["list"] / r[3]["list"])
    for title, pick in (("Largest decreases", ranked[:10]), ("Largest increases", ranked[::-1][:10])):
        out += [f"### {title}", "", "| Journey | Road miles | Before | After | Change | Set by |",
                "|---|---|---|---|---|---|"]
        for a, b, now, then in pick:
            out.append(f"| {m.name(a)} → {m.name(b)} | {now['est'].road_miles:.0f} | {money(then['list'])} | "
                       f"{money(now['list'])} | {pct(now['list'], then['list'])} | "
                       f"{'cost floor' if now['rule'] == 'cost_floor' else 'formula'} |")
        out.append("")

    out += ["## 4. Popular journeys", "",
            f"| Journey | Before | After | {offer_cfg['label']} before | {offer_cfg['label']} after | "
            "Market target | Cost floor |", "|---|---|---|---|---|---|---|"]
    for a, b in data.POPULAR_JOURNEYS:
        now, then = m.now(a, b), m.then(a, b)
        offer = now["offer"]
        after = money(now["today"]) + (" (limited)" if offer and offer["limited"] else "" if offer else " (none)")
        out.append(f"| {m.name(a)} → {m.name(b)} | {money(then['list'])} | {money(now['list'])}{MARK[now['rule']]} | "
                   f"{money(then['today'])} | {after} | {cents2(now['market'])} | {money(now['floor'])} |")
    out.append("")

    out += ["## 5. Every commuter county to and from the city", "",
            "To the city / from the city, with the price before (to the city) in brackets. All of these "
            "book online. Miles are road miles to Manhattan (Midtown).", ""]
    for group in REGIONS:
        out += [f"### {group}", "", "| County | Miles to Manhattan | Manhattan | JFK | LaGuardia |",
                "|---|---|---|---|---|"]
        for pl in m.places.values():
            if pl.kind != "area" or pl.group != group:
                continue
            cells = []
            for d in CITY:
                to, back, then = m.now(pl.code, d), m.now(d, pl.code), m.then(pl.code, d)
                cells.append(f"{money(to['list'])}{MARK[to['rule']]} / {money(back['list'])}{MARK[back['rule']]} "
                             f"({money(then['list'])})" if to["list"] else "on request")
            out.append(f"| {pl.name} | {rates.road_miles(cat, pl, m.places['manhattan']):.0f} | "
                       + " | ".join(cells) + " |")
        out.append("")
    out += ["‡ the cost floor sets the price · no mark: the market target", ""]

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
            lines.append(f"| {m.name(a)} → {m.name(b)} | {money(u)} | {money(now['list'])}{MARK[now['rule']]} | "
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
            "website and live quotes follow together; the tests check the formula, the floor and the offers.",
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
