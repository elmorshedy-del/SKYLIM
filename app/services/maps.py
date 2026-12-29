"""Exact addresses: address search as the rider types, the chosen address's place, and the road distance and tolls
between a pickup and a drop-off — so a quote is priced on the rider's own addresses, as Uber prices. With a key, by
Google Maps Platform; without one, past the day's cap or when Google fails, by our own list of towns and ZIP codes
(domain/towns.py), the road model (rates.road_miles) and the crossings.

    suggest(cat, text, session)  Places API (New) Autocomplete, United States, inside the service area; else the town
                                 list, whose suggestions are places to quote already
    resolve(cat, id, session,    Place Details (New), Essentials fields only -> a signed point code (domain/points.py);
            text)                the catalog's code for an airport; the town list's for a town, a ZIP code or a borough
                                 as a whole, so it costs what the fare map shows
    with_routes(cat, codes)      Routes API (Compute Routes, without live traffic): road miles and the toll estimate
                                 (E-ZPass) for each leg with an exact address, in the direction its crossings are
                                 paid, put in the catalog's params["road_miles"] and params["route_tolls"] for
                                 rates.road_miles and rates.trip_tolls_cents

Every call goes through the server with one key (GOOGLE_MAPS_API_KEY: never sent to the browser). What a day's calls
cost is capped (MAPS_DAILY_DOLLARS), so a bot can't run up the bill. A route with tolls is a dearer request (MAPS_TOLLS
turns it off: the crossings are priced instead).
Google's terms: "Google Maps" stands under its suggestions, in Google's style, and a line sets them apart from ours
(static/site.js, site.css); the Privacy and Terms pages name Google while the key is set (app/web/site.py). Its answers
are used and not kept, neither its miles nor its tolls (quotes.create_quote), except the point of an address a trip is
quoted from or to: that may stay 30 days, then purge() puts the town's in its place.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import replace
from datetime import date, datetime
from typing import NoReturn, Optional

import httpx
import psycopg
from psycopg import sql

from ..config import get_settings
from ..domain import geo, points, towns
from ..domain.catalog import Catalog, Place

log = logging.getLogger("celeste.maps")

AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
DETAILS_URL = "https://places.googleapis.com/v1/places/{id}"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
DETAIL_FIELDS = "id,formattedAddress,shortFormattedAddress,location,addressComponents,types"   # Essentials only
SUGGEST_FIELDS = ("suggestions.placePrediction.placeId,suggestions.placePrediction.text,"
                  "suggestions.placePrediction.structuredFormat,suggestions.placePrediction.types")
SERVICE_AREA = {corner: dict(zip(("latitude", "longitude"), at))
                for corner, at in (("low", points.SOUTH_WEST), ("high", points.NORTH_EAST))}
TIMEOUT = httpx.Timeout(4.0, connect=2.0)
METERS_PER_MILE = 1609.344

# Google's list price of a call, in cents (December 2026, developers.google.com/maps/billing-and-pricing/pricing). A
# month's first 10,000 searches, 10,000 addresses, and 1,000 routes with tolls or 10,000 without are free.
SEARCH, ADDRESS, ROUTE, ROUTE_WITH_TOLLS = 0.283, 0.5, 0.5, 1.5
PRECISE = {"street_address", "premise", "subpremise", "establishment", "point_of_interest"}
TOWN = {"locality", "sublocality", "neighborhood", "administrative_area_level_3", "postal_code", "postal_town"}
TOO_WIDE = {"administrative_area_level_1", "administrative_area_level_2", "country"}       # a state or a county
AIRPORT_TYPES = {"airport", "international_airport"}
SNAP_MILES, SNAP_AIRPORT_MILES = 1.0, 4.0


class MapsError(Exception):
    """An address that can't be used (outside the service area, not found); the message is the rider's."""


# ------------------------------------------------------------------ switch, budget, calls
def enabled() -> bool:
    return bool(get_settings().google_maps_api_key)


def signing_key() -> bytes:
    return points.signing_key(get_settings().secret_key)


_spent = {"day": None, "cents": 0.0, "full": False}
_spent_lock = threading.Lock()


def _spend(cents: float) -> bool:
    """Whether the day's budget has room for a call at this price; if it has, the call is counted."""
    with _spent_lock:
        today, dollars = date.today(), get_settings().maps_daily_dollars
        if _spent["day"] != today:
            _spent.update(day=today, cents=0.0, full=False)
        if _spent["cents"] + cents > dollars * 100:
            if not _spent["full"]:
                log.warning("Google Maps: the day's $%.2f is used up; our own towns answer until tomorrow", dollars)
            _spent["full"] = True
            return False
        _spent["cents"] += cents
        return True


