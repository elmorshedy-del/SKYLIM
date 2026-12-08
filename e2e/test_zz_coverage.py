"""The coverage test: it runs last, after every story and explorer, and fails if something the site has was never
exercised by the run — an address it answers, a kind of email, a status change the rules allow, a control seen on a
page but never pressed, a link never followed — unless ledger_exclusions.py names it with the reason.

The list of what the site has is read from the site's own code (ledger.py), not written by hand: something added to
the site later fails the run until a story covers it.

Only a whole run is judged (python3 -m e2e, or pytest e2e with nothing left out); with part of the suite this test
is skipped.
"""
from __future__ import annotations

import pytest

from e2e import ledger_exclusions as allowed


def gaps(snap: dict) -> list[str]:
    """What the run never exercised, in words, leaving out what ledger_exclusions.py names."""
    out = []
    for r in snap["routes"]:
        if not r["stories"] and (r["method"], r["path"]) not in allowed.ROUTES:
            out.append(f"never requested: {r['method']} {r['path']}")
    for e in snap["emails"]:
        if not e["count"] and e["kind"] not in allowed.EMAILS:
            out.append(f"never sent: the {e['kind']} email (to the {e['to']})")
    for t in snap["transitions"]:
        if not t["stories"] and (t["from"], t["to"]) not in allowed.TRANSITIONS:
            out.append(f"never happened: a trip going from {t['from'] or 'nothing'} to {t['to']}")
    for b in snap["buttons"]:
        if not b["pressed"] and (b["page"], b["key"]) not in allowed.BUTTONS:
            out.append(f"seen but never pressed: “{b['label']}” ({b['kind']}) on {b['page']} — key {b['key']!r}")
    for link in snap["links"]:
        if link["result"] is None and link["url"] not in allowed.LINKS:
            out.append(f"seen but never followed: {link['url']} (on {sorted(link['where'])[0]})")
    return out


def stale_exclusions(snap: dict) -> list[str]:
    """Exclusions for something that no longer exists or is now exercised: they hide nothing and should go."""
    out = []
    routes = {(r["method"], r["path"]): r for r in snap["routes"]}
    for key in allowed.ROUTES:
        if key not in routes or routes[key]["stories"]:
            out.append(f"ROUTES {key}")
    emails = {e["kind"]: e for e in snap["emails"]}
    out += [f"EMAILS {k!r}" for k in allowed.EMAILS if k not in emails or emails[k]["count"]]
    transitions = {(t["from"], t["to"]): t for t in snap["transitions"]}
    out += [f"TRANSITIONS {k}" for k in allowed.TRANSITIONS if k not in transitions or transitions[k]["stories"]]
    buttons = {(b["page"], b["key"]): b for b in snap["buttons"]}
    out += [f"BUTTONS {k}" for k in allowed.BUTTONS if k in buttons and buttons[k]["pressed"]]
    links = {link["url"]: link for link in snap["links"]}
    out += [f"LINKS {k!r}" for k in allowed.LINKS if k in links and links[k]["result"] is not None]
    return out


def test_zz_coverage(request, stage):
    """Everything the site has was exercised by this run (or is named, with the reason, in ledger_exclusions.py)."""
    if not getattr(request.config, "_e2e_whole_run", False):
        pytest.skip("coverage is judged on a whole run only: python3 -m e2e")
    snap = stage.ledger.snapshot()
    missing = gaps(snap)
    stale = stale_exclusions(snap)
    request.config._e2e_coverage = {"gaps": missing, "stale": stale, "unmatched": snap.get("unmatched", [])}
    message = []
    if missing:
        message.append(f"{len(missing)} thing(s) the site has were never exercised by the run:\n- "
                       + "\n- ".join(missing))
    if stale:
        message.append("ledger_exclusions.py names things that no longer need excusing (now exercised, or gone):\n- "
                       + "\n- ".join(stale))
    assert not message, "\n\n".join(message)
