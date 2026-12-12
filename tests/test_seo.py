"""Search guarantees for every public page, from Google Search Central guidance (docs/SEO-PLAN.md §1).

Rendering checks need no database; the serving checks use the app client.
"""
from __future__ import annotations

import json
import re
from itertools import combinations
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest

import data
import landing_pages
from app.domain import pricing
from app.domain.catalog import get_catalog
from marketing import page as site, seo

ALLOWED = {k for k, v in data.OPERATIONS["authority"].items() if v}
BANNED = [w.strip().lower() for w in re.search(r"Never: ([^.]+)\.", data.VOICE["tone"]).group(1).split(",")]
MENU = {p["path"]: p for p in landing_pages.MENU_PAGES}                  # Pricing and the FAQ
KNOWN = {"/", "/terms", "/privacy", "/accessibility"} | set(landing_pages.BY_PATH) | set(MENU)
# /stars is served by the app only while Celeste Stars is on, so the app adds it to the sitemap only then, and no
# page links to it: the footer's Stars link gets its address from site.js once the server says the programme is
# on. /pricing.md (the prices as plain text, for AI assistants) is linked from the Pricing page's head, not listed.
LINKABLE = KNOWN | {"/pricing.md"}
ROOT = Path(__file__).resolve().parent.parent


class Doc(HTMLParser):
    """Collects what a crawler reads: head metadata, headings, structured data, links, visible text."""

    def __init__(self, html: str):
        super().__init__()
        self.html = html
        self.title = self.description = self.canonical = None
        self.h1s, self.ld, self.hrefs, self.text = [], [], [], []
        self._stack, self._buf = [], None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self._stack.append(tag)
        if tag == "meta" and a.get("name") == "description":
            self.description = a["content"]
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a["href"]
        elif tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])
        elif tag in ("h1", "title") or (tag == "script" and a.get("type") == "application/ld+json"):
            self._buf = (tag, [])
        if tag in ("meta", "link", "input", "br", "img"):
            self._stack.pop()

    def handle_endtag(self, tag):
        if self._buf and self._buf[0] == tag:
            content = "".join(self._buf[1])
            if tag == "h1":
                self.h1s.append(" ".join(content.split()))
            elif tag == "title" and self.title is None and "head" in self._stack:
                self.title = content
            elif tag == "script":
                self.ld.append(json.loads(content))
            self._buf = None
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, d):
        if self._buf:
            self._buf[1].append(d)
        if not {"head", "script", "style", "select", "svg"} & set(self._stack):
            self.text.append(d)

    @property
    def visible(self) -> str:
        return " ".join(" ".join(self.text).split())


@pytest.fixture(scope="module")
def pages() -> dict[str, tuple[dict | None, Doc]]:
    """Every page build.py writes: path -> (its copy in landing_pages.py, None for the home page; the page)."""
    out = {"/": (None, Doc(site.render()))}
    for p in landing_pages.PAGES:
        out[p["path"]] = (p, Doc(site.render_landing(p)))
    for p in landing_pages.MENU_PAGES:
        out[p["path"]] = (p, Doc(site.render_menu(p)))
    return out


def test_titles_descriptions_are_unique_and_concise(pages):
    titles = [d.title for _, d in pages.values()]
    descs = [d.description for _, d in pages.values()]
    assert len(set(titles)) == len(titles) and len(set(descs)) == len(descs)
    for path, (_, d) in pages.items():
        assert 30 <= len(d.title) <= 70, (path, d.title)
        assert 90 <= len(d.description) <= 170, (path, len(d.description))
        assert d.title.endswith(" | " + data.BRAND["short"])          # brand as a short suffix


def test_one_h1_and_canonical_per_page(pages):
    for path, (_, d) in pages.items():
        assert len(d.h1s) == 1, (path, d.h1s)
        assert d.canonical == seo.SITE + path


def test_primary_phrase_in_title_h1_description_without_stuffing(pages):
    for path, (p, d) in pages.items():
        phrase = p["primary"] if p else "chauffeur service"
        for where in (d.title, d.h1s[0], d.description):
            assert phrase in where.lower(), (path, where)
        text = d.visible.lower()
        density = text.count(phrase) * len(phrase.split()) / len(text.split())
        assert density <= 0.03, (path, phrase, density)              # reads naturally, never a keyword list


