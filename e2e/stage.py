"""The stage the end-to-end tests run on.

The real site — the same FastAPI app, database schema, templates, scripts and background loop production
runs — is served over real HTTP by uvicorn in a thread of the test process. Everything outside the site is
replaced by a stand-in the tests can watch and steer:

    the clock ............ Clock: frozen until a test moves it. It drives the site's injected clock, the
                           signed links and passes (app.security) and every browser page's Date.
    Stripe ............... stripe_sim.StripeSim: hosted Checkout pages, signed webhooks, refunds.
    Postmark ............. mailbox.Mailbox: every email exactly as it is handed to Postmark.
    the minute loop ...... Stage.tick(): the sweep production runs every minute (app.main.sweep_once).
    the car's tracker .... Stage.report_position(): what the in-car tracker forwards through Traccar.

Every request the site answers is recorded in the coverage ledger (ledger.py), so a run can prove which
pages, buttons, emails and status changes it exercised.
"""
from __future__ import annotations

import contextlib
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import psycopg
import uvicorn

import data
from app import db, security
from app.config import get_settings
from app.domain.catalog import get_catalog
from app.main import app, sweep_once
from app.services import notifications, payments, policy, rewards
from app.web import deps, site

from .cast import (HOME, JORDAN, JORDAN_NEW, JORDAN_WORK, OWNER_EMAIL, PEOPLE, PRIYA, SAM,  # noqa: F401  (re-exported)
                   Person, free_port)
from .ledger import Ledger, Recorder
from .mailbox import Mailbox
from .stripe_sim import StripeSim

START = datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc)   # Fri Nov 20 2026, 10:00 AM in New York
ET = "America/New_York"

# Tables that hold the site's fixed set-up rather than anything a rider or the owner did (and the run's clock).
SEED_TABLES = {"schema_migrations", "vehicles", "drivers", "trackers", "flags", "e2e_clock"}


def put_clock_in_database(conn) -> None:
    """The site's database writes some times itself (`DEFAULT now()`, `sent_at = now()`): in this run `now()` is
    public.now(), which reads the stage's clock, so a trip's history shows the story's dates, not the day the run
    happens. The run's connections look in public before pg_catalog (conftest.SITE_DATABASE_URL), so the site's
    own SQL finds this now() without a change. Call it on an empty schema, before the migrations."""
    conn.execute("CREATE TABLE public.e2e_clock (now timestamptz NOT NULL)")
    conn.execute("INSERT INTO public.e2e_clock VALUES (%s)", (START,))
    conn.execute("CREATE FUNCTION public.now() RETURNS timestamptz LANGUAGE sql STABLE "
                 "AS 'SELECT now FROM public.e2e_clock'")


def cents(shown: str) -> int:
    """An amount as the site shows it ("$245", "$1,229.50", "−$40.50") in cents."""
    m = re.search(r"([−-])?\$([\d,]+)(?:\.(\d\d))?", shown)
    assert m, f"no amount in {shown!r}"
    value = int(m.group(2).replace(",", "")) * 100 + int(m.group(3) or 0)
    return -value if m.group(1) else value


class Clock:
    """The one 'now' of a run. It stands still between steps, so every page, email and amount is the same
    on every run, and moves only when a story says time passes."""

    def __init__(self, start: datetime = START):
        self._now = start
        self._listeners: list = []
        self._db: psycopg.Connection | None = None    # keeps the database's now() in step (put_clock_in_database)
        self._db_lock = threading.Lock()

    def now(self) -> datetime:
        return self._now

    def set(self, when: datetime) -> None:
        self._now = when.astimezone(timezone.utc)
        if self._db is not None:
            with self._db_lock:
                self._db.execute("UPDATE public.e2e_clock SET now = %s", (self._now,))
        for fn in self._listeners:
            fn(self._now)

    def keep_database_in_step(self, database_url: str | None) -> None:
        """From now on every move of the clock moves the database's now() too; None stops it."""
        if self._db is not None:
            self._db.close()
            self._db = None
        if database_url:
            self._db = psycopg.connect(database_url, autocommit=True)
            self.set(self._now)

    def advance(self, **delta) -> datetime:
        self.set(self._now + timedelta(**delta))
        return self._now

    def on_change(self, fn) -> None:
        self._listeners.append(fn)

    def forget_listeners(self) -> None:
        self._listeners.clear()


class _SecurityTime:
    """Stands in for the `time` module inside app.security, whose signed passes and links expire by the wall
    clock: here they expire by the stage's clock, like everything else."""

    def __init__(self, clock: Clock):
        self._clock = clock

    def time(self) -> float:
        return self._clock.now().timestamp()


