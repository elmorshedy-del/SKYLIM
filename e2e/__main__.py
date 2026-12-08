"""`python3 -m e2e`: the whole end-to-end run in one command, then a summary and where the report is.

    python3 -m e2e                          every story, explorer, page, control and link
    python3 -m e2e -k cancel                only the stories whose names mention "cancel"
    python3 -m e2e e2e/test_tracking.py     only one file of stories
    E2E_UPDATE=look,axe python3 -m e2e e2e/test_pages.py
                                            approve the pages' current pictures and accessibility results
    E2E_UPDATE=emails python3 -m e2e        approve the emails as they are now (after reading the report)
    E2E_EXPLORE_EXAMPLES=300 python3 -m e2e e2e/test_explore.py
                                            let the explorers walk longer

Anything after the command goes to pytest as it is. What was never exercised is judged only on a run of the
whole suite (no -k, no file named). See e2e/README.md.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = Path(os.environ.get("E2E_REPORT_DIR", ROOT / "reports" / "e2e"))
DATABASE_URL = os.environ.get("E2E_DATABASE_URL", "postgresql://meridian:meridian@localhost/meridian_e2e")
HOW = ("Create it once, e.g.  createdb -O meridian meridian_e2e\n"
       "or point E2E_DATABASE_URL at an empty PostgreSQL database the run may wipe.")


def database_ready(url: str) -> bool:
    """The run's database is there (made if it's missing and the user may make databases)."""
    import psycopg
    from psycopg import conninfo, sql

    parts = conninfo.conninfo_to_dict(url)
    shown = f"{parts.get('dbname')} on {parts.get('host', 'localhost')} as {parts.get('user', 'the current user')}"
    try:
        psycopg.connect(url, connect_timeout=5).close()
        return True
    except psycopg.OperationalError as e:
        if "does not exist" not in str(e):
            print(f"Can't reach the test database ({shown}):\n  {str(e).strip()}\n{HOW}")
            return False
    try:
        with psycopg.connect(conninfo.make_conninfo(url, dbname="postgres"), autocommit=True,
                             connect_timeout=5) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(parts["dbname"])))
        print(f"Made the test database ({shown}).")
        return True
    except psycopg.Error as e:
        print(f"The test database ({shown}) doesn't exist and couldn't be made:\n  {str(e).strip()}\n{HOW}")
        return False


def browser_ready() -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright isn't installed:  pip install -r requirements-dev.txt")
        return False
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception as e:  # noqa: BLE001  (any failure to start the browser: say how to get it)
        first = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        print(f"Playwright can't start Chromium ({first}):  python3 -m playwright install chromium")
        return False


def summary() -> None:
    """What the run found, in a few lines, and where the report is."""
    from e2e.report import _coverage, is_known

    def load(name: str, default):
        try:
            return json.loads((REPORT / name).read_text())
        except (OSError, ValueError):
            return default

    stories, run, ledger = load("stories.json", []), load("run.json", {}), load("ledger.json", {})
    if not stories:
        return
    failed = [s for s in stories if s.get("outcome") == "failed"]
    worth = defaultdict(set)
    for s in stories:
        for n in s.get("notes") or []:
            worth[n].add(s["name"])
    known = [n for n in worth if is_known(n)]
    minutes = f" in {round(run['seconds'] / 60, 1)} minutes" if run.get("seconds") else ""
    gaps = (run.get("coverage") or {}).get("gaps") or []
    print(f"\nEnd-to-end run{minutes}: {len(stories)} stories, {len(stories) - len(failed)} passed, "
          f"{len(failed)} found something to fix."
          + (f" The run fails: {len(gaps)} thing(s) the site has were never exercised." if gaps else ""))
    for s in failed:
        first = next(iter(s.get("problems") or []), "").strip().splitlines()
        print(f"  ✗ {s['name']}: {first[0][:150] if first else 'failed'}")
    print(f"  Worth a look: {len(worth) - len(known)} things.  Known problems met: {len(known)}.")
    cover = _coverage(ledger)
    if cover:
        print("  Exercised: " + ", ".join(f"{what.lower()} {done}/{total}" for what, done, total, _ in cover))
    if gaps:
        print(f"  Never exercised: {len(gaps)} (listed in the report)")
    elif not run.get("whole_run"):
        print("  (Part of the suite: what was never exercised is judged on a whole run only.)")
    print(f"  Report: {REPORT / 'index.html'}   (in one file, to send on: {REPORT / 'summary.html'})")


def main(args: list[str]) -> int:
    os.chdir(ROOT)
    if not database_ready(DATABASE_URL) or not browser_ready():
        return 2
    import pytest

    named = [a for a in args if not a.startswith("-") and Path(a.split("::")[0]).exists()]
    quiet = any(a.startswith("-q") for a in args)
    code = pytest.main(([] if named else ["e2e"]) + ["-p", "no:cacheprovider"] + ([] if quiet else ["-v"]) + args)
    summary()
    return int(code)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
