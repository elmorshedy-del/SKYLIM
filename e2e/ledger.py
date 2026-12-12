"""The coverage ledger: what the site has, and what the run proved works.

A list of tests can only show what someone remembered to test. The ledger starts from the other end: it
lists everything the site has, read from the code itself, and records what every story touched:

    routes ........ every URL the app answers (from app.routes), with the status codes it gave
    emails ........ every kind of email the site can send (from services/notifications.py)
    transitions ... every booking status change the rules allow (from domain/status.py)
    buttons ....... every button, tab, checkbox and menu seen on a page, and whether one was pressed
    links ......... every link seen on a page or in an email, and what following it gave

At the end of a run the coverage test (test_zz_coverage.py) fails if anything on the first list was never
exercised, unless it is named in ledger_exclusions.py with the reason. Something added to the site later
therefore fails the run until a story covers it.
"""
from __future__ import annotations

import json
import re
import threading
from collections import Counter, defaultdict
from pathlib import Path

from starlette.routing import Match, Mount

from app.domain import status as status_rules
from app.services import email_templates, notifications

TOKEN_RE = re.compile(r"/(trip|s)/[A-Za-z0-9_-]{20,}")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SESSION_RE = re.compile(r"cs_test_[A-Za-z0-9]+")
EMAIL_RE = re.compile(r"^/admin/emails/[a-z_]+")          # the owner's editor for one email or another


# A page a form shows again at the address it posted to, instead of sending the browser back to it (the Stars
# rules editor's Preview, or a mistake in it): the same page, so its controls count as that page's.
SAME_PAGE = {"/admin/stars/settings": "/admin/stars"}


def page_key(path: str) -> str:
    """A page as a kind of page: /trip/<token> and /trip/<other token> are the same page."""
    path = SAME_PAGE.get(path, path)
    path = TOKEN_RE.sub(lambda m: f"/{m.group(1)}/{{token}}", path)
    path = SESSION_RE.sub("{session}", path)                  # Stripe's page for one payment or another
    path = EMAIL_RE.sub("/admin/emails/{email}", path)
    return UUID_RE.sub("{id}", path)


def email_kinds() -> list[str]:
    """Every kind of email the site sends: the ones the owner words in /admin → Emails (services/email_templates),
    and any kind written straight into the outbox elsewhere, should one ever be."""
    kinds = set(email_templates.kinds())
    for path in Path(notifications.__file__).resolve().parents[1].rglob("*.py"):
        for m in re.finditer(r"INSERT INTO outbox \(([^)]*)\)\s*VALUES \(([^)]*)\)", path.read_text()):
            cols = [c.strip() for c in m.group(1).split(",")]
            vals = [v.strip() for v in m.group(2).split(",")]
            if "kind" in cols and len(vals) == len(cols) and vals[cols.index("kind")].startswith("'"):
                kinds.add(vals[cols.index("kind")].strip("'"))
    return sorted(kinds)


OWNER_KINDS = notifications.OWNER_KINDS          # the emails that go to the owner, from the same list


def flat_routes(app) -> list:
    """The app's routes in the order it tries them, with included routers opened up (FastAPI keeps each
    include_router as one entry whose routes carry their full address)."""
    out = []
    for r in app.routes:
        if hasattr(r, "effective_route_contexts"):
            out.extend(r.effective_route_contexts())
        else:
            out.append(r)
    return out


