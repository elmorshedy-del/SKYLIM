"""Set-up for the end-to-end run: `python3 -m e2e` (or `pytest e2e`).

It needs PostgreSQL with an empty database it may wipe (E2E_DATABASE_URL, by default
postgresql://meridian:meridian@localhost/meridian_e2e) and Chromium with Playwright for Python.

Every test is a story. Before it the stage is reset (empty database, clock at Fri Nov 20 2026 10:00 AM ET,
no mail). After it, whatever the story asserted itself, the run also checks:
  * every email it caused was delivered, is right in every checked way (mailbox.py), and reads exactly as
    the approved copy in golden/<story>.txt;
  * no page showed a script error or a refused request the story didn't expect, and nothing tried to reach
    an address outside the site;
  * the site never answered with a server error.
The report (reports/e2e/index.html) is written at the end, with every page and email pictured.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from e2e.cast import ADMIN_PASSWORD, EVERYONE, OWNER_EMAIL, free_port  # noqa: E402  (imports nothing from the site)

PORT = int(os.environ.get("E2E_PORT") or free_port())
BASE = f"http://127.0.0.1:{PORT}"
DATABASE_URL = os.environ.get("E2E_DATABASE_URL", "postgresql://meridian:meridian@localhost/meridian_e2e")
# What the site and the stage connect with: `now()` is looked up in public first, where the run's clock is
# (stage.put_clock_in_database), so the times the database writes itself follow the story's clock.
SITE_DATABASE_URL = (DATABASE_URL + ("&" if "?" in DATABASE_URL else "?")
                     + "options=-c%20search_path%3Dpublic%2Cpg_catalog")
REPORT = Path(os.environ.get("E2E_REPORT_DIR", ROOT / "reports" / "e2e"))

os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": SITE_DATABASE_URL,
    "PUBLIC_BASE_URL": BASE,
    "SECRET_KEY": "e2e-secret-key-that-is-long-enough-0123456789",
    "OWNER_EMAIL": OWNER_EMAIL,
    "PAYMENTS_ENABLED": "true",
    "STRIPE_SECRET_KEY": "sk_test_e2e_stand_in",
    "STRIPE_WEBHOOK_SECRET": "whsec_e2e_stand_in",
    "POSTMARK_SERVER_TOKEN": "e2e-postmark-stand-in",
    "EMAIL_FROM": "Celeste Luxury Limo <reserve@celesteluxurylimousine.com>",
    "EMAIL_ALLOWLIST": ",".join([p.email for p in EVERYONE] + [OWNER_EMAIL]),
    "TRACKING_ENABLED": "true",
    "TRACKER_PHONE_ID": "e2e-phone-device",
    "TRACKER_VEHICLE_ID": "e2e-car-tracker",
    "TRACCAR_FORWARD_TOKEN": "e2e-forward-token",
    "MIN_NOTICE_MINUTES": "360",
    "HOLD_MINUTES": "360",
    "INSTANT_HOLD_MINUTES": "35",
    "AUTO_MIGRATE": "false",
    "BACKGROUND_JOBS": "false",
})

import psycopg  # noqa: E402
import pytest  # noqa: E402

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.security import hash_password  # noqa: E402

os.environ["ADMIN_PASSWORD_HASH"] = hash_password(ADMIN_PASSWORD, n=2**10)
get_settings.cache_clear()

from e2e import known  # noqa: E402
from e2e.actors import Owner, Rider  # noqa: E402
from e2e.browser import Browsers  # noqa: E402
from e2e.stage import JORDAN, Stage, put_clock_in_database  # noqa: E402

RESULTS: list[dict] = []
STAGE: list[Stage] = []


def _prepare_database() -> None:
    try:
        conn = psycopg.connect(DATABASE_URL, autocommit=True)
    except psycopg.OperationalError as e:
        raise pytest.UsageError(
            f"The end-to-end run needs an empty PostgreSQL database it may wipe: {DATABASE_URL}\n"
            f"Create it once, e.g.  createdb -O meridian meridian_e2e   (or set E2E_DATABASE_URL).\n{e}")
    with conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        put_clock_in_database(conn)
    db.migrate(SITE_DATABASE_URL)


@pytest.fixture(scope="session")
def stage():
    _prepare_database()
    s = Stage(BASE, PORT, SITE_DATABASE_URL)
    s.start()
    STAGE.append(s)
    yield s
    s.stop()
    db.close_pool()


@pytest.fixture(scope="session")
def browsers(stage):
    from playwright.sync_api import sync_playwright

    import shutil

    shutil.rmtree(REPORT / "shots", ignore_errors=True)    # pictures from an earlier run
    REPORT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = Browsers(stage, p, REPORT)
        yield b
        b.browser.close()


class Story:
    """What a story test gets: the stage, the people, and shortcuts."""

    def __init__(self, stage: Stage, browsers: Browsers, name: str):
        self.stage, self.browsers, self.name = stage, browsers, name
        self.mail, self.stripe, self.clock = stage.mailbox, stage.stripe, stage.clock
        self.allow_golden_change = False
        self.notes: list[str] = []
        self.undelivered_ok: set[str] = set()     # kinds of email this story shows staying undelivered (with a note)
        self.golden = True                        # explorers send made-up words: no approved copy to compare
        self.facts: list[str] = []                # what an explorer did, for the report (not a finding)
        self.known: Counter = Counter()           # problems already told to the owner, met by this story

    def sort_known(self, problems: list[str]) -> list[str]:
        """The problems that are new; known ones are counted and become one note each at the story's end."""
        return known.sort(problems, self.known)

    def note(self, text: str) -> None:
        """Something the story found that works as built but deserves the owner's eye. It doesn't fail the run;
        the report lists it under 'Worth a look'."""
        self.notes.append(text)

    def rider(self, person=JORDAN, device: str = "desktop") -> Rider:
        return Rider(self.browsers.open(person.first.lower(), device), person)

    def owner(self, device: str = "desktop", signed_in: bool = True) -> Owner:
        o = Owner(self.browsers.open("owner", device), ADMIN_PASSWORD)
        if signed_in:
            o.sign_in()
        return o

    def tick(self) -> None:
        self.stage.tick()

    def wait(self, **delta) -> None:
        self.stage.wait(**delta)

    def booking(self, ref: str | None = None) -> dict:
        return self.stage.booking(ref) if ref else self.stage.latest_booking()


