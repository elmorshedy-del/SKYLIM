"""Addresses as places: a rider's own pickup or drop-off, priced like any place in data.PLACES.

A rider who picks an address from the address box gets a point code for it: what pricing needs to know about the
address — where it is, its state, its county — in one string that the browser hands back with the quote, the pickup
times and the reservation:

    pt.<base64url JSON>.<base64url signature>    JSON: {"a": [lat, lon], "s": "NJ", "c": "essex", "t": "Montclair, NJ"}

The point is the address itself where Google finds it (app/services/maps.py), else its town's ("w": 1) or its ZIP
code's (app/domain/towns.py). A town is priced as on the Pricing page's fare map: on the road model, never on Google's
roads, so the map and the quote agree.

The server signs what it resolved (HMAC-SHA256 with a key derived from SECRET_KEY), so a browser can't move a point or
change its county; the signature is checked where a code comes in from outside (app/web/public_api.py, a ride change),
and a code stored with a quote is trusted from then on. No street address is in the code, only the town ("t"), so the
code is safe to keep with a quote and to show in a route ("Montclair, NJ → JFK").

A point takes its crossing time, MTA crossings, region and New York City status from the catalog place of its county
("c": a place code — the county or borough it is in, or the nearest area in its state), and the Manhattan congestion
zone from where it is. Catalog.places resolves point codes (catalog.Places), so every `cat.places[code]` takes either.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
from typing import Mapping, Optional

from . import geo
from .catalog import STATES, Catalog, Place

PREFIX = "pt."
KIND = "address"
GROUP = "Address"
MAX_LEN = 400                  # a code is about 130 characters; anything much longer isn't one of ours
LABEL_LEN = 80

SOUTH_WEST, NORTH_EAST = (38.85, -75.85), (42.25, -71.75)        # the area we serve lies between these two corners
PHILADELPHIA, PHILADELPHIA_MILES = (39.9526, -75.1652), 30       # its suburbs: this far from its centre
# County names that aren't simply "<place code> County"
COUNTIES = {("NY", "New York County"): "manhattan", ("NY", "Kings County"): "brooklyn",
            ("NY", "Queens County"): "queens", ("NY", "Bronx County"): "bronx", ("NY", "Richmond County"): "staten",
            ("NY", "Orange County"): "orange-ny", ("PA", "Philadelphia County"): "philadelphia"}

# The Manhattan congestion zone: Manhattan south of 60th Street (the street runs about 29° off true north, so the
# line is drawn through its west and east ends).
CBD_WEST, CBD_EAST = (40.7720, -73.9920), (40.7590, -73.9580)


def is_point(code: object) -> bool:
    return isinstance(code, str) and code.startswith(PREFIX)


def signing_key(secret: str) -> bytes:
    """The key point codes are signed with, derived from the app's SECRET_KEY (never the secret itself)."""
    return hashlib.sha256(b"celeste/point-code/v1:" + secret.encode()).digest()


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sig(payload: str, key: bytes) -> str:
    return _b64e(hmac.new(key, payload.encode(), hashlib.sha256).digest()[:16])


def encode(*, lat: float, lon: float, state: str, county: str, label: str, key: bytes, town: bool = False) -> str:
    """A signed point code for an address the server resolved, or for its town (or ZIP code)."""
    if state not in STATES:
        raise ValueError(f"no service in {state!r}")
    body = {"a": [round(float(lat), 5), round(float(lon), 5)], "s": state, "c": county or "",
            "t": " ".join(label.split())[:LABEL_LEN], **({"w": 1} if town else {})}
    payload = _b64e(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode())
    return f"{PREFIX}{payload}.{_sig(payload, key)}"


def verify(code: object, key: bytes) -> bool:
    """Whether a point code is one this server signed (and still reads)."""
    if not is_point(code) or len(code) > MAX_LEN:
        return False
    payload, _, sig = code[len(PREFIX):].rpartition(".")
    return bool(payload) and hmac.compare_digest(sig, _sig(payload, key)) and fields(code) is not None


def fields(code: object) -> Optional[dict]:
    """{lat, lon, state, county, label, town} of a point code, or None if it isn't one. Not checked: verify() first
    where a code comes from outside."""
    if not is_point(code) or len(code) > MAX_LEN:
        return None
    payload, _, sig = code[len(PREFIX):].rpartition(".")
    if not payload or not sig:
        return None
    try:
        body = json.loads(_b64d(payload))
        lat, lon = (float(x) for x in body["a"])
        state, county, label = body["s"], body.get("c", ""), body["t"]
    except (ValueError, KeyError, TypeError):
        return None
    if (state not in STATES or not isinstance(county, str) or not isinstance(label, str) or not label.strip()
            or not (math.isfinite(lat) and math.isfinite(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180)):
        return None
    return {"lat": lat, "lon": lon, "state": state, "county": county[:40], "label": label[:LABEL_LEN],
            "town": body.get("w") == 1}


def is_exact(code: object) -> bool:
    """Whether the code stands for an address found on the map, not for its town."""
    f = fields(code)
    return bool(f) and not f["town"]


def served(state: str, lat: float, lon: float) -> bool:
    """Whether we drive there: New Jersey, Connecticut, New York up to the Catskills, and Philadelphia with its
    suburbs."""
    if not (SOUTH_WEST[0] <= lat <= NORTH_EAST[0] and SOUTH_WEST[1] <= lon <= NORTH_EAST[1]):
        return False
    if state == "PA":
        return geo.haversine_mi((lat, lon), PHILADELPHIA) <= PHILADELPHIA_MILES
    return state in STATES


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


def in_cbd(lat: float, lon: float) -> bool:
    """South of the 60th Street line (the caller checks the point is in Manhattan)."""
    (lat1, lon1), (lat2, lon2) = CBD_WEST, CBD_EAST
    return lat < lat1 + (lat2 - lat1) / (lon2 - lon1) * (lon - lon1)


def place(code: str, catalog_places: Mapping[str, Place]) -> Optional[Place]:
    """The Place a point code stands for, its crossing times and status taken from its county's catalog place."""
    f = fields(code)
    if f is None:
        return None
    home = catalog_places.get(f["county"]) if f["county"] else None
    manhattan = f["county"] == "manhattan"
    return Place(code=code, name=f["label"], short=f["label"], kind=KIND, state=f["state"], group=GROUP,
                 lat=f["lat"], lon=f["lon"], crossing_min=home.crossing_min if home else 0,
                 mta=home.mta if home else 0, region=home.region if home else "", nyc=bool(home and home.nyc),
                 county=f["county"], cbd=manhattan and in_cbd(f["lat"], f["lon"]))
