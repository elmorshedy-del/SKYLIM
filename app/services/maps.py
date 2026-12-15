"""Exact addresses (Google Maps Platform): address search as the rider types, the chosen address's place, and the
road distance between a pickup and a drop-off — so a quote is priced on the rider's own addresses, as Uber prices.

    suggest(text, session)       Places API (New) Autocomplete, United States, inside the service area
    resolve(place_id, session)   Place Details (New), Essentials fields only -> a signed point code (domain/points.py),
                                 or the catalog's code for an airport, a borough or a county as a whole
    with_road_miles(cat, codes)  Routes API (Compute Routes, without live traffic): road miles for each leg with an
                                 exact address, put in the catalog's params["road_miles"] for rates.road_miles

Every call goes through the server with one key (GOOGLE_MAPS_API_KEY: never sent to the browser). Results are kept
in memory — suggestions 10 minutes, places and routes 24 hours (Google allows coordinates to be kept up to 30 days) —
and the calls a day are capped (MAPS_DAILY_LIMIT), so a bot can't run up the bill. Without a key, past the cap or
when Google fails, the site works as before: the place list, priced on the road model (rates.road_miles).
Google's terms: show "powered by Google" with the suggestions (static/site.js does), and use the results with Google
Maps services only.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from datetime import date
from typing import Optional

import httpx

from ..config import get_settings
from ..domain import geo, points
from ..domain.catalog import Catalog, Place

log = logging.getLogger("celeste.maps")

AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
DETAILS_URL = "https://places.googleapis.com/v1/places/{id}"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
DETAIL_FIELDS = "id,formattedAddress,shortFormattedAddress,location,addressComponents,types"   # Essentials only
SUGGEST_FIELDS = ("suggestions.placePrediction.placeId,suggestions.placePrediction.text,"
                  "suggestions.placePrediction.structuredFormat,suggestions.placePrediction.types")
# New Jersey, New York City and its counties, Philadelphia and Connecticut, as one rectangle
SERVICE_AREA = {"low": {"latitude": 38.85, "longitude": -75.85}, "high": {"latitude": 42.25, "longitude": -71.75}}
TIMEOUT = httpx.Timeout(4.0, connect=2.0)
METERS_PER_MILE = 1609.344

SUGGEST_TTL, PLACE_TTL, ROUTE_TTL = 600, 24 * 3600, 24 * 3600
PRECISE = {"street_address", "premise", "subpremise", "establishment", "point_of_interest"}
WHOLE_AREA = {"administrative_area_level_2", "sublocality_level_1", "sublocality"}    # a county or a borough
AIRPORT_TYPES = {"airport", "international_airport"}
SNAP_MILES, SNAP_AIRPORT_MILES = 1.0, 4.0
# Google's county names that aren't simply "<place code> County"
COUNTIES = {("NY", "New York County"): "manhattan", ("NY", "Kings County"): "brooklyn",
            ("NY", "Queens County"): "queens", ("NY", "Bronx County"): "bronx", ("NY", "Richmond County"): "staten",
            ("NY", "Orange County"): "orange-ny", ("PA", "Philadelphia County"): "philadelphia"}


class MapsError(Exception):
    """An address that can't be used (outside the service area, not found); the message is the rider's."""


# ------------------------------------------------------------------ switch, budget, memory
def enabled() -> bool:
    return bool(get_settings().google_maps_api_key)


def signing_key() -> bytes:
    return points.signing_key(get_settings().secret_key)


class _Memory:
    """A small time-limited cache, safe across the server's threads."""

    def __init__(self, ttl: int, size: int):
        self.ttl, self.size, self._d, self._lock = ttl, size, {}, threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._d.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
            self._d.pop(key, None)
            return None

    def put(self, key, value) -> None:
        with self._lock:
            if len(self._d) >= self.size:
                self._d.clear()
            self._d[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


_suggestions, _places, _routes = _Memory(SUGGEST_TTL, 2000), _Memory(PLACE_TTL, 5000), _Memory(ROUTE_TTL, 20000)
_budget = {"day": None, "calls": 0}
_budget_lock = threading.Lock()


def _spend() -> bool:
    """One call to Google today, if the day's cap allows it."""
    with _budget_lock:
        today = date.today()
        if _budget["day"] != today:
            _budget.update(day=today, calls=0)
        if _budget["calls"] >= get_settings().maps_daily_limit:
            return False
        _budget["calls"] += 1
        return True


def forget() -> None:
    """Drop everything remembered (tests, and a key change)."""
    for m in (_suggestions, _places, _routes):
        m.clear()
    with _budget_lock:
        _budget.update(day=None, calls=0)


def _post(url: str, body: dict, fields: str) -> Optional[dict]:
    return _call("POST", url, fields, json=body)


def _call(method: str, url: str, fields: str, **kw) -> Optional[dict]:
    key = get_settings().google_maps_api_key
    if not key or not _spend():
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
def suggest(text: str, session: str) -> list[dict]:
    """Addresses and places for what the rider has typed so far: [{"id", "main", "secondary"}], at most five."""
    q = " ".join(text.split())[:120]
    if len(q) < 3 or not enabled():
        return []
    hit = _suggestions.get(q.lower())
    if hit is not None:
        return hit
    j = _post(AUTOCOMPLETE_URL, {"input": q, "sessionToken": session, "includedRegionCodes": ["us"],
                                 "locationRestriction": {"rectangle": SERVICE_AREA}, "languageCode": "en"},
              SUGGEST_FIELDS)
    if j is None:
        return []
    out = []
    for s in j.get("suggestions", []):
        pp = s.get("placePrediction")
        if not pp or not pp.get("placeId"):
            continue
        fmt = pp.get("structuredFormat") or {}
        main = (fmt.get("mainText") or {}).get("text") or (pp.get("text") or {}).get("text", "")
        out.append({"id": pp["placeId"], "main": main[:120],
                    "secondary": ((fmt.get("secondaryText") or {}).get("text") or "")[:120]})
    out = out[:5]
    _suggestions.put(q.lower(), out)
    return out


def _component(comps: list[dict], kind: str, short: bool = False) -> str:
    for c in comps:
        if kind in c.get("types", []):
            return (c.get("shortText") if short else c.get("longText")) or ""
    return ""


def county_code(cat: Catalog, state: str, county: str, lat: float, lon: float) -> str:
    """The catalog place an address's county is (data.PLACES), or the nearest area or city in its state."""
    fixed = {code: cat.places[code] for code in cat.places}
    code = COUNTIES.get((state, county))
    if code is None and county:
        guess = county.removesuffix(" County").strip().lower().replace(" ", "-")
        if guess in fixed and fixed[guess].state == state and fixed[guess].kind in ("area", "city"):
            code = guess
    if code is None:
        near = [p for p in fixed.values() if p.state == state and p.kind in ("area", "city")]
        if near:
            code = min(near, key=lambda p: geo.haversine_mi(p.point, (lat, lon))).code
    return code or ""


def _airport(cat: Catalog, lat: float, lon: float, types: set) -> Optional[Place]:
    """The catalog airport an address is at: within a mile of it, or within four when Google calls it an airport."""
    best = min((cat.places[c] for c in cat.places if cat.places[c].is_airport),
               key=lambda p: geo.haversine_mi(p.point, (lat, lon)), default=None)
    if best is None:
        return None
    d = geo.haversine_mi(best.point, (lat, lon))
    return best if d <= SNAP_MILES or (types & AIRPORT_TYPES and d <= SNAP_AIRPORT_MILES) else None


def resolve(cat: Catalog, place_id: str, session: str) -> dict:
    """The place for a chosen suggestion: {"code", "label", "address", "precise"}. An airport is the catalog's
    airport (its terminals, wait and airport amount); a borough or county as a whole is the catalog's place; any other
    address is a signed point code. Raises MapsError for an address we can't serve."""
    if not enabled():
        raise MapsError("Address search is not available right now. Choose an area from the list.")
    found = _places.get(place_id)
    if found is None:
        found = _call("GET", DETAILS_URL.format(id=place_id), DETAIL_FIELDS, params={"sessionToken": session})
        if found is None:
            raise MapsError("We couldn't look up that address just now. Please try again, or choose an area.")
        _places.put(place_id, found)
    loc, comps = found.get("location") or {}, found.get("addressComponents") or []
    types = set(found.get("types") or [])
    try:
        lat, lon = float(loc["latitude"]), float(loc["longitude"])
    except (KeyError, TypeError, ValueError):
        raise MapsError("We couldn't find that address on the map. Please try another.")
    state = _component(comps, "administrative_area_level_1", short=True)
    if _component(comps, "country", short=True) != "US" or state not in ("NJ", "NY", "PA", "CT"):
        raise MapsError("We drive in New Jersey, New York, Connecticut and Philadelphia. Please choose an address "
                        "there.")
    address = found.get("formattedAddress", "").removesuffix(", USA")
    airport = _airport(cat, lat, lon, types)
    if airport:
        return {"code": airport.code, "label": airport.short, "address": address, "precise": False}
    county = county_code(cat, state, _component(comps, "administrative_area_level_2"), lat, lon)
    if types & WHOLE_AREA and not types & PRECISE and county in cat.places:
        whole = cat.places[county]
        return {"code": whole.code, "label": whole.short, "address": "", "precise": False}
    town = (_component(comps, "sublocality_level_1") or _component(comps, "locality")
            or _component(comps, "postal_town") or _component(comps, "administrative_area_level_3")
            or _component(comps, "neighborhood") or _component(comps, "administrative_area_level_2"))
    label = f"{town}, {state}" if town else address[:60] or state
    code = points.encode(lat=lat, lon=lon, state=state, county=county, label=label, key=signing_key())
    return {"code": code, "label": label, "address": address, "precise": bool(types & PRECISE)}


# ------------------------------------------------------------------ road distance
def road_miles(a: Place, b: Place) -> Optional[float]:
    """Google's driving distance from a to b without live traffic, in miles; None when it can't be had."""
    key = (round(a.lat, 4), round(a.lon, 4), round(b.lat, 4), round(b.lon, 4))
    hit = _routes.get(key)
    if hit is not None:
        return hit
    j = _post(ROUTES_URL, {
        "origin": {"location": {"latLng": {"latitude": a.lat, "longitude": a.lon}}},
        "destination": {"location": {"latLng": {"latitude": b.lat, "longitude": b.lon}}},
        "travelMode": "DRIVE", "routingPreference": "TRAFFIC_UNAWARE", "units": "IMPERIAL"},
        "routes.distanceMeters,routes.duration")
    try:
        meters = float(j["routes"][0]["distanceMeters"]) if j else None
    except (KeyError, IndexError, TypeError, ValueError):
        meters = None
    if meters is None or meters <= 0:
        return None
    miles = round(meters / METERS_PER_MILE, 2)
    _routes.put(key, miles)
    return miles


def with_road_miles(cat: Catalog, codes) -> tuple[Catalog, str]:
    """The catalog with Google's road miles for every leg of this route (codes in turn; None skipped) that has an
    exact address, and how the legs with one were measured: "google", "model" (Google couldn't be reached: the road
    model) or "" (no exact address). Legs between catalog places keep the published distances and the road model, so
    the website's prices and quotes agree."""
    codes = [c for c in codes if c]
    legs = [(a, b) for a, b in zip(codes, codes[1:]) if a != b and (points.is_point(a) or points.is_point(b))]
    if not legs:
        return cat, ""
    known, how = dict(cat.params.get("road_miles", {})), "google"
    for a, b in legs:
        miles = road_miles(cat.places[a], cat.places[b]) if enabled() else None
        if miles is None:
            how = "model"
            continue
        known[(a, b)] = miles
    return replace(cat, params={**cat.params, "road_miles": known}), how
