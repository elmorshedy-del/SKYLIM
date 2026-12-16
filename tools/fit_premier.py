#!/usr/bin/env python3
"""How close the formula sits to Uber Premier SUV, and the tariff numbers that would fit Uber best.

    python3 tools/fit_premier.py          # every Uber price beside ours, and how close they are
    python3 tools/fit_premier.py --fit    # the numbers that fit the prices best, to copy into data.PRICING["tariff"]

benchmarks/uber_premier_suv.csv: Uber Premier SUV prices the owner read off the Uber app (Sunday December 13, 2026,
8 AM New York time, before promotions and tip) from 21 New Jersey towns to Newark, Philadelphia airport, Penn Station
and JFK, with each route's road miles (OpenStreetMap routing) and the tolls on that road (2026 E-ZPass rates: the
Turnpike, the Parkway, the Atlantic City Expressway, the bridges and tunnels, the Manhattan zone). Uber's fare
includes the tolls, so they are taken out before fitting and added back, route by route, as the site adds Google's
toll estimate for the route. Ours is the formula (rates.market_cents) on the same road miles with the route's
tolls, rounded up to $5: the price. Add rows (another day or hour, other towns) and run --fit again: the fit weighs
every price by how far off it is in percent.
"""
from __future__ import annotations

import csv
import statistics
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import data  # noqa: E402
from app.domain import rates  # noqa: E402
from app.domain.catalog import Catalog  # noqa: E402

QUOTES = ROOT / "benchmarks" / "uber_premier_suv.csv"
NYC_AIRPORTS = {"jfk", "lga"}        # fitted together: the data has JFK; LaGuardia is priced the same


def quotes() -> list[dict]:
    with QUOTES.open(encoding="utf-8") as f:
        return [{"pickup": r["pickup_place"], "town": r["pickup_reference"], "dropoff": r["dropoff_place"],
                 "price": float(r["premier_suv_usd"]), "available": r["premier_suv_availability"] == "available",
                 "miles": float(r["road_miles"]),
                 "tolls": float(r["tolls_usd"]) if r.get("tolls_usd") not in (None, "") else None}
                for r in csv.DictReader(f)]


def _with_tolls(cat: Catalog, q: dict) -> Catalog:
    """The catalog with the route's measured tolls, as the quote service adds Google's for a route."""
    if q.get("tolls") is None:
        return cat
    return replace(cat, params={**cat.params, "route_tolls": {(q["pickup"], q["dropoff"]): round(q["tolls"] * 100)}})


def tolls_cents(cat: Catalog, q: dict) -> int:
    a, b = cat.places[q["pickup"]], cat.places[q["dropoff"]]
    return rates.trip_tolls_cents(_with_tolls(cat, q), (a, b))


def ours_cents(cat: Catalog, q: dict) -> int:
    a, b = cat.places[q["pickup"]], cat.places[q["dropoff"]]
    return rates.up5(rates.market_cents(_with_tolls(cat, q), (a, b), q["miles"]))


def accuracy(cat: Catalog, rows: list[dict] | None = None) -> dict:
    """How far the formula is from Uber's price, in percent of Uber's price."""
    rows = rows or quotes()
    gaps = [abs(ours_cents(cat, q) / 100 - q["price"]) / q["price"] * 100 for q in rows]
    avail = [g for g, q in zip(gaps, rows) if q["available"]]
    pj = next((q for q in rows if q["pickup"] == "mercer" and q["dropoff"] == "jfk"), None)
    return {"count": len(rows), "mean": statistics.mean(gaps), "median": statistics.median(gaps),
            "available_mean": statistics.mean(avail) if avail else float("nan"),
            "within10": sum(g <= 10 for g in gaps) / len(gaps) * 100,
            "within15": sum(g <= 15 for g in gaps) / len(gaps) * 100, "max": max(gaps),
            "princeton_jfk": f"${pj['price']:,.2f}" if pj else "not measured"}


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (no numpy on the server)."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        for r in range(n):
            if r != c and m[c][c]:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


def _terms(cat: Catalog, q: dict) -> list[float]:
    """The formula's terms for a quote: 1 (the base), a JFK/LaGuardia end, another airport end, the road miles."""
    others = set(cat.params["tariff"]["airport_cents"]) - NYC_AIRPORTS
    ends = {q["pickup"], q["dropoff"]}
    return [1.0, float(bool(ends & NYC_AIRPORTS)), float(bool(ends & others)), q["miles"]]


def _shore(cat: Catalog, q: dict) -> bool:
    return rates.shore(cat, cat.places[q["pickup"]]) or rates.shore(cat, cat.places[q["dropoff"]])


