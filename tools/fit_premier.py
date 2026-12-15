#!/usr/bin/env python3
"""How close the market target sits to Uber Premier SUV, and the tariff numbers that would fit Uber best.

    python3 tools/fit_premier.py          # every Uber price beside ours, and how close they are
    python3 tools/fit_premier.py --fit    # the numbers that fit the prices best, to copy into data.PRICING["tariff"]

benchmarks/uber_premier_suv.csv: Uber Premier SUV prices the owner read off the Uber app (Sunday December 13, 2026,
8 AM New York time, before promotions and tip) from 21 New Jersey towns to Newark, Philadelphia airport, Penn Station
and JFK, with each route's road miles (OpenStreetMap routing). Ours is the market target on the same road miles
(rates.market_cents: the catalog's places for the tolls, the airport amount and the Jersey Shore), rounded up to $5 —
not always the price, which never goes below the journey's cost floor. Add rows (another day or hour, other towns,
trips from New York City) and run --fit again: the fit weighs every price by how far off it is in percent.
"""
from __future__ import annotations

import csv
import statistics
import sys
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
                 "miles": float(r["road_miles"])} for r in csv.DictReader(f)]


def ours_cents(cat: Catalog, q: dict) -> int:
    a, b = cat.places[q["pickup"]], cat.places[q["dropoff"]]
    return rates.up5(rates.market_cents(cat, (a, b), q["miles"]))


def accuracy(cat: Catalog, rows: list[dict] | None = None) -> dict:
    """How far the market target is from Uber's price, in percent of Uber's price."""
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


def fit(cat: Catalog, rows: list[dict] | None = None) -> dict:
    """base, per mile, the NYC airports' amount, the other airports' amount (dollars) and the shore factor that bring
    the market target closest to Uber's prices, each price weighed by its percentage gap; tolls as the site adds
    them. A term the data can't measure (no rows for it) is left out."""
    rows = rows or quotes()
    t = cat.params["tariff"]
    others = set(t["airport_cents"]) - NYC_AIRPORTS
    names = ["base", "nyc_airport", "airport", "per_mile"]
    xs, ys, ws, shore = [], [], [], []
    for q in rows:
        a, b = cat.places[q["pickup"]], cat.places[q["dropoff"]]
        ends = {a.code, b.code}
        xs.append([1.0, float(bool(ends & NYC_AIRPORTS)), float(bool(ends & others)), q["miles"]])
        ys.append(q["price"] - rates.trip_tolls_cents(cat, (a, b)) / 100)
        ws.append(1 / q["price"] ** 2)
        shore.append(rates.shore(cat, a) or rates.shore(cat, b))
    keep = [j for j in range(len(names)) if any(x[j] for x in xs)]
    factor, beta = 1.0, [0.0] * len(keep)
    for _ in range(200):
        m = [factor if s else 1.0 for s in shore]
        A = [[sum(ws[i] * m[i] ** 2 * xs[i][j] * xs[i][k] for i in range(len(xs))) for k in keep] for j in keep]
        B = [sum(ws[i] * m[i] * xs[i][j] * ys[i] for i in range(len(xs))) for j in keep]
        beta = _solve(A, B)
        base = [sum(bj * xs[i][j] for bj, j in zip(beta, keep)) for i in range(len(xs))]
        on = [i for i in range(len(xs)) if shore[i]]
        factor = (sum(ws[i] * base[i] * ys[i] for i in on) / sum(ws[i] * base[i] ** 2 for i in on)) if on else 1.0
    out = {names[j]: b for j, b in zip(keep, beta)}
    out["shore_factor"] = factor
    return out


def report(cat: Catalog) -> str:
    rows = quotes()
    acc = accuracy(cat, rows)
    lines = ["| From | To | Road miles | Uber Premier SUV | Ours | Gap |", "|---|---|---|---|---|---|"]
    for q in sorted(rows, key=lambda q: (q["pickup"], q["dropoff"])):
        ours = ours_cents(cat, q) / 100
        lines.append(f"| {q['town']} | {cat.places[q['dropoff']].short} | {q['miles']:.1f} | ${q['price']:,.2f}"
                     f"{'' if q['available'] else ' (unavailable)'} | ${ours:,.0f} | "
                     f"{(ours - q['price']) / q['price'] * 100:+.0f}% |")
    return "\n".join([
        f"{acc['count']} Uber Premier SUV prices; the market target is {acc['mean']:.1f}% from them on average "
        f"({acc['available_mean']:.1f}% where Premier SUV was available), median {acc['median']:.1f}%, "
        f"{acc['within10']:.0f}% within 10%, {acc['within15']:.0f}% within 15%, at most {acc['max']:.0f}%.", "",
        *lines])


if __name__ == "__main__":
    cat = Catalog.from_module(data)
    print(report(cat))
    if "--fit" in sys.argv:
        f = fit(cat)
        print("\nBest fit (dollars):", ", ".join(f"{k} {v:,.2f}" for k, v in f.items()))