def test_structured_data_is_valid_and_truthful(pages):
    for path, (p, d) in pages.items():
        assert len(d.ld) == 1
        graph = {n["@type"]: n for n in d.ld[0]["@graph"]}
        business = graph["LocalBusiness"]
        assert business["address"] == {"@type": "PostalAddress", "addressRegion": "NJ", "addressCountry": "US"}
        assert "aggregateRating" not in business and "review" not in business
        if p is None:
            assert graph["WebSite"]["name"] == data.BRAND["name"]
            assert "FAQPage" not in graph and "Service" not in graph   # the questions and rates have pages
            continue
        crumbs = graph["BreadcrumbList"]["itemListElement"]
        assert [c["position"] for c in crumbs] == list(range(1, len(crumbs) + 1))
        assert crumbs[0]["item"] == seo.SITE + "/" and crumbs[-1]["item"] == d.canonical
        if path in MENU:
            faqs = data.FAQS if p is landing_pages.FAQ else []
            assert [q["name"] for q in graph.get("FAQPage", {}).get("mainEntity", [])] == [seo.fill(q) for q, _ in faqs]
            assert ("Service" in graph) == (p is landing_pages.PRICING and data.PRICING["approved"]), path
            continue
        faq = graph["FAQPage"]["mainEntity"]
        assert [q["name"] for q in faq] == [seo.fill(q) for q, _ in p["faqs"]]
        if not data.PRICING["approved"]:
            assert "offers" not in graph["Service"]                 # no machine-readable prices until approved


def test_every_advertised_journey_can_be_sold_online():
    """A landing page never promises a route the authority rules turn into a request."""
    cat = get_catalog()
    pairs = list(data.POPULAR_JOURNEYS)
    for p in landing_pages.PAGES:
        pairs += p["routes"] + [sample for *_, sample in p.get("airports", [])]
        copy = json.dumps([p["lede"], p["points"], p["sections"], p["steps"], p["faqs"]])
        pairs += re.findall(r"\{([a-z-]+)>([a-z-]+)\}", copy)
    for a, b in pairs:
        assert pricing.route_class(cat, a, b) in ALLOWED, (a, b)


def test_a_struck_through_price_always_says_why(pages):
    """While the introductory offer runs, every page showing a regular price struck through says what the offer is,
    and a page whose prices carry none doesn't mention it (the offer never takes a journey below its cost floor, so
    many have none). The line once followed one journey, Manhattan to JFK, and vanished when that journey lost its
    offer to the floor, leaving struck prices unexplained on the Pricing page; the airports page never had it."""
    shown = 0
    for path, (_, doc) in pages.items():
        struck, noted = doc.html.count("data-regular"), doc.html.count("data-offer-note")
        assert (struck > 0, noted) == (noted == 1, noted), (path, struck, noted)
        shown += struck
    assert shown, "the introductory offer runs (data.PRICING), so some page shows it"


def test_copy_has_no_unfilled_tokens_or_banned_words(pages):
    for path, (_, d) in pages.items():
        text = d.visible.replace(data.BRAND["name"], "")              # the registered name is the one exception
        assert not re.search(r"\{[a-z_>-]+\}", text), path
        for w in BANNED:
            assert not re.search(rf"\b{re.escape(w)}\b", text, re.I), (path, w)



def test_a_capital_follows_every_ampersand(pages):
    """House style: "Airports & Private Aviation", never "Airports & private aviation". Checked in every page's words
    and attributes (the pickup list's group labels among them), the booking script's own words and the app's pages."""
    lower = re.compile(r"(?<!&)&(?:amp;)?\s+[a-z]")
    for path, (_, d) in pages.items():
        html = re.sub(r"<style\b.*?</style>", " ", d.html, flags=re.S)
        m = lower.search(html)
        assert m is None, (path, html[m.start() - 40:m.end() + 20])
    words = re.findall(r"'([^'\n]*)'", (ROOT / "static" / "site.js").read_text())
    assert [w for w in words if lower.search(w)] == []
    for f in (ROOT / "app" / "templates").rglob("*.html"):
        assert lower.search(re.sub(r"<script\b.*?</script>", " ", f.read_text(), flags=re.S)) is None, f.name

# Headline style: every word capitalised but the short articles, conjunctions and prepositions inside a headline
# (three letters or fewer); the first and last words, and the first after a full stop, colon, question mark or dash,
# always; both halves of a hyphenated compound. A short word may still be capitalised (a phrasal verb's particle).
MINOR = {"a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "as", "at", "by", "in", "of", "off", "on",
         "per", "to", "up", "via", "vs", "if", "en"}