@pytest.fixture
def story(request, stage, browsers):
    name = request.node.name.removeprefix("test_")
    stage.reset(name)
    st = Story(stage, browsers, name)
    started = time.monotonic()
    yield st
    record = {"name": name, "doc": (request.node.function.__doc__ or "").strip(), "module": request.node.module.__name__,
              "seconds": None, "problems": [], "emails": [], "golden": None, "diff": None}
    problems = []
    try:
        stage.tick()                                   # the minute loop runs, as it would after the last step
        problems += stage.mailbox.check_all()
        for row in stage.mailbox.stuck():
            if row["kind"] in st.undelivered_ok:
                continue
            problems.append(f"email {row['kind']} to {row['to_email']} was never delivered ({row['status']}: "
                            f"{row['last_error']})")
        for m in stage.mailbox.messages:
            if m.html:
                m.shots = browsers.render_email(m, name)
                problems += [f"{m.kind} → {m.to}: {p}" for p in m.problems if p.startswith("the designed copy is")]
        golden, diff = (stage.mailbox.compare_golden(name, story_passed=not getattr(request.node, "_e2e_failed", False))
                        if st.golden else ("not compared", None))
        record.update(golden=golden, diff=diff)
        if golden == "changed" and not st.allow_golden_change and not getattr(request.node, "_e2e_failed", False):
            problems.append(f"the emails differ from the approved copy (golden/{name}.txt; if the change is "
                            f"right, E2E_UPDATE=emails approves it):\n{diff}")
        elif golden == "missing":
            problems.append(f"no approved copy of this story's emails (golden/{name}.txt)")
        problems += browsers.end_story()
        problems += [f"{f['what']}: {f['detail']}" for f in stage.ledger.findings if f["story"] == name]
        for r in stage.all("SELECT from_status, to_status FROM booking_events WHERE to_status IS NOT NULL"):
            stage.ledger.transition(r["from_status"], r["to_status"], name)
        problems = st.sort_known(problems)                  # told to the owner already: noted, not failed
        st.notes += known.notes(st.known)
    finally:
        record["seconds"] = round(time.monotonic() - started, 1)
        record["problems"] = problems
        record["emails"] = [{"n": m.n, "kind": m.kind, "to": m.to, "subject": m.shown_subject, "text": m.text,
                             "html": bool(m.html), "shots": m.shots, "problems": m.problems, "at": m.at}
                            for m in stage.mailbox.messages]
        record["shots"] = browsers.gallery.get(name, [])
        record["stripe"] = [d.__dict__ for d in stage.stripe.deliveries]
        record["notes"] = st.notes
        record["facts"] = st.facts
        record["outcome"] = "failed" if problems else "passed"
        RESULTS.append(record)
    assert not problems, "after the story:\n- " + "\n- ".join(problems)


