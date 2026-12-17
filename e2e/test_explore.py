"""Explorers: instead of one planned story, thousands of generated ones.

The stories (test_*.py) each walk one path someone thought of. The explorers walk paths nobody planned:

  * test_explore_lifecycle: Hypothesis plays riders, the owner, Stripe and the clock in random order (book,
    pay, pay late, cancel, approve, decline, pass the chauffeur's buttons, let hours pass, pause instant
    booking, make Stripe resend a message or fail a refund, make the email service stumble, share the car's
    location, stop sharing, have the car's tracker or the chauffeur's phone report — on time, late or timed
    ahead — whether a trip is under way or not...). After every step it checks the rules that must always
    hold: no server error; every status change allowed; money held only for trips going ahead, or refunded,
    or flagged to the owner; the site's money agrees with Stripe's; the calendar held exactly by the trips
    that hold it; every rider told of every change, once; every page still opens; the car's location kept
    only while a trip is under way, and the rider shown the newest position taken; a shared link working
    exactly while it should, telling nothing but the trip's progress and the car's position. When a rule breaks,
    the run prints the history that broke it, step by step.
  * test_explore_api: Schemathesis sends every endpoint of the site's API the strangest requests its
    published schema allows (and some it doesn't). None may get a server error, and every answer must keep
    the promises the schema makes.

  * test_explore_trip_day: the same, on the day of two paid trips, with time moving in minutes: the chauffeur's
    buttons, the car's tracker and the chauffeur's phone, shared links, cancellations — so the trip day and live
    tracking are explored in every run, not only when a random history happens to get that far.

How many histories: E2E_EXPLORE_EXAMPLES (default 60; half that on the trip day), each up to E2E_EXPLORE_STEPS
steps (default 40).

The same histories on every run: the explorers draw from a fixed seed, so whoever runs the suite (a person, a
build server, a test agent following docs/TEST-AGENT.md) gets the same result from the same code. E2E_RANDOM=1
explores new histories instead: failures are remembered in .e2e-cache and replayed first next time, and a failing
history is shrunk to the shortest one that still fails (for up to five minutes).
"""
from __future__ import annotations

import logging
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
from hypothesis import HealthCheck, Phase, settings
from hypothesis.errors import Unsatisfiable
from hypothesis import strategies as st
from hypothesis.database import DirectoryBasedExampleDatabase
from hypothesis.stateful import (Bundle, RuleBasedStateMachine, initialize, invariant, precondition, rule,
                                 run_state_machine_as_test)

from app.config import get_settings
from app.domain.status import (
    ACTIVE_TRIP,
    HOLDS_CALENDAR,
    LABELS,
    OPERATIONAL_NEXT,
    TERMINAL,
    Status,
    label_for,
)
from app.services import notifications
from app.web import deps
from e2e.cast import ADMIN_PASSWORD, OWNER_EMAIL, PEOPLE
from e2e.stage import ET
from e2e.test_tracking import SHARED_FIELDS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = int(os.environ.get("E2E_EXPLORE_EXAMPLES", "60"))
STEPS = int(os.environ.get("E2E_EXPLORE_STEPS", "40"))
RANDOM = os.environ.get("E2E_RANDOM") == "1"         # new histories each run, instead of the same ones (see above)

# Trips riders ask for: airport runs the site takes online (Newark from New Jersey too, since the New Jersey licence
# was switched on), hourly hire, and, more rarely, one it doesn't take online — within New York outside the city,
# which no licence switched on covers (the explorer must get a clear "no", never a broken booking) — and a long one,
# Cape May to JFK, just inside the time limit for a price online (pricing.quoted_personally).
TRANSFERS = [("bergen", "jfk"), ("manhattan", "lga"), ("manhattan", "jfk"), ("westchester", "jfk"), ("manhattan", "ewr"),
             ("hudson", "jfk"), ("queens", "manhattan"), ("nassau", "jfk"), ("essex", "ewr"), ("westchester", "hpn"),
             ("cape-may", "jfk")]
# Most asks are for trips the site takes online; about one in four is one it doesn't (too soon, too many
# people, a route it arranges personally), and must get a clear no.
ROUTES = TRANSFERS[:9] * 3 + TRANSFERS[9:] + [("manhattan", None)] * 3
LEADS_HOURS = [3, 12, 12, 25, 25, 49, 73, 24 * 6, 24 * 21]       # how far ahead the pickup is
WAITS_MINUTES = [1, 20, 45, 3 * 60, 9 * 60, 24 * 60, 3 * 24 * 60]
RIDER_ACTIVE = {Status.REQUESTED, Status.PAYMENT_PENDING, Status.CONFIRMED}
SHAREABLE = {Status.CONFIRMED} | ACTIVE_TRIP          # a rider may share the car's location from confirmation on
# Where the car can be when it reports: Hackensack, on the way, Midtown, the Van Wyck.
SPOTS = [(40.8859, -74.0435), (40.8700, -74.0300), (40.7580, -73.9855), (40.6650, -73.8030)]
# The email a rider must get when their trip reaches a status (requested only when it was asked as a request).
TOLD_RIDER = {"requested": "request_received", "confirmed": "confirmed", "declined": "declined",
              "expired": "expired", "en_route": "en_route", "arrived": "arrived"}
POSTMARK_DOWN = (500, '{"ErrorCode":500,"Message":"Internal server error"}')

CTX: dict = {}          # the stage and story the machine plays on (set by the test before it runs)


@dataclass
class Trip:
    id: str
    ref: str
    token: str
    email: str
    instant: bool
    test: bool = False
    flagged_ever: bool = False
    promised_refund: int = 0           # what the site said it would refund, in total, when the trip was cancelled
    paid_ever: bool = False
    statuses: list[str] = field(default_factory=list)
    share: str | None = None           # the shared link the rider holds now (its token)
    share_ends: datetime | None = None
    old_shares: list[str] = field(default_factory=list)   # links replaced or stopped: they must never work again
    fixes: list[tuple] = field(default_factory=list)      # positions the site said it kept: (lat, lon, taken at)