def title_cased(text: str) -> bool:
    words = text.split()
    start = True
    for n, word in enumerate(words):
        parts = re.split(r"[-/]", word.lstrip("“\"‘'([").rstrip(".,:;!?”\"’')]…"))
        for i, part in enumerate(parts):
            if not part[:1].isalpha():
                continue
            edge = (start and i == 0) or (n == len(words) - 1 and i == len(parts) - 1)
            if part.lower() in MINOR and not edge:
                continue
            if not part[0].isupper() and not any(c.isupper() for c in part[1:]):     # LaGuardia, JFK as written
                return False
        start = word.endswith((".", ":", "?", "!", "—", "–", "·"))
    return True


def test_every_headline_is_in_title_case(pages):
    """House style: headlines and sub-headlines are capitalised: "A Private Lounge That Happens to Move.", never
    "A private lounge that happens to move.". Checked in every heading on every page, the footer's group titles and
    the cabin's slide titles, the booking sheet's titles in its script, the app's pages (trip, sharing, legal,
    owner) and the trip statuses their headings show. Questions, buttons and links keep sentence case."""
    from app.domain.status import LABELS
    from app.web.site import LEGAL

    found = []
    for path, (_, d) in pages.items():
        html = re.sub(r"<(script|style)\b.*?</\1>", " ", d.html, flags=re.S)
        for m in re.finditer(r"<(h[1-6])\b[^>]*>(.*?)</\1>|<p class=\"foot-h\">(.*?)</p>|data-title=\"([^\"]*)\"", html, re.S):
            inner = m.group(2) or m.group(3) or m.group(4) or ""
            found.append((path, " ".join(unescape(re.sub(r"<[^>]+>", " ", inner)).split())))
    js = (ROOT / "static" / "site.js").read_text()
    titles = re.search(r"var TITLES = \{([^}]*)\}", js).group(1)
    done = re.search(r"\$\('#done-h'\)\.textContent = ([^;]*);", js).group(1)
    found += [("site.js", t) for t in re.findall(r"'([^']+)'", titles + done)]
    for f in (ROOT / "app" / "templates").rglob("*.html"):
        found += [(f.name, t.strip()) for t in re.findall(r"<h[1-6][^>]*>([^<{]+)</h[1-6]>", f.read_text())]
    found += [("LEGAL", t) for t in LEGAL.values()] + [("LABELS", t) for t in LABELS.values()]
    for f in (ROOT / "app" / "web").glob("*.py"):
        found += [(f.name, t) for t in re.findall(r'"error\.html", \{"message": "([^"]+)"\}', f.read_text())]
    assert len(found) > 100
    assert [(where, t) for where, t in found if t and not title_cased(t)] == []


def test_every_page_is_linked_and_every_link_resolves(pages):
    linked_from_elsewhere = set()
    for path, (_, d) in pages.items():
        for href in d.hrefs:
            if href.startswith("/") and not href.startswith(("/static/", "/api/")):
                target = href.split("#")[0] or "/"
                assert target in LINKABLE, (path, href)
                if target != path:
                    linked_from_elsewhere.add(target)
    assert set(landing_pages.BY_PATH) | set(MENU) <= linked_from_elsewhere
    assert "/airport-transfers" in pages["/"][1].hrefs                 # home links into the hierarchy


def test_sitemap_dates_follow_content_not_build_day(tmp_path, monkeypatch):
    monkeypatch.setattr(seo, "LASTMOD_FILE", tmp_path / "lastmod.json")
    first = seo.update_lastmod({"/": "<main>a</main>", "/x": "<main>b</main>"}, today="2026-11-01")
    again = seo.update_lastmod({"/": "<main>a</main>?v=20261121", "/x": "<main>b2</main>"}, today="2026-11-21")
    assert first == {"/": "2026-11-01", "/x": "2026-11-01"}
    assert again == {"/": "2026-11-01", "/x": "2026-11-21"}            # only the changed page moves
    xml = seo.sitemap_xml(again)
    assert "changefreq" not in xml and "priority" not in xml           # ignored by Google


def test_landing_pages_are_served_and_staging_is_noindex(client):
    for path in ["/", *landing_pages.BY_PATH, *MENU]:
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html"), path
        assert f'<link rel="canonical" href="{seo.SITE}{path}">' in r.text
        assert r.headers["x-robots-tag"] == "noindex, nofollow"         # testserver is not the branded host
    assert client.head("/airport-transfers/newark").status_code == 200
    assert client.get("/sitemap.xml").text.count("<url>") == len(KNOWN)