def pytest_sessionstart(session):
    session.config._e2e_started = time.monotonic()


def pytest_collection_finish(session):
    """A whole run has every story and explorer in it, nothing left out: only then is coverage judged."""
    present = {Path(str(item.fspath)).name for item in session.items}
    every = {p.name for p in Path(__file__).parent.glob("test_*.py")}
    o = session.config.option
    session.config._e2e_whole_run = (present >= every and not o.keyword and not o.markexpr
                                     and not getattr(o, "deselect", None) and not getattr(o, "lf", False))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.failed and rep.when == "call":
        item._e2e_failed = True                          # the story's own steps failed (see the story fixture)
        name = item.name.removeprefix("test_")
        item.config._e2e_failures = getattr(item.config, "_e2e_failures", {})
        item.config._e2e_failures[name] = _failure_text(rep)


def _failure_text(rep) -> str:
    """What went wrong, for the report and the summary: the error itself on the first line (the failed check's
    message, or e.g. NameError: …), where it happened, then the end of the traceback."""
    crash = getattr(rep.longrepr, "reprcrash", None)
    head = (getattr(crash, "message", "") or "").strip()
    if head and getattr(crash, "path", None):
        head += f"\n(at {Path(crash.path).name}, line {crash.lineno})"
    return (head + "\n\n" if head else "") + str(rep.longrepr)[-4000:]


def pytest_sessionfinish(session, exitstatus):
    if not STAGE:
        return
    failures = getattr(session.config, "_e2e_failures", {})
    for r in RESULTS:
        if r["name"] in failures:
            r["outcome"] = "failed"
            r["problems"] = [failures[r["name"]]] + r["problems"]
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "stories.json").write_text(json.dumps(RESULTS, indent=1, default=str))
    (REPORT / "run.json").write_text(json.dumps({
        "whole_run": getattr(session.config, "_e2e_whole_run", False),
        "coverage": getattr(session.config, "_e2e_coverage", None),
        "exit_status": int(exitstatus), "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "known_unseen": ([k.words for k in known.unseen()] if getattr(session.config, "_e2e_whole_run", False)
                         else None),
        "seconds": round(time.monotonic() - getattr(session.config, "_e2e_started", time.monotonic()), 1),
    }, indent=1, default=str))
    (REPORT / "ledger.json").write_text(json.dumps(STAGE[0].ledger.snapshot(), indent=1, default=str))
    try:
        from e2e import report
        report.write(REPORT)
    except Exception as e:  # the report must never hide the test results
        print(f"\ncould not write the report: {e}")