def _call(method: str, url: str, fields: str, cents: float, **kw) -> Optional[dict]:
    """Google's answer to one call, or None when it can't be had: no key, the day's budget used up, or a failure."""
    key = get_settings().google_maps_api_key
    if not key or not _spend(cents):
        return None
    try:
        r = httpx.request(method, url, timeout=TIMEOUT, headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields},
                          **kw)
    except httpx.HTTPError as e:
        log.warning("Google Maps unreachable (%s): %s", url.split("/v")[0], type(e).__name__)
        return None
    if r.status_code != 200:
        # the body names the problem (key restrictions, an API not enabled, quota) and never holds the key
        log.warning("Google Maps answered %s for %s: %s", r.status_code, url.split("?")[0], r.text[:300])
        return None
    try:
        return r.json()
    except ValueError:
        return None


# ------------------------------------------------------------------ address search
def suggest(cat: Catalog, text: str, session: str) -> dict:
    """What the address box offers for the text so far: {"suggestions": [...], "note"}. The town list's (towns.search);
    with Google, its airports, boroughs and towns as a whole, then Google's addresses and places."""
    own = towns.search(cat, text, signing_key())
    found = _google_suggest(text, session)
    if not found:
        return own
    whole = [s for s in own["suggestions"] if not s["address"]
             or not points.is_point(s["code"]) and cat.places[s["code"]].is_airport]
    return {"suggestions": [*whole[:3], *found][:towns.LIMIT], "note": ""}


def _google_suggest(text: str, session: str) -> list[dict]:
    """Google's addresses and places for the text: [{"id", "main", "secondary"}], at most five. Its towns are left out:
    ours are priced as on the fare map."""
    q = " ".join(text.split())[:120]
    if len(q) < 3 or not enabled():
        return []
    j = _call("POST", AUTOCOMPLETE_URL, SUGGEST_FIELDS, SEARCH, json={
        "input": q, "sessionToken": session, "includedRegionCodes": ["us"],
        "locationRestriction": {"rectangle": SERVICE_AREA}, "languageCode": "en"})
    if j is None:
        return []
    out = []
    for s in j.get("suggestions", []):
        pp = s.get("placePrediction")
        types = set((pp or {}).get("types") or [])
        if not pp or not pp.get("placeId") or types & (TOWN | TOO_WIDE) and not types & PRECISE:
            continue
        fmt = pp.get("structuredFormat") or {}
        main = (fmt.get("mainText") or {}).get("text") or (pp.get("text") or {}).get("text", "")
        out.append({"id": pp["placeId"], "main": main[:120],
                    "secondary": ((fmt.get("secondaryText") or {}).get("text") or "")[:120]})
    return out[:5]


def _component(comps: list[dict], kind: str, short: bool = False) -> str:
    for c in comps:
        if kind in c.get("types", []):
            return (c.get("shortText") if short else c.get("longText")) or ""
    return ""


def _airport(cat: Catalog, lat: float, lon: float, types: set) -> Optional[Place]:
    """The catalog airport an address is at: within a mile of it, or within four when Google calls it an airport."""
    best = min((cat.places[c] for c in cat.places if cat.places[c].is_airport),
               key=lambda p: geo.haversine_mi(p.point, (lat, lon)), default=None)
    if best is None:
        return None
    d = geo.haversine_mi(best.point, (lat, lon))
    return best if d <= SNAP_MILES or (types & AIRPORT_TYPES and d <= SNAP_AIRPORT_MILES) else None