def test_no_page_links_to_an_address_that_answers_an_error(client):
    """What a site audit's crawler checks: every link on every public page leads somewhere that answers. /stars
    answers 404 while Celeste Stars is off, so no page may carry its address (site.js adds it once it's on)."""
    status = {}
    for path in ["/", *landing_pages.BY_PATH, *MENU, "/terms", "/privacy", "/accessibility"]:
        page = client.get(path)
        assert page.status_code == 200, path
        for href in Doc(page.text).hrefs:
            if href.startswith("/") and not href.startswith("//"):
                target = href.split("#")[0].split("?")[0] or "/"
                if target not in status:
                    status[target] = client.get(target).status_code
                assert status[target] < 400, (path, href, status[target])
    assert "/stars" not in status and client.get("/stars").status_code == 404


def test_robots_keeps_every_crawler_it_names_out_of_private_pages():
    """A crawler follows only the group that names it, so the AI assistants' group must close the private paths
    too (a shared trip link posted somewhere public would otherwise be theirs to read)."""
    from urllib.robotparser import RobotFileParser
    rules = RobotFileParser()
    rules.parse(seo.robots_txt().splitlines())
    for agent in ("*", "Googlebot", *seo.AI_CRAWLERS):
        for path in ("/admin", "/admin/stars", "/api/bookings", "/trip/abc", "/s/abc"):
            assert not rules.can_fetch(agent, seo.SITE + path), (agent, path)
        for path in ("/", "/pricing", "/pricing.md", "/airport-transfers/newark"):
            assert rules.can_fetch(agent, seo.SITE + path), (agent, path)
    assert (ROOT / "robots.txt").read_text() == seo.robots_txt()          # the built file is current


def test_sitemap_lists_the_stars_page_only_while_the_programme_is_on(client):
    from app.db import tx
    from app.services import rewards
    xml = client.get("/sitemap.xml").text
    assert "/stars<" not in xml and "/pricing.md" not in xml               # off: /stars answers 404
    with tx() as conn:
        rewards.set_switch(conn, rewards.STARS_ON, True)
    xml = client.get("/sitemap.xml").text
    assert f"<loc>{seo.SITE}/stars</loc>" in xml and xml.count("<url>") == len(KNOWN) + 1
    assert client.get("/stars").status_code == 200
    pricing = client.get("/pricing").text
    assert f'<link rel="alternate" type="text/markdown" href="{seo.SITE}/pricing.md">' in pricing


def test_only_public_marketing_pages_are_indexable_on_the_branded_host(client):
    """On the live domain, search engines may index the public pages and nothing else; every address the sitemap
    gives them is one of those, with Celeste Stars off and on (a listed page that says noindex is an error in
    Search Console), and the Stars page names the live domain as its own."""
    from app.db import tx
    from app.services import rewards
    domain = "celesteluxurylimo.com"
    assert seo.SITE == f"https://{domain}"

    def told(path):                          # status, and the robots header a search engine gets there
        response = client.get(path, headers={"Host": domain})
        return response.status_code, response.headers.get("x-robots-tag")

    for path in ("/", "/nyc-chauffeur-service", "/sitemap.xml", "/robots.txt", "/pricing.md"):
        assert told(path) == (200, None), path
    for path in ("/api/config", "/admin/login", "/not-a-real-page", "/stars/me", "/trip/abc", "/stars"):
        assert told(path)[1] == "noindex, nofollow", path              # /stars: 404 while the programme is off
    for on in (False, True):
        with tx() as conn:
            rewards.set_switch(conn, rewards.STARS_ON, on)
        locs = re.findall(r"<loc>([^<]+)</loc>", client.get("/sitemap.xml").text)
        assert locs and all(url.startswith(f"{seo.SITE}/") for url in locs)
        for url in locs:
            assert told(url.removeprefix(seo.SITE)) == (200, None), (on, url)
    assert f'<link rel="canonical" href="{seo.SITE}/stars">' in client.get("/stars").text
    # the plain-text price list is the pricing page's twin: it names that page as the one to show in results
    assert client.get("/pricing.md").headers["link"] == f'<{seo.SITE}/pricing>; rel="canonical"'


def test_logo_on_every_page_without_web_fonts(pages):
    """The logo is inline outlined SVG on every marketing page (no image or font request): the compact lockup
    in the header, playing as the page loads, and the full lockup in the footer, playing as it comes into view."""
    for path, (_, d) in pages.items():
        html = d.html
        assert html.count('<svg class="wm brand-intro"') == 1, path
        assert html.count('<svg class="lockup brand-reveal"') == 1, path
        assert "/static/brand/" not in html, path
        assert '<meta name="theme-color" content="#FFFFFF">' in html
        assert 'href="/static/favicon.svg"' in html
        assert f'aria-label="{data.BRAND["name"]} home"' in html
        assert "fonts.googleapis.com" not in html
        ids = re.findall(r'\sid="([^"]+)"', html)
        assert len(ids) == len(set(ids)), (path, sorted({i for i in ids if ids.count(i) > 1}))


