"""The run's report: one page, reports/e2e/index.html, readable without knowing the code.

It says first whether everything passed and what needs fixing, then what is worth a look, then how much of the
site the run covered, then every story — what it checks, what it found, the emails it caused (pictured as a mail
app shows them, with their words), its pictures and what Stripe sent — then every page's picture as approved.

Everything it shows comes from the files the run leaves next to it: stories.json, ledger.json, run.json and
look/index.json, with the pictures in shots/ and look/.

summary.html is the same page in one file, to open on a phone or send on: the pictures of the pages are inside it,
the pictures of each step and email are left out (they stay in index.html, next to their folder).
"""
from __future__ import annotations

import base64
import json
from collections import defaultdict
from html import escape
from pathlib import Path

PARTS = [  # the report's order, with a plain title for each file of stories
    ("e2e.test_booking", "Booking and paying"),
    ("e2e.test_requests", "Requests the owner approves"),
    ("e2e.test_cancelling", "Cancelling and refunds"),
    ("e2e.test_trip_day", "The trip day"),
    ("e2e.test_tracking", "Sharing the trip and following the car"),
    ("e2e.test_stars", "Celeste Stars"),
    ("e2e.test_admin", "The owner's dashboard"),
    ("e2e.test_edges", "Mistakes, races and odd moments"),
    ("e2e.test_explore", "Explorers: thousands of random paths"),
    ("e2e.test_pages", "Every page, control and link"),
    ("e2e.test_zz_coverage", "Coverage"),
]

CSS = """
:root{--bg:#fbfaf7;--card:#fff;--ink:#1d1b18;--muted:#6b665e;--line:#e6e1d8;--ok:#1f7a4d;--okbg:#e7f4ec;
--bad:#b3261e;--badbg:#fbe9e7;--warn:#8a5a00;--warnbg:#fdf3dc;--accent:#7a5c1e;--code:#f4f1ea}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#151412;--card:#1e1c19;--ink:#ece8e1;
--muted:#a39d93;--line:#34312c;--ok:#6fcf97;--okbg:#17301f;--bad:#ff8a80;--badbg:#3a1a17;--warn:#f2c46d;
--warnbg:#33290f;--accent:#d8b672;--code:#25231f}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",
Roboto,Helvetica,Arial,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 12px;padding-top:8px;border-top:1px solid var(--line)}
h3{font-size:16px;margin:18px 0 8px}p{margin:6px 0}a{color:var(--accent)}
.muted{color:var(--muted)}.small{font-size:13px}
.verdict{border-radius:12px;padding:16px 18px;margin:16px 0;font-size:17px}
.verdict.ok{background:var(--okbg);color:var(--ok)}.verdict.bad{background:var(--badbg);color:var(--bad)}
.stats{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin:12px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.stat b{display:block;font-size:22px}.stat span{color:var(--muted);font-size:13px}
ul.items{padding-left:20px;margin:6px 0}ul.items li{margin:4px 0}
details.story{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:8px 0}
details.story>summary{cursor:pointer;padding:10px 14px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
details.story>div{padding:0 14px 14px}
.badge{font-size:12px;font-weight:600;border-radius:999px;padding:2px 9px;white-space:nowrap}
.badge.passed{background:var(--okbg);color:var(--ok)}.badge.failed{background:var(--badbg);color:var(--bad)}
.badge.note{background:var(--warnbg);color:var(--warn)}
.box{border-radius:8px;padding:8px 12px;margin:8px 0}.box.bad{background:var(--badbg)}.box.warn{background:var(--warnbg)}
pre{white-space:pre-wrap;word-break:break-word;background:var(--code);border-radius:8px;padding:10px 12px;
font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;margin:6px 0;max-height:420px;overflow:auto}
table{border-collapse:collapse;width:100%;font-size:13.5px}td,th{border-bottom:1px solid var(--line);padding:6px 8px;
text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600}
.scroll{overflow-x:auto}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin:8px 0}
.gallery figure{margin:0}.gallery img{width:100%;height:auto;border:1px solid var(--line);border-radius:6px;
background:#fff;display:block}.gallery figcaption{font-size:12px;color:var(--muted);margin-top:3px;word-break:break-word}
.looks img{max-height:260px;object-fit:cover;object-position:top}
nav.toc{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px;margin:8px 0}
.bar{height:8px;border-radius:4px;background:var(--line);overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;background:var(--ok)}
"""