class Ledger:
    def __init__(self, app):
        self.app = app
        self._lock = threading.Lock()
        self.routes: dict[tuple[str, str], dict] = {}
        self._flat = flat_routes(app)
        for r in self._flat:
            if isinstance(r, Mount):
                self.routes[("GET", r.path + "/{path}")] = {"statuses": Counter(), "stories": set()}
                continue
            methods = set(getattr(r, "methods", None) or {"GET"})
            if "GET" in methods:
                methods.discard("HEAD")          # HEAD comes free with every GET page
            for m in methods:
                self.routes[(m, r.path)] = {"statuses": Counter(), "stories": set()}
        self.emails = {k: {"count": 0, "stories": set()} for k in email_kinds()}
        self.transitions = {(None, "requested"): set()}
        for a, targets in status_rules._ALLOWED.items():
            for b in targets:
                self.transitions[(a.value, b.value)] = set()
        self.buttons: dict[tuple[str, str], dict] = {}
        self.links: dict[str, dict] = {}
        self.findings: list[dict] = []
        self.unmatched: Counter = Counter()

    # ------------------------------------------------------------------ recording
    def route_for(self, scope: dict) -> str | None:
        for r in self._flat:
            m, _ = r.matches(scope)
            if m == Match.FULL:
                return r.path + "/{path}" if isinstance(r, Mount) else r.path
        return None

    def hit(self, method: str, path_template: str | None, raw_path: str, status: int, story: str) -> None:
        with self._lock:
            key = ("GET" if method == "HEAD" else method, path_template)
            entry = self.routes.get(key)
            if entry is None:
                self.unmatched[(method, raw_path, status)] += 1
                return
            entry["statuses"][status] += 1
            entry["stories"].add(story)

    def email(self, kind: str, story: str) -> None:
        with self._lock:
            e = self.emails.setdefault(kind, {"count": 0, "stories": set()})
            e["count"] += 1
            e["stories"].add(story)

    def transition(self, a: str | None, b: str, story: str) -> None:
        with self._lock:
            self.transitions.setdefault((a, b), set()).add(story)

    def saw_controls(self, page: str, controls: list[dict], story: str) -> None:
        with self._lock:
            for c in controls:
                e = self.buttons.setdefault((page_key(page), c["key"]), {
                    "label": c["label"], "kind": c["kind"], "seen": set(), "pressed": set()})
                e["seen"].add(story)

    def pressed(self, page: str, key: str, label: str, kind: str, story: str) -> None:
        with self._lock:
            e = self.buttons.setdefault((page_key(page), key), {"label": label, "kind": kind, "seen": set(),
                                                               "pressed": set()})
            e["seen"].add(story)
            e["pressed"].add(story)

    def unpress(self, page: str, key: str, story: str) -> None:
        """Take back a press that was stopped before it did anything (the crawl's guard): it isn't coverage."""
        with self._lock:
            e = self.buttons.get((page_key(page), key))
            if e:
                e["pressed"].discard(story)

    def forget_control(self, page: str, key: str) -> None:
        """A control the run put on the page itself (the crawl's self-check): not the site's, not coverage."""
        with self._lock:
            self.buttons.pop((page_key(page), key), None)

    def saw_link(self, url: str, where: str, story: str) -> None:
        with self._lock:
            e = self.links.setdefault(url, {"where": set(), "result": None, "stories": set()})
            e["where"].add(where)
            e["stories"].add(story)

    def link_result(self, url: str, result: str) -> None:
        with self._lock:
            self.links.setdefault(url, {"where": set(), "result": None, "stories": set()})["result"] = result

    def finding(self, story: str, what: str, detail: str) -> None:
        with self._lock:
            self.findings.append({"story": story, "what": what, "detail": detail})

    # ------------------------------------------------------------------ reading back
    def snapshot(self) -> dict:
        """Plain data for the report and the coverage test."""
        with self._lock:
            return {
                "routes": [{"method": m, "path": p, "statuses": dict(e["statuses"]), "stories": sorted(e["stories"])}
                           for (m, p), e in sorted(self.routes.items(), key=lambda kv: (kv[0][1], kv[0][0]))],
                "emails": [{"kind": k, "to": "owner" if k in OWNER_KINDS else "rider", "count": e["count"],
                            "stories": sorted(e["stories"])} for k, e in sorted(self.emails.items())],
                "transitions": [{"from": a, "to": b, "stories": sorted(s)}
                                for (a, b), s in sorted(self.transitions.items(), key=lambda kv: (kv[0][0] or "", kv[0][1]))],
                "buttons": [{"page": p, "key": k, "label": e["label"], "kind": e["kind"],
                             "seen": sorted(e["seen"]), "pressed": sorted(e["pressed"])}
                            for (p, k), e in sorted(self.buttons.items())],
                "links": [{"url": u, "where": sorted(e["where"]), "result": e["result"], "stories": sorted(e["stories"])}
                          for u, e in sorted(self.links.items())],
                "findings": list(self.findings),
                "unmatched": [{"method": m, "path": p, "status": s, "count": n}
                              for (m, p, s), n in sorted(self.unmatched.items())],
            }

    def merge_file(self, path: Path) -> None:
        """Add another run's ledger (the explorers run in their own process) to this one's file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        mine = self.snapshot()
        if path.exists():
            other = json.loads(path.read_text())
            mine = merge(other, mine)
        path.write_text(json.dumps(mine, indent=1, default=str))


def merge(a: dict, b: dict) -> dict:
    """Two ledger snapshots as one."""
    out = {}

    def by(rows, *keys):
        return {tuple(r[k] for k in keys): r for r in rows}

    def union(x, y, field):
        return sorted(set(x.get(field) or []) | set(y.get(field) or []))

    routes = by(a["routes"], "method", "path")
    for k, r in by(b["routes"], "method", "path").items():
        if k in routes:
            st = defaultdict(int, {int(s): n for s, n in routes[k]["statuses"].items()})
            for s, n in r["statuses"].items():
                st[int(s)] += n
            routes[k] = {**r, "statuses": dict(st), "stories": union(routes[k], r, "stories")}
        else:
            routes[k] = r
    out["routes"] = sorted(routes.values(), key=lambda r: (r["path"], r["method"]))
    emails = by(a["emails"], "kind")
    for k, r in by(b["emails"], "kind").items():
        if k in emails:
            emails[k] = {**r, "count": emails[k]["count"] + r["count"], "stories": union(emails[k], r, "stories")}
        else:
            emails[k] = r
    out["emails"] = sorted(emails.values(), key=lambda r: r["kind"])
    tr = by(a["transitions"], "from", "to")
    for k, r in by(b["transitions"], "from", "to").items():
        tr[k] = {**r, "stories": union(tr.get(k, {}), r, "stories")}
    out["transitions"] = sorted(tr.values(), key=lambda r: (r["from"] or "", r["to"]))
    bt = by(a["buttons"], "page", "key")
    for k, r in by(b["buttons"], "page", "key").items():
        if k in bt:
            bt[k] = {**r, "seen": union(bt[k], r, "seen"), "pressed": union(bt[k], r, "pressed")}
        else:
            bt[k] = r
    out["buttons"] = sorted(bt.values(), key=lambda r: (r["page"], r["key"]))
    ln = by(a["links"], "url")
    for k, r in by(b["links"], "url").items():
        if k in ln:
            ln[k] = {**r, "where": union(ln[k], r, "where"), "stories": union(ln[k], r, "stories"),
                     "result": r["result"] or ln[k]["result"]}
        else:
            ln[k] = r
    out["links"] = sorted(ln.values(), key=lambda r: r["url"])
    out["findings"] = a["findings"] + b["findings"]
    out["unmatched"] = a.get("unmatched", []) + b.get("unmatched", [])
    return out


class Recorder:
    """ASGI wrapper round the app: notes every request's route and status in the ledger."""

    def __init__(self, app, ledger: Ledger, stage):
        self.app, self.ledger, self.stage = app, ledger, stage

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        seen = {"status": 500}
        # Matched before the app runs: routing writes into the scope it is given (a mounted app's root path),
        # after which the same request no longer matches its own route.
        template = self.ledger.route_for(dict(scope))

        async def _send(message):
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            self.ledger.hit(scope["method"], template, scope["path"], seen["status"], self.stage.story)
            if seen["status"] >= 500 and seen["status"] != 503:      # 503: a feature switched off says so
                self.ledger.finding(self.stage.story, "server error",
                                    f"{scope['method']} {scope['path']} answered {seen['status']}")
