"""Typed, validated view of data.py.

Business data is edited in data.py; this module turns it into immutable objects
once at startup and fails loudly on malformed entries, so a typo never reaches
a client as a wrong price.
"""
from __future__ import annotations

import json

from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Iterator, Mapping, Optional

from .roads import Roads

KINDS = {"airport", "aviation", "city", "area"}
STATES = {"NJ", "NY", "PA", "CT"}


# Route classes, by who licenses the trip (see domain/pricing.route_class and data.OPERATIONS).
ROUTE_CLASSES = ("nyc_pickup", "into_nyc", "nj_intrastate", "interstate", "other_intrastate")

# The groups of journeys a price plan gives a position to (data.PRICING["plans"]); rates.plan_group says which is whose.
PLAN_GROUPS = ("unread", "shore", "new_jersey", "elsewhere")


@dataclass(frozen=True)
class Place:
    code: str
    name: str
    short: str
    kind: str              # airport | aviation | city | area
    state: str             # NJ | NY | PA | CT
    group: str
    lat: float
    lon: float
    crossing_min: float = 0
    mta: int = 0           # MTA bridge/tunnel crossings each way from New Jersey
    towns: tuple[str, ...] = field(default_factory=tuple)
    region: str = ""
    nyc: bool = False      # inside New York City (the five boroughs, JFK, LaGuardia): TLC jurisdiction
    county: str = ""       # the county (or borough) place code it is in: itself for an area or a city
    cbd: bool = False      # in the Manhattan congestion zone (south of 60th Street)

    @property
    def point(self) -> tuple[float, float]:
        return (self.lat, self.lon)

    @property
    def is_airport(self) -> bool:
        return self.kind in ("airport", "aviation")


class Places(Mapping[str, Place]):
    """The catalog's places by code, and any exact address by its point code (domain/points.py): `places[code]` takes
    either, so pricing, routes and scheduling work the same for both. Listing (iteration, len, items) covers the
    catalog's places only."""

    def __init__(self, fixed: Mapping[str, Place]):
        self._fixed = dict(fixed)

    def __getitem__(self, code: str) -> Place:
        try:
            return self._fixed[code]
        except (KeyError, TypeError):
            pass
        from . import points
        found = points.place(code, self._fixed) if points.is_point(code) else None
        if found is None:
            raise KeyError(code)
        return found

    def __iter__(self) -> Iterator[str]:
        return iter(self._fixed)

    def __len__(self) -> int:
        return len(self._fixed)

    def __repr__(self) -> str:
        return f"Places({len(self._fixed)} places)"