def resolve(cat: Catalog, place_id: str, session: str, text: str, today: date) -> dict:
    """The place for a chosen suggestion of Google's (`text`: as it was shown): {"code", "label", "address",
    "precise"}. An airport is the catalog's airport (its terminals, wait and airport amount); a town, a ZIP code or a
    borough as a whole is the town list's, as is an address Google can't look up now; any other address is a signed
    point code that carries the day (points.KEEP). Raises MapsError for an address we can't serve."""
    found = _call("GET", DETAILS_URL.format(id=place_id), DETAIL_FIELDS, ADDRESS, params={"sessionToken": session})
    if found is None:
        return _listed(cat, text) or _refuse("We couldn't look up that address just now. Please try again.")
    loc, comps = found.get("location") or {}, found.get("addressComponents") or []
    types = set(found.get("types") or [])
    try:
        lat, lon = float(loc["latitude"]), float(loc["longitude"])
    except (KeyError, TypeError, ValueError):
        _refuse("We couldn't find that address on the map. Please try another.")
    state = _component(comps, "administrative_area_level_1", short=True)
    if _component(comps, "country", short=True) != "US" or not points.served(state, lat, lon):
        _refuse(towns.FAR_AWAY)
    address = found.get("formattedAddress", "").removesuffix(", USA")
    airport = _airport(cat, lat, lon, types)
    if airport:
        return {"code": airport.code, "label": airport.short, "address": address, "precise": False}
    if types & TOWN and not types & PRECISE:
        listed = _listed(cat, address)
        if listed:
            return listed
    county = points.county_code(cat, state, _component(comps, "administrative_area_level_2"), lat, lon)
    town = (_component(comps, "sublocality_level_1") or _component(comps, "locality")
            or _component(comps, "postal_town") or _component(comps, "administrative_area_level_3")
            or _component(comps, "neighborhood") or _component(comps, "administrative_area_level_2"))
    label = f"{town}, {state}" if town else address[:60] or state
    code = points.encode(lat=lat, lon=lon, state=state, county=county, label=label, key=signing_key(), found=today)
    return {"code": code, "label": label, "address": address, "precise": bool(types & PRECISE)}


def _refuse(message: str) -> NoReturn:
    raise MapsError(message)


def _listed(cat: Catalog, text: str) -> Optional[dict]:
    """The town list's place for a text that names one ("Montclair, NJ", "12 Prospect Ave, Montclair, NJ")."""
    match = next(iter(towns.search(cat, text.removesuffix(", USA"), signing_key())["suggestions"]), None)
    if not match or not match["sure"]:
        return None
    return {"code": match["code"], "label": match["main"], "address": match["address"], "precise": False}


# ------------------------------------------------------------------ road distance and tolls
TOLL_PASSES = ["US_NJ_EZPASSNJ", "US_NY_EZPASSNY"]       # E-ZPass, as the car pays
ROUTE_FIELDS = "routes.distanceMeters,routes.duration"
TOLL_FIELDS = ROUTE_FIELDS + ",routes.travelAdvisory.tollInfo"
EAST, WEST = {"NY", "CT"}, {"NJ", "PA"}


def paying_direction(a: Place, b: Place) -> tuple[Place, Place]:
    """A leg in the direction its crossings are paid, so a journey and its return have one price (rates: the same
    both ways): from New Jersey or Pennsylvania into New York or Connecticut (the Port Authority's Hudson crossings
    are paid going east), from New Jersey into Pennsylvania (the Delaware bridges are paid going west), otherwise in
    a fixed order."""
    for first, second in ((WEST, EAST), ({"NJ"}, {"PA"})):
        if a.state in first and b.state in second:
            return a, b
        if b.state in first and a.state in second:
            return b, a
    return (a, b) if (a.lat, a.lon) <= (b.lat, b.lon) else (b, a)


def _cents(money: dict) -> Optional[int]:
    """Google's Money ({"currencyCode", "units", "nanos"}) in US cents; None for another currency."""
    if not isinstance(money, dict) or money.get("currencyCode", "USD") != "USD":
        return None
    try:
        return round(int(money.get("units") or 0) * 100 + int(money.get("nanos") or 0) / 10_000_000)
    except (TypeError, ValueError):
        return None


def tolls_cents(route: dict) -> Optional[int]:
    """The tolls on a route Google computed with TOLLS (travelAdvisory.tollInfo), in cents: 0 where it has none,
    None where it has tolls Google can't price (the crossings are priced then)."""
    info = (route.get("travelAdvisory") or {}).get("tollInfo")
    if info is None:
        return 0
    prices = [c for c in (_cents(m) for m in info.get("estimatedPrice") or []) if c is not None]
    return prices[0] if prices else None