class Stage:
    def __init__(self, base_url: str, port: int, database_url: str):
        self.base = base_url.rstrip("/")
        self.port = port
        self.database_url = database_url
        self.clock = Clock()
        self.ledger = Ledger(app)
        self.mailbox = Mailbox(self)
        self.stripe = StripeSim(self)
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.http = httpx.Client(base_url=self.base, follow_redirects=False, timeout=30)
        self.story: str = ""                   # the scenario now playing (for the ledger and report)

    # ------------------------------------------------------------------ start / stop
    def start(self) -> None:
        self.clock.keep_database_in_step(self.database_url)
        payments.set_gateway(self.stripe.gateway)
        app.dependency_overrides[deps.clock] = self.clock.now
        security.time = _SecurityTime(self.clock)
        self.mailbox.install()
        config = uvicorn.Config(Recorder(app, self.ledger, self), host="127.0.0.1", port=self.port,
                                log_level="warning", access_log=False, lifespan="on")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="e2e-site", daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 30
        while not self._server.started:
            if time.monotonic() > deadline or not self._thread.is_alive():
                raise RuntimeError("the site did not start for the end-to-end run")
            time.sleep(0.05)

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
            self._thread.join(timeout=10)
        self.http.close()
        payments.set_gateway(None)
        app.dependency_overrides.clear()
        self.clock.keep_database_in_step(None)

    # ------------------------------------------------------------------ between stories
    def reset(self, story: str) -> None:
        """A clean slate: empty database (fixed set-up kept), clock back at START, no mail, no Stripe state."""
        self.story = story
        with psycopg.connect(self.database_url, autocommit=True) as conn:
            tables = [r[0] for r in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()]
            conn.execute("TRUNCATE " + ", ".join(t for t in tables if t not in SEED_TABLES)
                         + " RESTART IDENTITY CASCADE")
            # what the site changes in the fixed set-up: the owner's car details and photo, the trackers' last report
            conn.execute("UPDATE vehicles SET plate = NULL, color = NULL")
            conn.execute("UPDATE drivers SET photo_url = NULL")
            conn.execute("UPDATE trackers SET last_seen_at = NULL")
            conn.execute("UPDATE flags SET enabled = true WHERE key = 'instant_booking'")
            conn.execute("DELETE FROM flags WHERE key <> 'instant_booking'")
        policy.forget()
        rewards.forget()
        site._with_policy.cache_clear()
        deps.limiter.reset()
        self.clock.forget_listeners()
        self.clock.set(START)
        self.mailbox.reset()
        self.stripe.reset()

    @contextlib.contextmanager
    def settings(self, **env):
        """Run part of a story under other settings (e.g. PAYMENTS_ENABLED="false"), then put them back."""
        old = {k: os.environ.get(k) for k in env}
        os.environ.update({k: str(v) for k, v in env.items()})
        get_settings.cache_clear()
        site.built_html.cache_clear()
        try:
            yield
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            get_settings.cache_clear()
            site.built_html.cache_clear()

    @contextlib.contextmanager
    def licences(self, **switches):
        """Run part of a story with licences switched otherwise, as the owner does in data.OPERATIONS["authority"]
        (e.g. nj_intrastate=False: trips within New Jersey are arranged by request), then put them back."""
        authority = data.OPERATIONS["authority"]
        old = dict(authority)
        authority.update(switches)
        get_catalog.cache_clear()
        try:
            yield
        finally:
            authority.clear()
            authority.update(old)
            get_catalog.cache_clear()

    # ------------------------------------------------------------------ time and the minute loop
    def tick(self) -> None:
        """What production does every minute, now: Stripe's queued webhooks arrive, lapsed holds are released,
        the Stars daily job runs, and due email goes to (the stand-in for) Postmark."""
        self.stripe.deliver_queued()
        sweep_once(now=self.clock.now())
        self.mailbox.check_new()

    def wait(self, **delta) -> None:
        """Let time pass, with the minute loop running at the end of it (as it would have, many times)."""
        self.clock.advance(**delta)
        self.tick()

    @staticmethod
    def et(local: str) -> datetime:
        """A New York time as the site shows it, e.g. et("2026-11-24T06:20")."""
        return datetime.strptime(local, "%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo(ET)).astimezone(timezone.utc)

    def at(self, local: str) -> None:
        """Move the clock forward to a New York time, with the minute loop running when it gets there."""
        when = self.et(local)
        assert when >= self.clock.now(), f"the clock only moves forward ({local} is in the past)"
        self.clock.set(when)
        self.tick()

    # ------------------------------------------------------------------ database helpers
    def one(self, sql: str, *params) -> dict | None:
        with db.tx() as conn:
            return conn.execute(sql, params).fetchone()

    def all(self, sql: str, *params) -> list[dict]:
        with db.tx() as conn:
            return conn.execute(sql, params).fetchall()

    def booking(self, ref: str) -> dict:
        row = self.one("SELECT * FROM bookings WHERE ref = %s", ref)
        assert row, f"no booking {ref}"
        return row

    def latest_booking(self) -> dict:
        """The booking made last. The clock stands still between steps, so two bookings can share a created_at:
        the order of their first history entries (a serial) says which came last. (Notes logged later — a refund
        recorded, a flag cleared — have no status at either end and don't count.)"""
        row = self.one("""SELECT b.* FROM bookings b JOIN booking_events e ON e.booking_id = b.id
                          WHERE e.from_status IS NULL AND e.to_status IS NOT NULL ORDER BY e.id DESC LIMIT 1""")
        assert row, "no booking was made"
        return row

    def trip_url(self, booking: dict) -> str:
        return notifications.trip_url(booking["id"])

    def events(self, booking: dict) -> list[tuple[str | None, str | None]]:
        rows = self.all("SELECT from_status, to_status FROM booking_events WHERE booking_id = %s ORDER BY id",
                        booking["id"])
        return [(r["from_status"], r["to_status"]) for r in rows if r["to_status"]]

    # ------------------------------------------------------------------ the car's tracker
    def report_position(self, lat: float, lon: float, *, speed_knots: float = 20.0) -> dict:
        """The in-car tracker's position, forwarded by Traccar as production receives it."""
        s = get_settings()
        r = self.http.post("/api/tracking/traccar", headers={"Authorization": f"Bearer {s.traccar_forward_token}"},
                           json={"device": {"uniqueId": s.tracker_vehicle_id},
                                 "position": {"latitude": lat, "longitude": lon, "valid": True, "accuracy": 6,
                                              "speed": speed_knots, "course": 90,
                                              "fixTime": self.clock.now().isoformat()}})
        assert r.status_code == 200, r.text
        return r.json()