class Lifecycle(RuleBasedStateMachine):
    """Riders, the owner, Stripe and time, in random order, on a clean site."""

    trips = Bundle("trips")

    def __init__(self):
        super().__init__()
        self.stage, self.story = CTX["stage"], CTX["story"]
        self.stage.reset(self.story.name)
        self.rider = httpx.Client(base_url=self.stage.base, timeout=30, follow_redirects=False)
        self.owner = httpx.Client(base_url=self.stage.base, timeout=30, follow_redirects=False,
                                  headers={"Origin": self.stage.base})
        # the Traccar server that forwards the car tracker's reports, with the site's password
        self.tracker = httpx.Client(base_url=self.stage.base, timeout=30, headers={
            "Authorization": f"Bearer {get_settings().traccar_forward_token}"})
        self._sign_in()
        self.known: dict[str, Trip] = {}
        self.history: list[str] = []
        self.server_errors_seen = 0
        CTX["histories"] += 1

    # ------------------------------------------------------------------ helpers
    def _did(self, what: str) -> None:
        """One step, in words: kept for the report and for a failing history (see the test below)."""
        self.history.append(what)
        CTX["last_history"] = self.history
        CTX["activity"][what.split(":")[0]] += 1

    def _after(self) -> None:
        """What happens on its own right after any step: Stripe delivers what it owes (refund notices) and the
        minute loop runs, as it does every minute in production (so email goes out as it would)."""
        self.stage.tick()

    def _booking(self, trip: Trip) -> dict:
        return self.stage.one("SELECT * FROM bookings WHERE id = %s", trip.id)

    def _in(self, *statuses: Status, flagged: bool = False) -> list[Trip]:
        """The trips now in one of these statuses (or flagged for the owner)."""
        rows = {r["id"]: r for r in self.stage.all("SELECT id::text AS id, status, review_flag FROM bookings")}
        want = {s.value for s in statuses}
        return [t for t in self.known.values() if t.id in rows
                and (rows[t.id]["review_flag"] if flagged else rows[t.id]["status"] in want)]

    def _pick(self, pick: int, *statuses: Status, flagged: bool = False) -> Trip | None:
        """One of those trips, chosen by `pick` in the order they were made (refs are random: never sort by them,
        or a replayed history would choose differently)."""
        found = self._in(*statuses, flagged=flagged)
        return found[pick % len(found)] if found else None

    def _sign_in(self) -> None:
        deps.limiter.reset()
        r = self.owner.post("/admin/login", data={"password": ADMIN_PASSWORD})
        assert r.status_code == 303, f"the owner could not sign in: {r.status_code}"

    def _admin(self, path: str, **form) -> str:
        """An owner action; returns the dashboard's message (or error) it led to. After days pass the owner's
        sign-in has lapsed, as it would: they sign in again and press the button again."""
        deps.limiter.reset()
        r = self.owner.post(path, data=form)
        if r.status_code == 303 and r.headers.get("location", "").endswith("/admin/login"):
            self._sign_in()
            r = self.owner.post(path, data=form)
        # a button for a status the trip has left comes back to the dashboard too, saying the page was out of date
        assert r.status_code == 303, f"POST {path} answered {r.status_code}: {r.text[:300]}"
        q = parse_qs(urlparse(r.headers.get("location", "")).query)
        return (q.get("err") or q.get("msg") or [""])[0]

    def _open_sessions(self, trip: Trip | None = None) -> list:
        now = int(self.stage.clock.now().timestamp())
        return [s for s in self.stage.stripe.sessions.values() if s.status == "open" and s.expires_at > now
                and (trip is None or s.params["metadata"].get("booking_id") == trip.id)]

    @initialize(instant=st.sampled_from([True, True, False]))
    def the_owner_has_chosen(self, instant):
        """A history starts with instant booking on (riders pay at once) or paused (riders send requests)."""
        if not instant:
            self._admin("/admin/instant", enabled="off")
        self._did(f"start: instant booking {'on' if instant else 'paused'}")

    # ------------------------------------------------------------------ riders
    BOOK = dict(person=st.sampled_from(PEOPLE), route=st.sampled_from(ROUTES),
                lead=st.sampled_from(LEADS_HOURS), quarter=st.integers(0, 3),
                party=st.sampled_from([1, 2, 2, 2, 3, 4, 4, 6, 7]), bags=st.sampled_from([0, 1, 2, 2, 3, 5]),
                hours=st.sampled_from([2, 3, 4, 4, 6, 8, 12, 13]), insist=st.sampled_from([False, False, False, True]))

    @rule(target=trips, **BOOK)
    def book(self, person, route, lead, quarter, party, bags, hours, insist):
        return self._book(person, route, lead, quarter, party, bags, hours, insist)

    @rule(target=trips, **BOOK)
    def someone_else_books(self, person, route, lead, quarter, party, bags, hours, insist):
        """The same as book: riders book often, so this step comes up twice as often as the others."""
        return self._book(person, route, lead, quarter, party, bags, hours, insist)

    def _book(self, person, route, lead, quarter, party, bags, hours, insist):
        """Ask for a price, then reserve. When the price says the trip can't be booked the reservation card
        doesn't offer to; now and then the rider's browser sends it anyway (`insist`) and must get a clear no."""
        deps.limiter.reset()
        origin, destination = route
        pickup = (self.stage.clock.now() + timedelta(hours=lead)).astimezone(ZoneInfo(ET))
        pickup = pickup.replace(minute=15 * quarter, second=0, microsecond=0)
        body = {"service": "transfer" if destination else "hourly", "origin": origin, "destination": destination,
                "hours": None if destination else hours, "pickup_local": pickup.strftime("%Y-%m-%dT%H:%M"),
                "passengers": party, "large_bags": bags}
        what = (f"{person.first} asks for {origin} → {destination}" if destination else
                f"{person.first} asks for {hours} h from {origin}") + f", {lead} h ahead, {party} people, {bags} bags"
        q = self.rider.post("/api/quotes", json=body)
        assert q.status_code in (200, 400, 409, 422), f"a quote answered {q.status_code}: {q.text[:300]}"
        if q.status_code != 200:
            CTX["refusals"][f"quote {q.json().get('error')}: {q.json().get('message')}"[:140]] += 1
            self._did(f"quote refused: {what} — {q.json().get('message')}")
            return multiple_none()
        quote = q.json()
        if not quote["bookable"] and not insist:
            self._did(f"not offered: {what} — " + "; ".join(m["message"] for m in quote.get("messages", []))[:120])
            return multiple_none()
        b = self.rider.post("/api/bookings", json={
            "quote_id": quote["quote_id"], "accept_policy_version": quote["policy"]["version"],
            "contact": {"name": person.name, "email": person.email, "phone": person.phone},
            "trip": {"pickup_address": "1 Explorer Way, Teaneck, NJ", "dropoff_address": "Terminal 4"},
            "expected_amount_cents": quote["amount_cents"]})
        assert b.status_code in (201, 400, 409, 422), f"a booking answered {b.status_code}: {b.text[:300]}"
        if b.status_code != 201:
            refusal = b.json()
            assert refusal.get("message"), f"a refused booking must say why: {b.text[:300]}"
            CTX["refusals"][f"{refusal.get('error')}: {refusal.get('message')}"[:140]] += 1
            self._did(f"booking refused: {what} — {refusal.get('message')}")
            return multiple_none()
        made = b.json()
        trip = Trip(made["booking_id"], made["ref"], made["trip_token"], person.email, made["instant"])
        self.known[trip.id] = trip
        self._did(f"booked: {what} → {made['ref']} {made['status']}{' (straight to payment)' if made['instant'] else ''}")
        self._after()
        return trip

    @rule(trip=trips)
    def pay(self, trip):
        """The rider pays: on Stripe's page if it is still open, else from the trip page's Pay button."""
        deps.limiter.reset()
        sessions = self._open_sessions(trip)
        if not sessions:
            r = self.rider.get(f"/trip/{trip.token}/pay")
            if r.status_code != 303 or "checkout.stripe.com" not in r.headers.get("location", ""):
                self._did(f"pay: {trip.ref} — no payment offered")
                return
            sessions = self._open_sessions(trip)
            if not sessions:
                self._did(f"pay: {trip.ref} — Stripe's page already closed")
                return
        self._did(f"pay: {trip.ref} pays on Stripe → {self.stage.stripe.pay(sessions[-1].id)}")
        self._after()

    @precondition(lambda self: self._in(Status.PAYMENT_PENDING))
    @rule(pick=st.integers(0, 9))
    def rider_pays_a_hold(self, pick):
        """A rider with a trip waiting for payment pays it (most do)."""
        self.pay(self._pick(pick, Status.PAYMENT_PENDING))

    @precondition(lambda self: self._open_sessions())
    @rule(pick=st.integers(0, 9))
    def pay_on_an_old_page(self, pick):
        """A Stripe page opened earlier, still open in another tab, is paid now (whatever became of the trip)."""
        sessions = self._open_sessions()
        s = sessions[pick % len(sessions)]
        ref = self.stage.one("SELECT ref FROM bookings WHERE id = %s", s.params["metadata"]["booking_id"])["ref"]
        self._did(f"late pay: {ref}'s Stripe page from earlier is paid → {self.stage.stripe.pay(s.id)}")
        self._after()

    @precondition(lambda self: self._in(*RIDER_ACTIVE))
    @rule(pick=st.integers(0, 9))
    def rider_cancels(self, pick):
        trip = self._pick(pick, *RIDER_ACTIVE)
        deps.limiter.reset()
        view = self.rider.get(f"/api/trips/{trip.token}")
        assert view.status_code == 200, view.text[:300]
        v = view.json()
        assert v["can_cancel"], f"{trip.ref} is {v['status']} and the trip page offers no way to cancel"
        shown = v["cancellation"]["refund_now_cents"]
        r = self.rider.post(f"/api/trips/{trip.token}/cancel", json={"expected_refund_cents": shown})
        assert r.status_code in (200, 409), f"cancelling answered {r.status_code}: {r.text[:300]}"
        if r.status_code == 200:
            out = r.json()
            assert out["refund_cents"] in (shown, 0), f"the rider was shown {shown} back but the site refunded {out}"
            if not out["refund_failed"]:
                trip.promised_refund += shown
            self._did(f"rider cancel: {trip.ref}, shown ${shown / 100:.2f} back"
                      f"{' — the refund FAILED' if out['refund_failed'] else ''}")
        else:
            self._did(f"rider cancel: {trip.ref} refused — {r.json().get('message')}")
        self._after()

    # ------------------------------------------------------------------ the owner
    @precondition(lambda self: self._in(Status.REQUESTED))
    @rule(pick=st.integers(0, 9), decision=st.sampled_from(["approve", "approve", "approve +$25", "approve −$10",
                                                             "decline"]))
    def owner_decides(self, pick, decision):
        trip = self._pick(pick, Status.REQUESTED)
        if decision == "decline":
            msg = self._admin(f"/admin/bookings/{trip.id}/decline", reason="No car that day")
        else:
            form = {}
            if decision != "approve":
                change = 2500 if "+" in decision else -1000
                form = {"amount": f"{(self._booking(trip)['fare_cents'] + change) / 100:.2f}",
                        "reason": "Explorer's change"}
            msg = self._admin(f"/admin/bookings/{trip.id}/approve", **form)
        self._did(f"owner {decision.split()[0]}s: {trip.ref}{' (' + decision.split(' ', 1)[1] + ')' if ' ' in decision else ''}"
                  f" — {msg[:70]}")
        self._after()

    @precondition(lambda self: self._in(*(set(Status) - TERMINAL)))
    @rule(pick=st.integers(0, 9), refund=st.sampled_from(["full", "policy", "none"]))
    def owner_cancels(self, pick, refund):
        trip = self._pick(pick, *(set(Status) - TERMINAL))
        before = self.stage.one("SELECT amount_cents, refunded_cents FROM payments WHERE booking_id = %s AND "
                                "status IN ('paid', 'partially_refunded')", trip.id)
        msg = self._admin(f"/admin/bookings/{trip.id}/cancel", refund=refund, reason="Explorer")
        m = re.search(r"\$([\d,]+\.\d\d) refund sent", msg)
        if m:
            trip.promised_refund += round(float(m.group(1).replace(",", "")) * 100)
        elif msg.startswith(f"{trip.ref} cancelled") and before and refund == "full" and "FAILED" not in msg:
            assert before["refunded_cents"] == before["amount_cents"], f"a full refund was asked but none sent: {msg}"
        self._did(f"owner cancel: {trip.ref}, refund {refund} — {msg[:70]}")
        self._after()

    @precondition(lambda self: self._in(*OPERATIONAL_NEXT))
    @rule(pick=st.integers(0, 9), presses=st.sampled_from([1, 1, 1, 2, 4]),
          how=st.sampled_from(["next", "next", "next", "undo"]))
    def owner_runs_the_trip(self, pick, presses, how):
        """The chauffeur's buttons, mostly one at a time with the trip going on in between, now and then several in
        a row (pressed late): on the way, arrived, on board, completed — or undo 'on the way'."""
        trip = self._pick(pick, *OPERATIONAL_NEXT)
        for _ in range(presses):
            status = Status(self._booking(trip)["status"])
            if status not in OPERATIONAL_NEXT:
                break
            target = Status.CONFIRMED if how == "undo" and status == Status.EN_ROUTE else OPERATIONAL_NEXT[status]
            msg = self._admin(f"/admin/bookings/{trip.id}/advance", target=target.value)
            self._did(f"owner: {trip.ref} {status.value} → {target.value} — {msg[:50]}")
            self._after()
            if target == Status.CONFIRMED:
                break

    @precondition(lambda self: self._in(flagged=True))
    @rule(pick=st.integers(0, 9))
    def owner_clears_flag(self, pick):
        trip = self._pick(pick, flagged=True)
        self._did(f"owner clears a flag: {trip.ref} — {self._admin(f'/admin/bookings/{trip.id}/clear-flag')[:40]}")
        self._after()

    @precondition(lambda self: not any(t.test for t in self.known.values()))
    @rule(target=trips)
    def owner_starts_test_trip(self):
        deps.limiter.reset()
        r = self.owner.post("/admin/test-trip")
        if r.status_code == 303 and r.headers.get("location", "").endswith("/admin/login"):
            self._sign_in()
            r = self.owner.post("/admin/test-trip")
        if r.status_code != 303 or "checkout.stripe.com" not in r.headers.get("location", ""):
            self._did("test trip: refused")
            return multiple_none()
        b = self.stage.one("SELECT * FROM bookings WHERE is_test ORDER BY created_at DESC, ref DESC LIMIT 1")
        token = notifications.trip_url(b["id"]).rsplit("/", 1)[-1]
        trip = Trip(str(b["id"]), b["ref"], token, b["contact_email"], True, test=True)
        self.known[trip.id] = trip
        self._did(f"test trip: owner starts the $1 test trip {b['ref']}")
        self._after()
        return trip

    # ------------------------------------------------------------------ sharing, and where the car is
    @precondition(lambda self: self.known)
    @rule(pick=st.integers(0, 9), hours=st.sampled_from([4, 4, 4, 1, 12, 13]))
    def rider_shares_the_cars_location(self, pick, hours):
        """A rider sends someone meeting them a link that follows the car — or tries to before the trip is
        confirmed, and is refused. Sharing again makes a new link and ends the old one."""
        trip = list(self.known.values())[pick % len(self.known)]
        b = self._booking(trip)
        deps.limiter.reset()
        r = self.rider.post(f"/api/trips/{trip.token}/share", json={"hours": hours})
        if hours > 12:
            assert r.status_code == 422, f"a link for {hours} hours answered {r.status_code}: {r.text[:200]}"
            self._did(f"share: {trip.ref} for {hours} h — refused, at most 12")
            return
        if Status(b["status"]) not in SHAREABLE:
            assert r.status_code == 409 and r.json().get("error") == "not_shareable", \
                f"sharing {trip.ref} while {b['status']} answered {r.status_code}: {r.text[:200]}"
            self._did(f"share: {trip.ref} is {b['status']} — refused")
            return
        assert r.status_code == 200, f"sharing {trip.ref} ({b['status']}) answered {r.status_code}: {r.text[:200]}"
        out = r.json()
        # the hours chosen, counted from pickup — or two hours after the planned end, if that is later, so a long
        # trip (hourly hire, a long drive) never loses its link while it is still under way
        ends = max(max(self.stage.clock.now(), b["pickup_at"]) + timedelta(hours=hours),
                   b["service_end"] + timedelta(hours=2))
        assert datetime.fromisoformat(out["expires_at"]) == ends, \
            f"{trip.ref}'s link ends {out['expires_at']}, not {ends.isoformat()} ({hours} h after pickup, or two " \
            f"hours after the planned end of {b['service_end'].isoformat()} if later)"
        if trip.share:
            trip.old_shares.append(trip.share)
        trip.share, trip.share_ends = out["share_url"].rsplit("/s/", 1)[1], ends
        self._did(f"share: {trip.ref}'s rider shares the car's location for {hours} h after pickup")

    @precondition(lambda self: self._in(*SHAREABLE))
    @rule(pick=st.integers(0, 9), hours=st.sampled_from([4, 4, 1, 12]))
    def rider_shares_a_confirmed_trip(self, pick, hours):
        """The same for a trip that can be shared — what riders do, once their trip is confirmed."""
        trip = self._pick(pick, *SHAREABLE)
        self.rider_shares_the_cars_location(list(self.known.values()).index(trip), hours)

    @precondition(lambda self: any(t.share for t in self.known.values()))
    @rule(pick=st.integers(0, 9))
    def rider_stops_sharing(self, pick):
        shared = [t for t in self.known.values() if t.share]
        trip = shared[pick % len(shared)]
        deps.limiter.reset()
        r = self.rider.delete(f"/api/trips/{trip.token}/share")
        assert r.status_code == 200, f"stopping {trip.ref}'s link answered {r.status_code}: {r.text[:200]}"
        trip.old_shares.append(trip.share)
        trip.share = trip.share_ends = None
        self._did(f"share: {trip.ref}'s rider stops sharing")

    @rule(source=st.sampled_from(["car", "car", "phone"]), spot=st.integers(0, len(SPOTS) - 1),
          late=st.sampled_from([0, 0, 0, 20, 600, -300]))
    def a_position_comes_in(self, source, spot, late):
        """The car's tracker (through the Traccar server) or the chauffeur's phone reports where it is, as they do
        all day, trip or no trip; now and then a report arrives late (held while out of signal) or timed ahead
        (a phone's clock off). The site keeps it only for the trip under way, and only if taken during it: a
        client's trip first; the owner's test trip, which runs on hidden stand-ins, borrows the real trackers while
        no client's trip is under way."""
        s = get_settings()
        lat, lon = SPOTS[spot]
        now = self.stage.clock.now()
        taken = now - timedelta(seconds=late)
        under_way = sorted((t for t in self.known.values() if Status(self._booking(t)["status"]) in ACTIVE_TRIP),
                           key=lambda t: (t.test, self._booking(t)["pickup_at"]))
        expected = "no_active_trip"
        if under_way:
            started = self._booking(under_way[0])["trip_started_at"]
            expected = ("rejected_future" if taken > now + timedelta(minutes=2) else
                        "rejected_before_trip" if started and taken < started - timedelta(minutes=1) else "stored")
        deps.limiter.reset()
        if source == "car":
            r = self.tracker.post("/api/tracking/traccar", json={
                "device": {"uniqueId": s.tracker_vehicle_id},
                "position": {"latitude": lat, "longitude": lon, "valid": True, "accuracy": 8, "speed": 15,
                             "course": 45, "fixTime": taken.isoformat()}})
            assert r.status_code == 200, f"the car's report answered {r.status_code}: {r.text[:200]}"
            assert r.json()["outcome"] == expected, \
                f"the car's report was taken as {r.json()['outcome']}; by the rules it is {expected}"
        else:
            r = self.rider.post("/api/tracking/osmand", data={"id": s.tracker_phone_id, "lat": lat, "lon": lon,
                                                               "timestamp": int(taken.timestamp()), "speed": 25})
            assert (r.status_code, r.text) == (200, "ok"), f"the phone's report answered {r.status_code} {r.text[:100]}"
        CTX["positions"][expected] += 1
        if expected == "stored":
            under_way[0].fixes.append((round(lat, 5), round(lon, 5), taken))
        when = "" if not late else f", taken {late} s before it arrived" if late > 0 else f", timed {-late} s ahead"
        self._did(f"position: the {source} reports from spot {spot}{when} — {expected}"
                  f"{' for ' + under_way[0].ref if under_way else ''}")

    @precondition(lambda self: self._in(*ACTIVE_TRIP))
    @rule(source=st.sampled_from(["car", "car", "phone"]), spot=st.integers(0, len(SPOTS) - 1),
          late=st.sampled_from([0, 0, 0, 20, 600, -300]), gap=st.sampled_from([0, 0, 1, 2]))
    def the_car_reports_on_the_way(self, source, spot, late, gap):
        """The same while a trip is under way, when the car reports every few seconds: so it comes up more often
        then, sometimes after a minute or two without a report (the map should say it is the last known)."""
        if gap:
            self._advance(gap)
            self._did(f"wait: {gap} min pass without a report")
        self.a_position_comes_in(source, spot, late)

    # ------------------------------------------------------------------ the world
    @rule(minutes=st.sampled_from(WAITS_MINUTES))
    def time_passes(self, minutes):
        self._advance(minutes)
        self._did(f"wait: {minutes} min pass")

    @rule(trip=trips, before=st.sampled_from([-25 * 60, -12 * 60, -90, -10, 5, 4 * 60]))
    def clock_goes_to_pickup(self, trip, before):
        """Time runs to a moment around one trip's pickup — where the refund windows and reminders turn."""
        when = self._booking(trip)["pickup_at"] + timedelta(minutes=before)
        if when > self.stage.clock.now():
            self._advance(max(1, int((when - self.stage.clock.now()).total_seconds() // 60)))
            self._did(f"wait: until {before:+d} min from {trip.ref}'s pickup")

    def _advance(self, minutes: int) -> None:
        """The clock moves on; Stripe closes any page past its expiry time (as it does); the minute loop runs."""
        self.stage.clock.advance(minutes=minutes)
        now = int(self.stage.clock.now().timestamp())
        for s in list(self.stage.stripe.sessions.values()):
            if s.status == "open" and s.expires_at <= now:
                self.stage.stripe.expire(s.id)
        self._after()

    @rule(event=st.sampled_from(["Stripe sends its last message again", "the next refund fails at Stripe",
                                 "the email service refuses the next email", "owner pauses instant booking",
                                 "owner resumes instant booking", "owner presses a button the trip has moved past"]),
          pick=st.integers(0, 9))
    def something_else_happens(self, event, pick):
        import stripe
        note = ""
        if event.startswith("Stripe sends"):
            if not self.stage.stripe.deliveries:
                return
            note = self.stage.stripe.replay()
        elif event.startswith("the next refund"):
            self.stage.stripe.fail_next_refund = stripe.APIConnectionError("Stripe could not be reached")
        elif event.startswith("the email service"):
            self.stage.mailbox.fail_next.append(POSTMARK_DOWN)
        elif "instant booking" in event:
            note = self._admin("/admin/instant", enabled="off" if "pauses" in event else "on")
        else:
            done = self._pick(pick, *TERMINAL)
            if not done:
                return
            note = self._admin(f"/admin/bookings/{done.id}/approve")
            assert note, f"approving {done.ref}, which is {self._booking(done)['status']}, gave no message"
            note = f"{done.ref}: {note}"
        self._did(f"event: {event}{' — ' + note[:60] if note else ''}")
        self._after()

    # ------------------------------------------------------------------ what must always hold
    @invariant()
    def no_server_error(self):
        errors = [f for f in self.stage.ledger.findings if f["story"] == self.story.name and f["what"] == "server error"]
        new, self.server_errors_seen = errors[self.server_errors_seen:], len(errors)
        assert not new, f"server error: {new[0]['detail']}"

    @invariant()
    def every_status_change_allowed(self):
        allowed = set(self.stage.ledger.transitions)
        rows = self.stage.all("SELECT b.ref, e.from_status, e.to_status FROM booking_events e "
                              "JOIN bookings b ON b.id = e.booking_id WHERE e.to_status IS NOT NULL")
        for r in rows:
            assert (r["from_status"], r["to_status"]) in allowed, \
                f"{r['ref']} went from {r['from_status']} to {r['to_status']}, which the rules don't allow"

    @invariant()
    def money_agrees_and_is_where_it_should_be(self):
        sim = self.stage.stripe
        for t in self.known.values():
            b = self._booking(t)
            t.flagged_ever = t.flagged_ever or bool(b["review_flag"])
            if b["status"] not in t.statuses:
                t.statuses.append(b["status"])
            pays = self.stage.all("SELECT * FROM payments WHERE booking_id = %s", t.id)
            taken = [p for p in pays if p["status"] in ("paid", "partially_refunded", "refunded", "duplicate")]
            assert len([p for p in pays if p["status"] in ("paid", "partially_refunded")]) <= 1
            for p in pays:
                assert 0 <= p["refunded_cents"] <= p["amount_cents"], f"{t.ref}: refund beyond the payment"
                s = sim.sessions.get(p["checkout_session_id"])
                assert s, f"{t.ref}: the site has a payment Stripe never opened"
                if p["status"] in ("paid", "partially_refunded", "refunded", "duplicate"):
                    assert s.status == "complete", f"{t.ref}: the site counts a payment Stripe didn't take"
                    assert p["amount_cents"] == s.amount, f"{t.ref}: paid {s.amount} on Stripe, site says {p['amount_cents']}"
                    assert p["refunded_cents"] == s.refunded, \
                        f"{t.ref}: Stripe refunded {s.refunded}, the site says {p['refunded_cents']}"
                    if p["status"] == "duplicate":       # a second payment for a trip already paid goes straight back
                        assert p["refunded_cents"] == p["amount_cents"] or b["review_flag"] == "refund_failed", \
                            f"{t.ref}: a second payment of ${p['amount_cents'] / 100:.2f} was kept"
                        continue
                    expected = ("refunded" if p["refunded_cents"] == p["amount_cents"] else
                                "partially_refunded" if p["refunded_cents"] else "paid")
                    assert p["status"] == expected, f"{t.ref}: payment marked {p['status']}, its refunds say {expected}"
            for s in sim.sessions.values():
                if s.params["metadata"].get("booking_id") == t.id and s.status == "complete":
                    assert any(p["checkout_session_id"] == s.id for p in taken), \
                        f"{t.ref}: the rider paid on Stripe ({s.id}) and the site has no record of it"
            t.paid_ever = t.paid_ever or bool(taken)
            st_ = Status(b["status"])
            if st_ in (HOLDS_CALENDAR - {Status.PAYMENT_PENDING}) or st_ == Status.COMPLETED:
                assert any(p["status"] in ("paid", "partially_refunded") and p["amount_cents"] == b["amount_cents"]
                           for p in taken) or (st_ != Status.CONFIRMED and b["is_test"]), \
                    f"{t.ref} is {st_.value} without its fare paid"
            if st_ in TERMINAL - {Status.COMPLETED} and taken:
                kept = sum(p["amount_cents"] - p["refunded_cents"] for p in taken)
                refunded = sum(p["refunded_cents"] for p in taken)
                assert t.flagged_ever or refunded == t.promised_refund or kept == 0 or \
                    (st_ == Status.CANCELLED and refunded == t.promised_refund), \
                    (f"{t.ref} is {st_.value}: ${kept / 100:.2f} kept, ${refunded / 100:.2f} refunded, "
                     f"${t.promised_refund / 100:.2f} promised, and the owner was never shown a flag")
                if st_ in (Status.EXPIRED, Status.DECLINED):    # money for a trip that never went ahead goes back
                    assert kept == 0 or b["review_flag"] == "refund_failed", \
                        f"{t.ref} is {st_.value} but ${kept / 100:.2f} was kept"

    @invariant()
    def calendar_held_by_exactly_the_trips_that_hold_it(self):
        for t in self.known.values():
            b = self._booking(t)
            live = self.stage.all("SELECT kind FROM reservations WHERE booking_id = %s AND released_at IS NULL", t.id)
            holds = Status(b["status"]) in HOLDS_CALENDAR
            assert len(live) == (1 if holds else 0), \
                f"{t.ref} is {b['status']} and holds the calendar {len(live)} time(s)"
            if live:
                want = "hold" if b["status"] == "payment_pending" else "confirmed"
                assert live[0]["kind"] == want, f"{t.ref} is {b['status']} but its calendar entry is a {live[0]['kind']}"

    @invariant()
    def riders_told_once(self):
        for t in self.known.values():
            b = self._booking(t)
            rows = self.stage.all("SELECT kind, to_email FROM outbox WHERE booking_id = %s", t.id)
            seen = Counter((r["kind"], r["to_email"]) for r in rows)
            entered = Counter(r["to_status"] for r in self.stage.all(
                "SELECT to_status FROM booking_events WHERE booking_id = %s AND to_status IS NOT NULL", t.id))
            # "On the way" and "arrived" may go again after the owner undoes a mis-tap and presses it for real;
            # every other email goes once per trip
            # a refund email goes once per refund Stripe makes, and the 'refunded in full' note once per payment the
            # trip wasn't waiting for
            refunds = sum(1 for r in self.stage.stripe.refunds
                          if self.stage.stripe.sessions[r["session"]].params["metadata"]["booking_id"] == t.id)
            paid = self.stage.one("SELECT count(*) AS n FROM payments WHERE booking_id = %s AND paid_at IS NOT NULL",
                                  t.id)["n"]
            # and a correction once for each 'on the way' taken back
            undone = self.stage.one("SELECT count(*) AS n FROM booking_events WHERE booking_id = %s "
                                    "AND from_status = 'en_route' AND to_status = 'confirmed'", t.id)["n"]
            most = {"refunded": refunds, "late_payment_refunded": paid, "en_route_undone": undone}
            twice = [(k, n) for k, n in seen.items() if k[0] != "finish_payment"
                     and n > (entered[k[0]] if k[0] in ("en_route", "arrived") else most.get(k[0], 1))]
            assert not twice, f"{t.ref}: sent more often than its status changed: {twice}"
            reached = set(entered)
            for status, kind in TOLD_RIDER.items():
                if status in reached and not (status == "requested" and b["instant"]) and not b["is_test"]:
                    if status == "confirmed" and b["status"] in ("cancelled",) and kind not in {k for k, _ in seen}:
                        continue      # a payment that came too late is refunded or flagged, not confirmed by email
                    assert (kind, b["contact_email"]) in seen, f"{t.ref} reached {status} and the rider wasn't told ({kind})"
            if "confirmed" in reached and not b["is_test"]:
                assert ("owner_confirmed", OWNER_EMAIL) in seen, f"{t.ref} confirmed and the owner wasn't told"

    @invariant()
    def pages_still_open(self):
        for t in list(self.known.values())[-3:]:                 # the newest few each step; all at the end
            r = self.rider.get(f"/trip/{t.token}")
            assert r.status_code == 200, f"{t.ref}'s trip page answered {r.status_code}"
            b = self._booking(t)
            label = label_for(b["status"], instant=b["instant"])     # "Reserved — …" when paid for at once
            assert label.casefold() in r.text.casefold(), f"{t.ref}'s trip page doesn't say {label!r}"

    @invariant()
    def location_kept_only_while_the_trip_is_under_way(self):
        """The car's positions are kept for a trip only while it is under way (on the way, arrived, on board) —
        undone, cancelled or completed, they are deleted — and only those the site said it kept. The rider's map
        shows the newest position taken (not the newest received), and says when it is old. The owner's test trip
        is held to the same: it borrows the real trackers (see a_position_comes_in)."""
        under_way = [t for t in self.known.values() if not t.test and Status(self._booking(t)["status"]) in ACTIVE_TRIP]
        assert len(under_way) <= 1, f"two clients' trips under way at once, for one chauffeur: {[t.ref for t in under_way]}"
        now, stale_after = self.stage.clock.now(), get_settings().stale_after_seconds
        for t in self.known.values():
            status = Status(self._booking(t)["status"])
            kept = self.stage.all("SELECT lat, lon FROM positions WHERE booking_id = %s", t.id)
            if status not in ACTIVE_TRIP:
                assert not kept, f"{t.ref} is {status.value} and the site still keeps {len(kept)} position(s) of the car"
                t.fixes.clear()
                continue
            assert len(kept) == len(t.fixes), \
                f"{t.ref}: the site keeps {len(kept)} position(s) of the car; it said it kept {len(t.fixes)}"
            deps.limiter.reset()
            view = self.rider.get(f"/api/trips/{t.token}/position").json()
            if not t.fixes:
                assert not view["available"] and view.get("message", "").startswith("Waiting for the first location"), \
                    f"{t.ref} is under way with no position yet, and the map says {view}"
                continue
            newest = max(f[2] for f in t.fixes)
            assert view["available"] and (view["lat"], view["lon"]) in {(f[0], f[1]) for f in t.fixes if f[2] == newest}, \
                f"{t.ref}'s map shows {view.get('lat')}, {view.get('lon')}: not the newest position taken"
            age = max(0, int((now - newest).total_seconds()))
            assert view["age_seconds"] == age and view["stale"] == (age > stale_after), \
                f"{t.ref}'s newest position is {age} s old; the map says {view['age_seconds']} s, stale={view['stale']}"

    @invariant()
    def shared_links_work_exactly_while_they_should(self):
        """A shared link works from when it is made until its hours after pickup have passed, while the trip is
        confirmed or under way — never once it is cancelled or completed — and tells only the trip's progress and
        the car's position. A link replaced or stopped never works again."""
        now = self.stage.clock.now()
        for t in self.known.values():
            b = self._booking(t)
            for old in t.old_shares[-2:]:
                deps.limiter.reset()
                r = self.rider.get(f"/api/share/{old}/position")
                assert r.status_code == 404, f"{t.ref}: a link the rider replaced or stopped answers {r.status_code}"
            if not t.share:
                continue
            deps.limiter.reset()
            r = self.rider.get(f"/api/share/{t.share}/position")
            status = Status(b["status"])
            if status not in SHAREABLE or now >= t.share_ends:
                assert r.status_code == 404 and r.json().get("message") == "This shared link has ended.", \
                    (f"{t.ref} is {status.value} and its link {'has ended' if now >= t.share_ends else 'is in date'}: "
                     f"answered {r.status_code} {r.text[:150]}")
                continue
            assert r.status_code == 200, f"{t.ref}'s shared link should work and answered {r.status_code}: {r.text[:200]}"
            view = r.json()
            assert set(view) <= SHARED_FIELDS, f"{t.ref}'s shared link tells {sorted(set(view) - SHARED_FIELDS)}"
            for private in (b["contact_name"], b["contact_email"], b["contact_phone"], b["ref"], t.token):
                assert private not in r.text, f"{t.ref}'s shared link gives away {private!r}"
            assert view["status_label"] == LABELS[status], f"{t.ref}'s shared link says {view['status_label']!r}"
            if t.fixes:
                newest = max(f[2] for f in t.fixes)
                assert (view["lat"], view["lon"]) in {(f[0], f[1]) for f in t.fixes if f[2] == newest}, \
                    f"{t.ref}'s shared link shows the car somewhere other than its newest position"

    def teardown(self):
        try:
            for _ in range(3):              # the site keeps running a few minutes after the last step: retries go
                self._advance(1)
            self.stage.mailbox.check_new()
            problems = []
            # an email held up (the email service refused it, or the minute loop hadn't run) is withdrawn if the
            # trip ends first, so no email may arrive with a link that has stopped working
            for m in self.stage.mailbox.messages:
                problems += [f"{m.kind} → {m.to}: {problem}" for problem in m.problems]
            dash = self.owner.get("/admin")
            if dash.status_code == 303:                 # days have passed: the owner signs in again
                self._sign_in()
                dash = self.owner.get("/admin")
            if dash.status_code != 200:
                problems.append(f"the owner's dashboard answered {dash.status_code}")
            for row in self.stage.mailbox.stuck():
                if row["status"] == "failed" and (row["last_error"] or "").startswith("Not sent after") \
                        and row["to_email"] in dash.text:
                    CTX["gave_up"][row["kind"]] += 1      # out of tries: on the owner's list to send by hand
                    continue
                problems.append(f"email {row['kind']} to {row['to_email']} never delivered ({row['status']})")
            for t in self.known.values():
                r = self.rider.get(f"/trip/{t.token}")
                if r.status_code != 200:
                    problems.append(f"{t.ref}'s trip page answered {r.status_code}")
                for link in ([t.share] if t.share else []) + t.old_shares[-1:]:
                    deps.limiter.reset()
                    page, data = self.rider.get(f"/s/{link}"), self.rider.get(f"/api/share/{link}/position")
                    # a live link's page answers 200 and an ended one's 404 ("This shared link has ended."), as its data
                    if page.status_code != data.status_code or page.status_code not in (200, 404) \
                            or page.headers.get("cache-control") != "no-store":
                        problems.append(f"{t.ref}'s shared page answered {page.status_code}, its data "
                                        f"{data.status_code} (kept by browsers: {page.headers.get('cache-control')})")
                    elif page.status_code == 404 and "This shared link has ended." not in page.text:
                        problems.append(f"{t.ref}'s ended shared page doesn't say it has ended")
                CTX["statuses"].update(t.statuses)
                CTX["shares"] += len(t.old_shares) + bool(t.share)
            for r in self.stage.all("SELECT from_status, to_status FROM booking_events WHERE to_status IS NOT NULL"):
                self.stage.ledger.transition(r["from_status"], r["to_status"], self.story.name)
            CTX["steps"] += len(self.history)
            assert not problems, "at the end of this history:\n- " + "\n- ".join(problems)
        finally:
            self.rider.close()
            self.owner.close()
            self.tracker.close()


def multiple_none():
    """A rule meant to add a trip that didn't make one adds nothing."""
    from hypothesis.stateful import multiple
    return multiple()


class TripDay(Lifecycle):
    """The same world on the day of two paid trips, a few hours apart: the chauffeur's buttons (and undo), the car's
    tracker and the chauffeur's phone reporting on time, late or timed ahead, riders sharing the car's location and
    stopping, cancellations, Stripe and the email service — with time moving in minutes, not days."""

    @initialize(target=Lifecycle.trips, leads=st.sampled_from([(9, 13), (10, 30), (9, 11)]),
                riders=st.permutations(PEOPLE))
    def the_owner_has_chosen(self, leads, riders):
        """Instead of a choice about instant booking: two riders have booked and paid; it is now an hour before
        the first pickup."""
        from hypothesis.stateful import multiple

        made = []
        for person, lead, route in zip(riders, leads, [("bergen", "jfk"), ("manhattan", "lga")]):
            trip = self._book(person, route, lead, 0, 2, 1, 4, False)
            if isinstance(trip, Trip):
                self.pay(trip)
                made.append(trip)
        assert made, "neither trip of the day could be booked: " + "; ".join(self.history[-4:])
        first = min(self._booking(t)["pickup_at"] for t in made)
        self._advance(int((first - self.stage.clock.now()).total_seconds() // 60) - 60)
        self._did(f"start: the day of {' and '.join(t.ref for t in made)}, an hour before the first pickup")
        return multiple(*made)

    @rule(minutes=st.sampled_from([1, 2, 5, 15, 45, 120, 300]))
    def time_passes(self, minutes):
        self._advance(minutes)
        self._did(f"wait: {minutes} min pass")

    # Not on the day: new bookings, requests to decide and payments are the other explorer's ground. (A rule is
    # switched off by giving its name to something that isn't one.)
    book = someone_else_books = owner_decides = pay_on_an_old_page = None

    def pay(self, trip):                      # still used to pay the day's trips at the start
        Lifecycle.pay(self, trip)


def _explore(story, machine, examples: int) -> None:
    """Play `machine` for `examples` generated histories, checking its rules after every step; tell the run in facts
    and the known problems it met in notes."""
    story.golden = False
    logging.getLogger("httpx").setLevel(logging.WARNING)
    CTX.update(stage=story.stage, story=story, histories=0, steps=0, activity=Counter(), statuses=Counter(),
               gave_up=Counter(), refusals=Counter(), shares=0,
               positions=Counter())
    try:
        # The same histories each run: no failures remembered from earlier runs, and no shrinking (it stops after
        # five minutes, so how short the history got would depend on the machine's speed)
        run_state_machine_as_test(machine, settings=settings(
            max_examples=examples, stateful_step_count=STEPS, deadline=None, print_blob=True,
            suppress_health_check=list(HealthCheck), derandomize=not RANDOM,
            phases=[Phase.explicit, Phase.reuse, Phase.generate, Phase.shrink] if RANDOM else
            [Phase.explicit, Phase.generate],
            database=DirectoryBasedExampleDatabase(os.path.join(ROOT, ".e2e-cache", "hypothesis")) if RANDOM else None))
    except BaseException as e:
        # Hypothesis replays the failing history last (shrunk, with E2E_RANDOM=1): tell it in words as well as in code
        words = "\n".join(f"  {i + 1}. {line}" for i, line in enumerate(CTX.get("last_history", [])))
        story.stage.reset(story.name)
        raise AssertionError(f"{e}\n\nThe history that breaks it, in words:\n{words}") from e
    story.facts.append(f"{CTX['histories']} histories, {CTX['steps']} steps in all.")
    story.facts.append("Statuses reached: " + ", ".join(f"{k} ×{n}" for k, n in CTX["statuses"].most_common()))
    story.facts.append(f"Shared links made: {CTX['shares']}. Positions reported by the car and the phone: "
                       + (", ".join(f"{k} ×{n}" for k, n in CTX["positions"].most_common()) or "none"))
    story.stage.reset(story.name)
    if CTX["gave_up"]:
        story.facts.append("Emails out of tries after the email service refused them six times, listed on the "
                           "owner's page to send by hand: " + ", ".join(f"{k} ×{n}" for k, n in CTX["gave_up"].items()))
    story.facts.append("Refused: " + ("; ".join(f"{k} ×{n}" for k, n in CTX["refusals"].most_common()) or "nothing"))
    story.facts.append("Steps taken: " + ", ".join(f"{k} ×{n}" for k, n in sorted(CTX["activity"].items())))


def test_explore_lifecycle(story):
    """Random histories of riders, the owner, Stripe and time: every rule that must always hold, after every step."""
    _explore(story, Lifecycle, EXAMPLES)


def test_explore_trip_day(story):
    """Random trip days — two paid trips, the chauffeur's buttons, the trackers, shared links, cancellations, minutes
    passing: every rule that must always hold, after every step."""
    _explore(story, TripDay, max(10, EXAMPLES // 2))


# ====================================================================== the API, fuzzed
API_EXAMPLES = int(os.environ.get("E2E_FUZZ_EXAMPLES", "30"))


def _aim(stage) -> tuple[dict, dict]:
    """Something real for the fuzzer to aim at besides made-up addresses: a paid trip (its private link, its
    number, a live share link), an inquiry, a calendar block, a rider with Stars, and the owner signed in."""
    from app.security import ADMIN_COOKIE

    stage.reset(stage.story)
    rider = httpx.Client(base_url=stage.base, timeout=30)
    q = rider.post("/api/quotes", json={"origin": "bergen", "destination": "jfk", "pickup_local": "2026-11-25T06:30",
                                        "passengers": 2, "large_bags": 1}).json()
    person = PEOPLE[0]
    b = rider.post("/api/bookings", json={
        "quote_id": q["quote_id"], "accept_policy_version": q["policy"]["version"],
        "contact": {"name": person.name, "email": person.email, "phone": person.phone},
        "trip": {"pickup_address": "1 Explorer Way, Teaneck, NJ", "dropoff_address": "Terminal 4"}}).json()
    stage.stripe.pay(stage.stripe.session_for({"id": b["booking_id"], "ref": b["ref"]}).id)
    share = rider.post(f"/api/trips/{b['trip_token']}/share", json={"hours": 4})
    assert share.status_code == 200, f"the fuzzer's trip could not be shared: {share.status_code} {share.text[:200]}"
    share_token = share.json()["share_url"].rsplit("/s/", 1)[1]
    rider.post("/api/inquiries", json={"kind": "custom_quote", "email": person.email, "message": "Cape May on the 30th"})
    owner = httpx.Client(base_url=stage.base, timeout=30, follow_redirects=False, headers={"Origin": stage.base})
    owner.post("/admin/login", data={"password": ADMIN_PASSWORD})
    owner.post("/admin/blocks", data={"starts": "2026-12-01T09:00", "ends": "2026-12-01T12:00", "note": "Service"})
    stage.tick()
    row = lambda sql: (stage.one(sql) or {}).get("id")  # noqa: E731
    ids = {"token": b["trip_token"], "booking_id": b["booking_id"], "share_token": share_token,
           "message_id": row("SELECT id FROM outbox ORDER BY id LIMIT 1"),
           "inquiry_id": row("SELECT id FROM inquiries LIMIT 1"),
           "block_id": row("SELECT id FROM reservations WHERE kind = 'block' LIMIT 1"),
           "customer_id": row("SELECT id FROM customers LIMIT 1")}
    cookies = {ADMIN_COOKIE: owner.cookies.get(ADMIN_COOKIE)}
    rider.close()
    owner.close()
    return {k: str(v) for k, v in ids.items() if v is not None}, cookies


def test_explore_api(story):
    """Schemathesis: every endpoint the site publishes, sent the strangest requests its schema allows (and many it
    doesn't), signed in as the owner and not, at made-up addresses and at a real trip. None may get a server
    error; every answer must keep the schema's promises; nonsense must be refused; and nothing for the owner may
    work for someone who isn't signed in."""
    import schemathesis
    from hypothesis import given
    from schemathesis import GenerationMode
    from schemathesis.checks import CHECKS, load_all_checks

    from app.main import app

    story.golden = False
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stage = story.stage
    load_all_checks()
    # The JSON API must keep every promise its schema makes; pages and the owner's forms must refuse nonsense.
    api_checks = CHECKS.get_by_names(["content_type_conformance", "response_schema_conformance",
                                      "negative_data_rejection"])
    form_checks = CHECKS.get_by_names(["negative_data_rejection"])
    ids, owner_cookies = _aim(stage)
    forwarding = f"Bearer {get_settings().traccar_forward_token}"
    schema = schemathesis.openapi.from_dict(app.openapi())     # what /api/openapi.json publishes on a developer's machine
    # The invisible zero character is tried in every box by test_explore_awkward_text (where it is a known problem);
    # here it would only hide whatever else a crash is about.
    schema.config.generation.update(allow_x00=False)
    db = DirectoryBasedExampleDatabase(os.path.join(ROOT, ".e2e-cache", "hypothesis-api")) if RANDOM else None
    failures: dict[str, str] = {}
    tried, nothing_to_vary, deliberate_503 = Counter(), [], Counter()

    def owners_only(path: str) -> bool:
        return path.startswith("/admin") and path != "/admin/login"

    def header(response, name: str) -> str:
        value = response.headers.get(name) or response.headers.get(name.title()) or ""
        return value[0] if isinstance(value, list) else value

    operations = [r.ok() for r in schema.get_all_operations()]
    for op in operations:
        names = re.findall(r"{(\w+)}", op.path)
        for mode in (GenerationMode.POSITIVE, GenerationMode.NEGATIVE):
            for real in ([False, True] if names else [False]):
                for signed_in in ([True, False] if owners_only(op.path) else [False]):
                    fixed = {n: ids[n] for n in names if real and n in ids} or None
                    if real and not fixed:
                        continue
                    label = f"{op.method.upper()} {op.path} ({mode.value}{', real ids' if real else ''}" \
                            f"{', signed in' if signed_in else ''})"
                    # Someone not signed in is sent to the sign-in page before anything is read: their nonsense is
                    # not judged, only that nothing of the owner's opens for them.
                    checks = [] if owners_only(op.path) and not signed_in else (
                        api_checks if op.path.startswith("/api/") else form_checks)

                    @settings(max_examples=API_EXAMPLES if mode == GenerationMode.POSITIVE else API_EXAMPLES // 2,
                              deadline=None, database=db, suppress_health_check=list(HealthCheck), print_blob=True,
                              derandomize=not RANDOM)
                    @given(case=op.as_strategy(generation_mode=mode, path_parameters=fixed))
                    def probe(case):
                        deps.limiter.reset()
                        headers = {"Origin": stage.base}
                        if case.path == "/api/tracking/traccar":     # the Traccar server's password (the stories
                            headers["Authorization"] = forwarding    # try it missing and wrong)
                        response = case.call(base_url=stage.base, cookies=owner_cookies if signed_in else None,
                                             headers=headers, allow_redirects=False, timeout=30)
                        tried[response.status_code] += 1
                        if response.status_code == 503 and '"error":"unavailable"' in response.text.replace(" ", ""):
                            deliberate_503[op.path] += 1          # a feature that is switched off says so
                        else:
                            assert response.status_code < 500, \
                                f"server error {response.status_code}: {case.as_curl_command()}\n{response.text[:300]}"
                        if checks:
                            case.validate_response(response, checks=checks)
                        if owners_only(op.path) and not signed_in:
                            assert response.status_code in (303, 401, 403, 404, 405, 422), \
                                f"someone not signed in got {response.status_code} from {case.as_curl_command()}"
                            if response.status_code == 303:
                                assert header(response, "location").endswith("/admin/login"), \
                                    f"someone not signed in was sent to {header(response, 'location')}"

                    try:
                        probe()
                    except Unsatisfiable:
                        nothing_to_vary.append(label)    # e.g. nothing in a bare GET can be made invalid
                    except Exception as e:  # noqa: BLE001  (every operation is tried; failures are listed together)
                        failures[label] = str(e)[:2500]
    story.facts.append(f"{sum(tried.values())} requests to {len(operations)} endpoints; answers: "
                       + ", ".join(f"{k} ×{n}" for k, n in sorted(tried.items())))
    if deliberate_503:
        story.facts.append("Switched-off features answered 503 'unavailable' (as designed): "
                           + ", ".join(f"{k} ×{n}" for k, n in deliberate_503.items()))
    stage.tick()
    new = story.sort_known([f"{k}: {v}" for k, v in failures.items()])
    assert not new, f"{len(new)} endpoint probes failed:\n\n" + "\n\n".join(f"■ {f}" for f in new)


# ====================================================================== awkward text in every box
AWKWARD = {
    "an invisible zero character": "Jordan\x00Ellis",
    "a script": "<script>alert('e2e')</script>",
    "HTML": "<b>bold</b> & <i>“quotes”</i>",
    "a database trick": "Robert'); DROP TABLE bookings;--",
    "right-to-left override": "\u202eJordan Ellis",
    "zero-width spaces": "Jor\u200bdan\u200b",
    "emoji": "Jordan 🚗✨",
    "accents": "Zoë Ångström-Núñez",
    "only spaces": "     ",
    "very long": "Ellis " * 60,
}
BOX_LIMITS = {"contact.name": 100, "contact.phone": 25, "trip.pickup_address": 300, "trip.dropoff_address": 300,
              "trip.flight_number": 12, "trip.notes": 500, "source": 120, "attribution.utm_source": 300,
              "referral_code": 40}


def test_explore_awkward_text(story):
    """Every box of the reservation and the enquiry, filled with awkward text: an invisible zero character, a
    script, HTML, a database trick, right-to-left and zero-width characters, emoji, accents, nothing but spaces,
    and far too much. The site must never fail; it either refuses with a message or keeps the text exactly (all
    but the invisible zero character, which the database can't store and the site leaves behind); and
    whatever it keeps must show as plain text — never run as code — on the trip page, in the owner's
    dashboard and in every email."""
    story.golden = False
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stage = story.stage
    # a crash closes the connection it came on: no connection is kept between requests
    rider = httpx.Client(base_url=stage.base, timeout=30, limits=httpx.Limits(max_keepalive_connections=0))
    owner = httpx.Client(base_url=stage.base, timeout=30, headers={"Origin": stage.base})
    owner.post("/admin/login", data={"password": ADMIN_PASSWORD})
    person = PEOPLE[0]
    outcomes, crashes, unsafe = Counter(), [], []

    def explained(before: int) -> None:
        """This story says itself which entry crashed the site (below): take the bare 'server error' the request
        log noted for it off the list, so it is judged once, with its cause."""
        for _ in range(50):
            if len(stage.ledger.findings) > before:
                break
            time.sleep(0.01)
        del stage.ledger.findings[before:]
    day = 0

    def contains_live_markup(html: str) -> bool:
        return "<script>alert('e2e')</script>" in html or "<b>bold</b>" in html

    for box in list(BOX_LIMITS) + ["inquiry.name", "inquiry.phone", "inquiry.message"]:
        for what, value in AWKWARD.items():
            deps.limiter.reset()
            before = len(stage.ledger.findings)
            if box.startswith("inquiry."):
                body = {"kind": "custom_quote", "email": person.email, "message": "Cape May on the 30th"}
                body[box.split(".")[1]] = value
                r = rider.post("/api/inquiries", json=body)
            else:
                day += 1
                pickup = (stage.clock.now() + timedelta(days=1 + day)).astimezone(ZoneInfo(ET)).strftime("%Y-%m-%dT06:30")
                q = rider.post("/api/quotes", json={"origin": "bergen", "destination": "jfk", "pickup_local": pickup,
                                                    "passengers": 2, "large_bags": 1}).json()
                body = {"quote_id": q["quote_id"], "accept_policy_version": q["policy"]["version"],
                        "contact": {"name": person.name, "email": person.email, "phone": person.phone},
                        "trip": {"pickup_address": "1 Explorer Way, Teaneck, NJ", "dropoff_address": "Terminal 4"}}
                head, _, leaf = box.partition(".")
                if leaf:
                    body.setdefault(head, {})[leaf] = value
                else:
                    body[head] = value
                r = rider.post("/api/bookings", json=body)
            label = f"{box} with {what}"
            if r.status_code >= 500:
                explained(before)
                crashes.append(f"{label}: the site answered {r.status_code}")
                continue
            if r.status_code in (200, 201):
                outcomes["kept"] += 1
            else:
                j = r.json()
                # The site's own refusals carry a message. The form checker's carry a list of the boxes that are
                # wrong, which the page words as "Please check the highlighted details." — fine, as long as
                # the list names the box, so the page has something to highlight.
                field = box.split(".")[-1]
                named = isinstance(j.get("detail"), list) and any(
                    (d.get("loc") or [None])[-1] == field or field in (d.get("loc") or []) for d in j["detail"])
                assert j.get("message") or named, f"{label}: refused without saying what is wrong: {r.text[:200]}"
                outcomes["refused with a message" if j.get("message") else "refused, box named"] += 1
                continue
            if box.startswith("inquiry."):
                continue
            made = r.json()
            page = rider.get(f"/trip/{made['trip_token']}")
            assert page.status_code == 200, f"{label}: the trip page answered {page.status_code}"
            if contains_live_markup(page.text):
                unsafe.append(f"{label}: the trip page shows it as live markup")
            # the rider cancels at once: the next box needs the car free again
            rider.post(f"/api/trips/{made['trip_token']}/cancel", json={})
    # The minute loop sends at most 20 emails a run: let the minutes pass until all of them have gone.
    for _ in range(30):
        stage.wait(minutes=1)
        if not stage.mailbox.stuck():
            break
    dash = owner.get("/admin")
    assert dash.status_code == 200, f"the owner's dashboard answered {dash.status_code}"
    if contains_live_markup(dash.text):
        unsafe.append("the owner's dashboard shows rider text as live markup")
    for m in stage.mailbox.messages:
        if m.html and contains_live_markup(m.html):
            unsafe.append(f"the {m.kind} email to {m.to} shows rider text as live markup")
    rider.close()
    owner.close()
    story.facts.append(f"{sum(outcomes.values()) + len(crashes)} awkward entries: "
                       + ", ".join(f"{k} ×{n}" for k, n in outcomes.items()) + f", crashed ×{len(crashes)}; "
                       f"{len(stage.mailbox.messages)} emails checked")
    new = story.sort_known(crashes + unsafe)
    assert not new, "awkward text went wrong:\n- " + "\n- ".join(new)