def fit(cat: Catalog, rows: list[dict] | None = None) -> dict:
    """base, the NYC airports' amount, the other airports' amount, per mile (dollars) and the shore factor that bring
    the formula closest to Uber's prices: the least absolute gap in percent (iteratively reweighted least squares,
    so a few odd prices don't pull the rest), a price where Premier SUV was unavailable counting half; each route's
    tolls taken out first, as the site adds them back. A term the data can't measure (no rows for it) is left out."""
    rows = rows or quotes()
    names = ["base", "nyc_airport", "airport", "per_mile"]
    xs = [_terms(cat, q) for q in rows]
    ys = [q["price"] for q in rows]
    tl = [tolls_cents(cat, q) / 100 for q in rows]
    ws = [1.0 if q["available"] else 0.5 for q in rows]
    shore = [_shore(cat, q) for q in rows]
    n, keep = len(rows), [j for j in range(len(names)) if any(x[j] for x in xs)]
    factor, beta, irls = 1.0, [0.0] * len(keep), [1.0] * len(rows)
    for _ in range(120):
        m = [factor if s else 1.0 for s in shore]
        w = [ws[i] * irls[i] / ys[i] ** 2 for i in range(n)]
        A = [[sum(w[i] * m[i] ** 2 * xs[i][j] * xs[i][k] for i in range(n)) for k in keep] for j in keep]
        B = [sum(w[i] * m[i] * xs[i][j] * (ys[i] - tl[i]) for i in range(n)) for j in keep]
        beta = _solve(A, B)
        base = [sum(bj * xs[i][j] for bj, j in zip(beta, keep)) for i in range(n)]
        on = [i for i in range(n) if shore[i]]
        if on:
            factor = sum(w[i] * (ys[i] - tl[i]) * base[i] for i in on) / sum(w[i] * base[i] ** 2 for i in on)
        res = [abs((factor if shore[i] else 1.0) * base[i] + tl[i] - ys[i]) / ys[i] for i in range(n)]
        irls = [1.0 / max(r, 0.01) for r in res]
    out = {names[j]: b for j, b in zip(keep, beta)}
    out["shore_factor"] = factor
    return out


def fitted_cents(cat: Catalog, f: dict, q: dict) -> int:
    """A quote priced with fitted numbers (fit()), tolls and rounding as the site does."""
    x = _terms(cat, q)
    raw = sum(f.get(k, 0.0) * v for k, v in zip(("base", "nyc_airport", "airport", "per_mile"), x))
    raw = (f["shore_factor"] if _shore(cat, q) else 1.0) * raw * 100 + tolls_cents(cat, q)
    return rates.up5(raw)


def town_left_out(cat: Catalog, rows: list[dict] | None = None) -> dict:
    """How well the fit prices a town it never saw: each town's prices from a fit on every other town (the honest
    measure for the towns the site will price without an Uber price)."""
    rows = rows or quotes()
    gaps = []
    for town in sorted({q["town"] for q in rows}):
        f = fit(cat, [q for q in rows if q["town"] != town])
        gaps += [abs(fitted_cents(cat, f, q) / 100 - q["price"]) / q["price"] * 100 for q in rows if q["town"] == town]
    return {"mean": statistics.mean(gaps), "median": statistics.median(gaps),
            "within15": sum(g <= 15 for g in gaps) / len(gaps) * 100}


def report(cat: Catalog) -> str:
    rows = quotes()
    acc = accuracy(cat, rows)
    lines = ["| From | To | Road miles | Tolls | Uber Premier SUV | Ours | Gap |", "|---|---|---|---|---|---|---|"]
    for q in sorted(rows, key=lambda q: (q["pickup"], q["dropoff"])):
        ours = ours_cents(cat, q) / 100
        lines.append(f"| {q['town']} | {cat.places[q['dropoff']].short} | {q['miles']:.1f} | "
                     f"${tolls_cents(cat, q) / 100:,.2f} | ${q['price']:,.2f}"
                     f"{'' if q['available'] else ' (unavailable)'} | ${ours:,.0f} | "
                     f"{(ours - q['price']) / q['price'] * 100:+.0f}% |")
    return "\n".join([
        f"{acc['count']} Uber Premier SUV prices; the formula is {acc['mean']:.1f}% from them on average "
        f"({acc['available_mean']:.1f}% where Premier SUV was available), median {acc['median']:.1f}%, "
        f"{acc['within10']:.0f}% within 10%, {acc['within15']:.0f}% within 15%, at most {acc['max']:.0f}%.", "",
        *lines])


if __name__ == "__main__":
    cat = Catalog.from_module(data)
    print(report(cat))
    if "--fit" in sys.argv:
        f = fit(cat)
        print("\nBest fit (dollars):", ", ".join(f"{k} {v:,.2f}" for k, v in f.items()))
        gaps = [abs(fitted_cents(cat, f, q) / 100 - q["price"]) / q["price"] * 100 for q in quotes()]
        loo = town_left_out(cat)
        print(f"With those numbers: {statistics.mean(gaps):.1f}% from Uber on average; each town priced by a fit "
              f"that never saw it: {loo['mean']:.1f}% (median {loo['median']:.1f}%, {loo['within15']:.0f}% within "
              f"15%).")