@dataclass(frozen=True)
class Catalog:
    places: Mapping[str, Place]
    params: Mapping[str, float]
    authority: Mapping[str, bool]
    vehicle: Mapping
    driver: Mapping
    policy: Mapping
    amenities: Mapping
    home_base: str
    pricing_approved: bool
    pricing_version: str
    scheduling: Mapping = field(default_factory=dict)
    uber: Optional[object] = None             # uber.UberBenchmark, when configured: for comparison only

    @property
    def base(self) -> Place:
        return self.places[self.home_base]

    def on_plan(self, name: str) -> "Catalog":
        """The same catalog with another price plan in use: to see what it would charge (tools/price_plans.py)."""
        if name not in self.params["plans"]:
            raise ValueError(f"no price plan called {name!r}: {', '.join(self.params['plans'])}")
        return replace(self, params={**self.params, "plan": name})

    @classmethod
    def from_module(cls, mod: ModuleType) -> "Catalog":
        places: dict[str, Place] = {}
        for p in mod.PLACES:
            if p["code"] in places:
                raise ValueError(f"duplicate place code {p['code']!r}")
            if p["kind"] not in KINDS or p["state"] not in STATES:
                raise ValueError(f"place {p['code']!r} has bad kind/state")
            places[p["code"]] = Place(
                code=p["code"], name=p["name"], short=p["short"], kind=p["kind"], state=p["state"],
                group=p["group"], lat=float(p["lat"]), lon=float(p["lon"]),
                crossing_min=float(p.get("crossing_min", 0)), mta=int(p.get("mta", 0)),
                towns=tuple(p.get("towns", ())), region=p.get("region", ""), nyc=bool(p.get("nyc", False)),
                county=p.get("county", p["code"] if p["kind"] in ("area", "city") else ""),
                cbd=bool(p.get("cbd", False)))
        home = mod.OPERATIONS["home_base"]
        if home not in places:
            raise ValueError(f"OPERATIONS['home_base'] {home!r} is not a place code")
        for a, b in getattr(mod, "POPULAR_JOURNEYS", []):
            if a not in places or b not in places:
                raise ValueError(f"POPULAR_JOURNEYS has unknown place in {(a, b)!r}")
        unknown = set(mod.OPERATIONS["authority"]) - set(ROUTE_CLASSES)
        if unknown:
            raise ValueError(f"OPERATIONS['authority'] has unknown route classes: {sorted(unknown)}")
        scheduling = dict(getattr(mod, "SCHEDULING", {"buffer_after_min": {}, "heavy_days": {}}))
        missing = {"airport_arrival", "hourly", "standard", "block"} - set(scheduling["buffer_after_min"])
        if missing:
            raise ValueError(f"SCHEDULING['buffer_after_min'] is missing {sorted(missing)}")
        pricing = dict(mod.PRICING)
        for a, b in pricing.get("road_miles", {}):
            if a not in places or b not in places:
                raise ValueError(f"PRICING['road_miles'] has unknown place in {(a, b)!r}")
        tariff = pricing["tariff"]
        named = set(tariff.get("shore_counties", ()))
        for region in ("nj", "ny_ct"):
            named |= set(tariff[region].get("airport_cents", {}))
        unknown = named - set(places)
        if unknown:
            raise ValueError(f"PRICING['tariff'] names unknown places: {sorted(unknown)}")
        _check_plans(pricing, set(places))
        if pricing.get("measured_roads"):
            pricing["roads"] = Roads.load(Path(mod.__file__).resolve().parent / pricing["measured_roads"],
                                          {code: x.point for code, x in places.items()})
        tested = pricing.get("tested_trips")
        if tested and tested.get("file"):         # the trips Uber was read on, at their typical price
            doc = json.loads((Path(mod.__file__).resolve().parent / tested["file"]).read_text(encoding="utf-8"))
            trips = tuple(doc["trips"])
            unknown = {t["to"] if isinstance(t["to"], str) else t["to"]["county"] for t in trips} - set(places)
            if unknown:
                raise ValueError(f"{tested['file']} names unknown places: {sorted(unknown)}")
            if any("price_cents" not in t for t in trips):
                raise ValueError(f"{tested['file']} has trips without a price: run tools/tested_trips.py")
            pricing["tested_trips"] = {**tested, "trips": trips}
        cat = cls(places=Places(places), params=pricing, authority=dict(mod.OPERATIONS["authority"]),
                  vehicle=dict(mod.VEHICLE), driver=dict(mod.DRIVER), policy=dict(mod.POLICY),
                  amenities=dict(mod.AMENITIES), home_base=home,
                  pricing_approved=bool(pricing["approved"]), pricing_version=f"{pricing['version']}/{pricing['plan']}",
                  scheduling=scheduling)
        bench_cfg = pricing.get("uber_benchmark")          # shown beside our prices, never used to set them
        if bench_cfg:
            from . import uber
            bench = uber.load(Path(mod.__file__).resolve().parent / bench_cfg["file"], tip=bench_cfg["tip"],
                              exclude={tuple(x) for x in bench_cfg.get("exclude", [])},
                              extra=bench_cfg.get("extra", []), side=bench_cfg.get("side", "average"))
            unknown = {c for pair in bench.anchors for c in pair} - set(places)
            if unknown:
                raise ValueError(f"benchmark names unknown places: {sorted(unknown)}")
            cat = replace(cat, uber=bench)
        return cat


def _check_plans(pricing: Mapping, places: set[str]) -> None:
    """The price plans (data.PRICING["plans"]) and Elite's prices: a misspelt plan, group or airport, or a position that
    isn't between the two fixed prices, stops the site from starting instead of setting a wrong price."""
    plans = pricing["plans"]
    if pricing["plan"] not in plans:
        raise ValueError(f"PRICING['plan'] is {pricing['plan']!r}; the plans are {', '.join(plans)}")
    for name, plan in plans.items():
        if set(plan) != set(PLAN_GROUPS):
            raise ValueError(f"PRICING['plans'][{name!r}] needs exactly these groups: {', '.join(PLAN_GROUPS)}")
        if not all(0 <= at <= 1 for at in plan.values()):
            raise ValueError(f"PRICING['plans'][{name!r}] has a position outside 0 (Uber) to 1 (Elite)")
    if not 0 < pricing["sedan_share"] <= 1:
        raise ValueError("PRICING['sedan_share'] must be above 0 and at most 1")
    if set(pricing["unread"]) - {"city", "nj", "ny_ct"}:
        raise ValueError("PRICING['unread'] is by where the other end is: city, nj, ny_ct")
    unknown = {code for codes in (pricing["elite"]["airport_cents"], pricing["elite"]["to_manhattan_cents"],
                                  *pricing["unread"].values()) for code in codes} - places
    if unknown:
        raise ValueError(f"PRICING['elite'] or ['unread'] names unknown places: {sorted(unknown)}")


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    import data
    return Catalog.from_module(data)