def test_reserve_and_contact_open_over_the_page(pages):
    """The first screen is the photographs: the reservation card and Contact us open as panels over the page,
    from the header (on phones, a row of two beneath the logo) and every link to #reserve or #contact
    (static/site.js). The card is the same everywhere, with a landing page's journey preselected."""
    for path, (p, d) in pages.items():
        html = d.html
        flow = html.split("<dialog", 1)[0]
        assert 'id="quote-form"' not in flow and 'class="booking"' not in flow, path
        reserve = re.findall(r'<dialog class="panel panel-wide" id="reserve-sheet".*?</dialog>', html, re.S)
        contact = re.findall(r'<dialog class="panel panel-contact" id="contact-sheet".*?</dialog>', html, re.S)
        assert len(reserve) == 1 and len(contact) == 1, path
        assert 'id="quote-form"' in reserve[0] and 'id="arrange"' in reserve[0], path    # arranged journeys too
        b = data.BRAND
        assert f'href="tel:{b["phone_raw"]}"' in contact[0] and f'href="mailto:{b["email"]}"' in contact[0]
        header = re.search(r'<header class="nav".*?</header>', html, re.S).group(0)
        assert header.count('href="#reserve"') == 2 and header.count('href="#contact"') == 2, path
        footer = re.search(r"<footer.*?</footer>", html, re.S).group(0)
        assert b["phone_display"] in footer and b["email"] in footer and "Essex" not in footer, path
        assert "less ordinary" not in html and "#bespoke" not in html, path
        for select, code in zip(("q-from", "q-to"), (p or {}).get("preset", ("", ""))):
            options = re.search(rf'<select id="{select}".*?</select>', reserve[0], re.S).group(0)
            assert (f'<option value="{code}" selected>' in options) if code else (" selected>" not in options), path


def test_pricing_and_faq_are_pages_of_their_own(pages):
    """The menu opens Pricing and the FAQ as pages (/pricing, /faq), from every page: the home page no longer
    repeats them. Pricing shows the hourly rate and every popular journey, with payment and cancellation; the FAQ
    every question. A landing page keeps its own route prices and questions; its menu opens the pages too."""
    for path, (p, d) in pages.items():
        header = re.search(r'<header class="nav".*?</header>', d.html, re.S).group(0)
        footer = re.search(r"<footer.*?</footer>", d.html, re.S).group(0)
        for part in (header, footer):
            assert 'href="/pricing"' in part and 'href="/faq"' in part, path
            assert "#pricing" not in part and "#faq" not in part, path
        current = re.findall(r'<a href="([^"]+)" aria-current="page">', header)
        assert current == ([path] if path in MENU or path == "/airport-transfers" else []), (path, current)
    home = pages["/"][1].html
    for gone in ('id="pricing"', 'id="faq"', 'class="faq"', 'class="hourly-card"', 'class="journeys"'):
        assert gone not in home, gone
    pricing = pages["/pricing"][1]
    assert pricing.h1s == ["Know Your Fare Before You Book."]
    assert pricing.html.count('class="hourly-card"') == 1 and 'id="secure"' in pricing.html
    assert pricing.html.count('class="jr"') == len(data.POPULAR_JOURNEYS)
    faq = pages["/faq"][1]
    assert faq.h1s == ["Before You Reserve."]
    assert re.findall(r"<summary>(.*?)</summary>", faq.html) == [escape(seo.fill(q)) for q, _ in data.FAQS]
    for p in landing_pages.PAGES:
        assert 'class="faq"' in pages[p["path"]][1].html, p["path"]       # route questions stay on their page


def test_the_faq_answers_each_question_once():
    """The FAQ holds what a guest actually asks, each fact in one answer: no two questions alike, and no two
    answers sharing a run of five words (the sign of a fact told twice)."""
    def runs(text: str) -> set[str]:
        w = re.findall(r"[a-z0-9']+", seo.fill(text).lower())
        return {" ".join(w[i:i + 5]) for i in range(len(w) - 4)}
    questions = [q.lower() for q, _ in data.FAQS]
    assert len(set(questions)) == len(questions)
    for (q1, a1), (q2, a2) in combinations(data.FAQS, 2):
        assert not runs(a1) & runs(a2), (q1, q2, sorted(runs(a1) & runs(a2)))