def route(a: Place, b: Place) -> Optional[dict]:
    """Google's route between two places without live traffic, in the direction its crossings are paid
    (paying_direction): {"miles", "tolls_cents"} — tolls None when MAPS_TOLLS is off or Google can't price them.
    None when it can't be had."""
    a, b = paying_direction(a, b)
    tolls = get_settings().maps_tolls
    body = {"origin": {"location": {"latLng": {"latitude": a.lat, "longitude": a.lon}}},
            "destination": {"location": {"latLng": {"latitude": b.lat, "longitude": b.lon}}},
            "travelMode": "DRIVE", "routingPreference": "TRAFFIC_UNAWARE", "units": "IMPERIAL"}
    if tolls:
        body.update(extraComputations=["TOLLS"], routeModifiers={"tollPasses": TOLL_PASSES})
    j = _call("POST", ROUTES_URL, TOLL_FIELDS if tolls else ROUTE_FIELDS, ROUTE_WITH_TOLLS if tolls else ROUTE,
              json=body)
    try:
        found = j["routes"][0] if j else None
        meters = float(found["distanceMeters"]) if found else None
    except (KeyError, IndexError, TypeError, ValueError):
        found, meters = None, None
    if meters is None or meters <= 0:
        return None
    return {"miles": round(meters / METERS_PER_MILE, 2), "tolls_cents": tolls_cents(found) if tolls else None}


def with_routes(cat: Catalog, codes) -> tuple[Catalog, str]:
    """The catalog with Google's road miles and toll estimate for every leg of this route (codes in turn; None
    skipped) that has an exact address, and how the legs with one were measured: "google", "model" (Google couldn't
    be reached: the road model and the crossings) or "" (no exact address). Legs between catalog places and towns keep
    the published distances, the road model and the crossings, so the website's prices and quotes agree."""
    codes = [c for c in codes if c]
    legs = [(a, b) for a, b in zip(codes, codes[1:]) if a != b and (points.is_exact(a) or points.is_exact(b))]
    if not legs:
        return cat, ""
    miles, tolls, how = dict(cat.params.get("road_miles", {})), dict(cat.params.get("route_tolls") or {}), "google"
    for a, b in legs:
        r = route(cat.places[a], cat.places[b]) if enabled() else None
        if r is None:
            how = "model"
            continue
        miles[(a, b)] = r["miles"]
        if r["tolls_cents"] is not None:
            tolls[(a, b)] = r["tolls_cents"]
    return replace(cat, params={**cat.params, "road_miles": miles, "route_tolls": tolls}), how


# ------------------------------------------------------------------ Google's points, kept no longer than it allows
STORED = {"quotes": {"origin": "text", "destination": "text", "snapshot": "jsonb"},     # where a trip keeps its places
          "reservations": {"start_place": "text", "end_place": "text"},
          "bookings": {"stops": "jsonb", "dropoff_place": "text"},
          "ride_changes": {"before": "jsonb", "after": "jsonb"}}


def purge(conn: psycopg.Connection, cat: Catalog, now: datetime) -> int:
    """Put the town's point (towns.stand_in) in place of every stored address's that Google found more than
    points.KEEP ago. The trip keeps its name, its price and the address as the rider gave it. Returns how many
    addresses it was; the background sweep runs it once a day (app/main.py)."""
    done = set()
    for table, columns in STORED.items():
        for column, kind in columns.items():
            part = {"t": sql.Identifier(table), "c": sql.Identifier(column), "kind": sql.SQL(kind)}
            stored = conn.execute(sql.SQL(
                "SELECT DISTINCT (regexp_matches({c}::text, %s, 'g'))[1] AS code FROM {t} WHERE {c}::text LIKE %s"
                ).format(**part), (rf"({points.EXACT}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)", f"%{points.EXACT}.%")).fetchall()
            for code in (r["code"] for r in stored if points.outdated(r["code"], now.date())):
                conn.execute(sql.SQL(
                    "UPDATE {t} SET {c} = replace({c}::text, %s, %s)::{kind} WHERE strpos({c}::text, %s) > 0"
                    ).format(**part), (code, towns.stand_in(cat, code, signing_key()), code))
                done.add(code)
    if done:
        log.info("Google Maps: %d stored addresses now have their town's point", len(done))
    return len(done)