def _e(x) -> str:
    return escape(str(x), quote=True)


def _title(name: str) -> str:
    return name.replace("_", " ").strip().capitalize()


def _load(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _items(lines) -> str:
    lines = list(lines)
    return '<ul class="items">' + "".join(f"<li>{_e(x)}</li>" for x in lines) + "</ul>" if lines else ""


def _stat(value, label: str) -> str:
    return f'<div class="stat"><b>{_e(value)}</b><span>{_e(label)}</span></div>'


def _figure(src: str, caption: str, strong: bool = False, link: bool = True) -> str:
    cap = f"<b>{_e(caption)}</b>" if strong else _e(caption)
    img = f'<img loading="lazy" src="{_e(src)}" alt="">'
    if link:
        img = f'<a href="{_e(src)}">{img}</a>'
    return f"<figure>{img}<figcaption>{cap}</figcaption></figure>"


def is_known(note: str) -> bool:
    """A problem already told to the owner (known.py, or an accessibility problem approved in golden/axe.json)."""
    return note.startswith(("Known problem", "Accessibility (known"))


def _coverage(ledger: dict) -> list[tuple[str, int, int, str]]:
    """(what, done, all, how it is counted) for each list in the ledger."""
    if not ledger:
        return []
    routes, emails = ledger.get("routes", []), ledger.get("emails", [])
    trans, buttons, links = ledger.get("transitions", []), ledger.get("buttons", []), ledger.get("links", [])
    return [
        ("Addresses the site answers", sum(1 for r in routes if r["stories"]), len(routes), "requested at least once"),
        ("Kinds of email", sum(1 for e in emails if e["count"]), len(emails), "sent and checked at least once"),
        ("Status changes the rules allow", sum(1 for t in trans if t["stories"]), len(trans), "made at least once"),
        ("Controls seen on pages", sum(1 for b in buttons if b["pressed"]), len(buttons), "pressed at least once"),
        ("Links seen on pages and in emails", sum(1 for x in links if x["result"] is not None), len(links),
         "followed (on the site) or checked (elsewhere)"),
    ]


def _story(r: dict, standalone: bool = False) -> str:
    out = []
    outcome = r.get("outcome", "passed")
    notes = r.get("notes") or []
    badge = f'<span class="badge {_e(outcome)}">{_e(outcome)}</span>'
    if notes:
        badge += f' <span class="badge note">{len(notes)} worth a look</span>'
    secs = r.get("seconds")
    out.append(f'<details class="story" id="{_e(r["name"])}"{" open" if outcome == "failed" else ""}>'
               f'<summary><b>{_e(_title(r["name"]))}</b> {badge}'
               f'<span class="muted small">{_e(secs) + " s" if secs is not None else ""}</span></summary><div>')
    if r.get("doc"):
        out.append(f'<p>{_e(" ".join(r["doc"].split()))}</p>')
    if r.get("problems"):
        out.append('<div class="box bad"><b>Needs fixing</b>'
                   + "".join(f"<pre>{_e(p)}</pre>" for p in r["problems"]) + "</div>")
    if notes:
        out.append('<div class="box warn"><b>Worth a look</b>' + _items(notes) + "</div>")
    if r.get("facts"):
        out.append("<h3>What it did</h3>" + _items(r["facts"]))
    emails = r.get("emails") or []
    if emails:
        out.append(f'<h3>Emails ({len(emails)})</h3><p class="muted small">Compared word for word with the approved '
                   f'copy (e2e/golden/{_e(r["name"])}.txt): {_e(r.get("golden") or "not compared")}.</p>')
        if r.get("diff"):
            out.append(f"<pre>{_e(r['diff'])}</pre>")
        out.append('<div class="scroll"><table><tr><th>#</th><th>Kind</th><th>To</th><th>Subject</th>'
                   '<th>Checks</th></tr>')
        for m in emails:
            checks = "all passed" if not m.get("problems") else "; ".join(m["problems"])
            out.append(f"<tr><td>{_e(m.get('n'))}</td><td>{_e(m.get('kind'))}</td><td>{_e(m.get('to'))}</td>"
                       f"<td>{_e(m.get('subject'))}</td><td>{_e(checks)}</td></tr>")
        out.append("</table></div>")
        pictured = [m for m in emails if m.get("shots")]
        if pictured and standalone:
            out.append(f'<p class="muted small">{sum(len(m["shots"]) for m in pictured)} pictures of these emails, '
                       "as a mail app shows them, are in the full report (index.html).</p>")
        elif pictured:
            out.append('<div class="gallery">' + "".join(
                _figure(f"shots/{r['name']}/{file}", f"{m.get('kind')} — {device}")
                for m in pictured for device, file in sorted(m["shots"].items())) + "</div>")
        for m in emails:
            if m.get("text"):
                out.append(f"<details><summary class=\"small\">The words of email {_e(m.get('n'))}: "
                           f"{_e(m.get('subject'))}</summary><pre>{_e(m['text'])}</pre></details>")
    shots = r.get("shots") or []
    if shots and standalone:
        out.append(f'<p class="muted small">{len(shots)} pictures of the steps are in the full report (index.html).</p>')
    elif shots:
        out.append(f"<h3>Pictures ({len(shots)})</h3><div class=\"gallery\">" + "".join(
            _figure(f"shots/{r['name']}/{s['file']}", f"{s.get('who')}, {s.get('device')}: {s.get('name')}")
            for s in shots) + "</div>")
    stripe = r.get("stripe") or []
    if stripe:
        out.append("<h3>What Stripe sent</h3>" + _items(f"{d.get('type')} → the site answered {d.get('status')}: "
                                                         f"{d.get('outcome')}" for d in stripe))
    out.append("</div></details>")
    return "".join(out)


def write(report_dir: Path) -> Path:
    """index.html (pictures beside it) and summary.html (one file); returns index.html's path."""
    out = report_dir / "index.html"
    out.write_text(_page(report_dir, standalone=False))
    (report_dir / "summary.html").write_text(_page(report_dir, standalone=True))
    return out


def _inline(path: Path) -> str:
    kind = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg"}.get(path.suffix, "application/octet-stream")
    return f"data:{kind};base64," + base64.b64encode(path.read_bytes()).decode()


def _page(report_dir: Path, *, standalone: bool) -> str:
    stories = _load(report_dir / "stories.json", [])
    ledger = _load(report_dir / "ledger.json", {})
    run = _load(report_dir / "run.json", {})
    looks = _load(report_dir / "look" / "index.json", [])

    failed = [s for s in stories if s.get("outcome") == "failed"]
    emails = sum(len(s.get("emails") or []) for s in stories)
    pictures = sum(len(s.get("shots") or []) for s in stories)
    worth: dict[str, list[str]] = defaultdict(list)
    for s in stories:
        for n in s.get("notes") or []:
            worth[n].append(s["name"])
    known = [n for n in worth if is_known(n)]
    worth = {n: w for n, w in worth.items() if n not in known}

    html = [('<!doctype html><html lang="en"><head><meta charset="utf-8">'
             '<meta name="viewport" content="width=device-width,initial-scale=1"><title>End-to-End Run</title>'
             f"<style>{CSS}</style></head><body><main>")]
    minutes = f" · {round(run['seconds'] / 60, 1)} minutes" if run.get("seconds") else ""
    html.append(f'<h1>End-to-End Run</h1><p class="muted">{_e(run.get("finished", ""))}{_e(minutes)}'
                f'{" · the whole suite" if run.get("whole_run") else " · part of the suite"}</p>')
    problems = sum(len(s.get("problems") or []) for s in failed)
    if not stories:
        html.append('<div class="verdict bad">No stories ran.</div>')
    elif failed:
        html.append(f'<div class="verdict bad"><b>{len(failed)} of {len(stories)} stories found something to fix</b> '
                    f"({problems} problem{'s' if problems != 1 else ''}), listed below.</div>")
    else:
        everyone = f"All {len(stories)} stories passed." if len(stories) > 1 else "The story passed."
        html.append(f'<div class="verdict ok"><b>{everyone}</b> Every check in them held.</div>')
    html.append('<div class="stats">' + _stat(len(stories) - len(failed), "stories passed")
                + _stat(len(failed), "stories failed") + _stat(emails, "emails checked")
                + _stat(pictures, "pictures taken") + _stat(len(looks), "page pictures compared")
                + _stat(len(worth), "things worth a look") + "</div>")
    html.append('<nav class="toc"><a href="#fix">Needs fixing</a><a href="#worth">Worth a look</a>'
                '<a href="#known">Known problems</a><a href="#coverage">Coverage</a><a href="#stories">Stories</a>'
                '<a href="#looks">How each page looks</a></nav>')

    html.append('<h2 id="fix">Needs fixing</h2>')
    if failed:
        for s in failed:
            html.append(f'<h3><a href="#{_e(s["name"])}">{_e(_title(s["name"]))}</a></h3>'
                        + "".join(f"<pre>{_e(p)}</pre>" for p in s.get("problems") or []))
    else:
        html.append("<p>Nothing.</p>")
    html.append('<h2 id="worth">Worth a look</h2><p class="muted">Things that work as built but deserve a second '
                "look. They don't fail the run.</p>")
    html.append(_items(f"{n}  ({', '.join(_title(x) for x in sorted(set(w)))})" for n, w in worth.items())
                or "<p>Nothing.</p>")
    html.append('<h2 id="known">Known problems</h2><p class="muted">Problems already reported and not fixed yet: the '
                "run notes them instead of failing (e2e/known.py, and golden/axe.json for accessibility), and says "
                "when one stops showing up.</p>")
    html.append(_items(known) or "<p>None seen.</p>")
    if run.get("known_unseen"):
        html.append("<p>Listed as known but not met anywhere in this run — fixed, perhaps; if so, take them out of "
                    "e2e/known.py:</p>" + _items(run["known_unseen"]))

    html.append('<h2 id="coverage">Coverage</h2><p class="muted">What the site has, read from its own code, and how '
                "much of it this run exercised.</p>")
    for what, done, total, how in _coverage(ledger):
        share = round(100 * done / total) if total else 100
        html.append(f'<div class="stat" style="margin:8px 0"><b>{done} of {total}</b><span>{_e(what)}: {_e(how)}'
                    f'</span><div class="bar"><i style="width:{share}%"></i></div></div>')
    cov = run.get("coverage") or {}
    if cov.get("gaps"):
        html.append(f"<h3>Never exercised ({len(cov['gaps'])})</h3>" + _items(cov["gaps"]))
    elif run.get("whole_run") and cov:
        html.append("<p>Everything the site has was exercised, or is excused with its reason in "
                    "e2e/ledger_exclusions.py.</p>")
    else:
        html.append('<p class="muted">What was never exercised is judged on a run of the whole suite only '
                    "(python3 -m e2e).</p>")

    html.append('<h2 id="stories">Stories</h2>')
    by_module = defaultdict(list)
    for s in stories:
        by_module[s.get("module", "")].append(s)
    titles = dict(PARTS)
    for m in [m for m, _ in PARTS] + sorted(set(by_module) - set(titles)):
        group = by_module.get(m)
        if not group:
            continue
        bad = sum(1 for s in group if s.get("outcome") == "failed")
        html.append(f"<h3>{_e(titles.get(m, m))} <span class=\"muted small\">{len(group)} "
                    f"stor{'ies' if len(group) != 1 else 'y'}{f', {bad} failed' if bad else ''}</span></h3>")
        html.extend(_story(s, standalone) for s in group)

    html.append('<h2 id="looks">How each page looks</h2><p class="muted">Each page as the run saw it, compared with '
                "its approved picture (e2e/golden/look/). A page that changed is a problem until its new look is "
                "approved (E2E_UPDATE=look).</p>")
    if looks:
        for who in sorted({x["who"] for x in looks}):
            html.append(f'<h3>As the {_e(who)}</h3><div class="gallery looks">')
            for x in (x for x in looks if x["who"] == who):
                file = x["file"]
                changed = not str(x.get("result", "")).startswith(("same", "approved", "first"))
                diff = report_dir / "look" / f"diff-{file}"
                src = f"look/diff-{file}" if changed and diff.exists() else f"look/{file}"
                if standalone:
                    picture = report_dir / src
                    if not picture.exists():
                        continue
                    src = _inline(picture)
                html.append(_figure(src, f"{x['page']} — {x['device']}: {x.get('result')}", strong=changed,
                                    link=not standalone))
            html.append("</div>")
    else:
        html.append("<p>The page crawl didn't run.</p>")
    html.append("</main></body></html>")
    return "".join(html)
