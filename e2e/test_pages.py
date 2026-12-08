"""Every page, opened the way people open it: as a rider on a desktop and on a phone, and as the owner.

On each page the crawl
  * follows the links to the site's other pages (browser.py checks that every link opens, and that a link to
    a part of a page finds it), and compares what it reached with the sitemap;
  * checks the addresses a page gives search engines and AI readers in its head (its canonical address, and an
    alternate version such as the plain-text price list): each is on the site's public address and opens, as
    the type it says;
  * presses every control that changes nothing for real — tabs, questions, the photo carousel, menus, dialogs,
    links within the page — and checks that each does something you can see and breaks nothing. A control
    that would send something to the site (a booking, a cancellation, an owner's action) is stopped before
    it goes and left to the stories, which press it for real;
  * checks that nothing spills sideways, every picture and font loads, and the page has a title, a language
    and one main heading;
  * runs the accessibility checks of axe-core (WCAG 2.2 A and AA, and axe's best practices). Problems already
    known are kept in golden/axe.json and listed in the report; a new one fails the run;
  * compares how the page looks with its approved picture in golden/look/ (small pictures: they catch a
    broken or shifted layout, not a changed word — the stories check the words).

E2E_UPDATE=look,axe approves the current pictures and accessibility results (after looking at the report).
"""
from __future__ import annotations

import io
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import httpx
from PIL import Image, ImageChops

from app.config import get_settings
from app.web import deps
from app.web.site import PUBLIC_SITE
from e2e.browser import CONTROLS
from e2e.cast import ADMIN_PASSWORD, JORDAN, PRIYA, SAM
from e2e.ledger import page_key

GOLDEN = Path(__file__).resolve().parent / "golden"
AXE_FILE = GOLDEN / "axe.json"
LOOK_DIR = GOLDEN / "look"
UPDATE = set(filter(None, os.environ.get("E2E_UPDATE", "").split(",")))
AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa", "best-practice"]
# Addresses that aren't pages to crawl: the API, files, and links that act when opened (pressed by stories).
NOT_A_PAGE = re.compile(r"^/(api|static)/|^/admin/logout|/trip/[^/]+/pay$|/exports/|"
                        r"\.(ics|csv|xml|txt|md|json|webmanifest|png|jpe?g|webp|svg|ico|pdf)$")
LOOK_WIDTH = {"desktop": 480, "phone": 260}       # the approved pictures are kept small
LOOK_TOLERANCE = 0.01                             # share of pixels that may differ (anti-aliasing, photos)
MAX_PRESSES_PER_PAGE = 90

# Runs in every page of the crawl, after browser.py's PRESS_JS (which names each control).
CRAWL_JS = r"""
(() => {
  const SEL = %r;
  // Content inside a closed <details> keeps its size in Chromium but isn't drawn: checkVisibility() knows.
  const shown = el => { const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && !el.closest('[hidden],[inert]')
      && (!el.checkVisibility || el.checkVisibility({visibilityProperty: true})); };
  // A control kept off screen until it has keyboard focus (the "Skip to content" link): pressed from the keyboard.
  const offscreen = el => { const r = el.getBoundingClientRect();
    return r.right <= 0 || r.bottom <= 0 || r.left >= document.documentElement.scrollWidth || (r.width <= 1 && r.height <= 1); };
  const path = n => { const p = [];
    for (let e = n && n.nodeType === 1 ? n : n && n.parentElement; e && e !== document.documentElement; e = e.parentElement) {
      let i = 0, s = e; while ((s = s.previousElementSibling)) i++; p.push(e.tagName + i); }
    return p.reverse().join('/'); };
  const describe = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (el.classList.length ? '.' + [...el.classList].slice(0, 2).join('.') : '');
  window.__e2eCrawl = {
    controls() {
      const out = [];
      for (const el of document.querySelectorAll(SEL)) {
        if (!shown(el) || !window.__e2eKey) continue;
        const kind = window.__e2eKind(el);
        let safe = false, why = '';
        if (el.disabled || el.getAttribute('aria-disabled') === 'true') why = 'switched off on this page';
        else if (kind === 'tab' || kind === 'disclosure') safe = true;
        else if (kind === 'button') {
          const form = el.form || el.closest('form');
          if (form && (el.type || 'submit') === 'submit') why = 'sends a form (pressed by the stories)';
          else safe = true;
        } else if (kind === 'link') {
          const h = el.getAttribute('href') || '', u = new URL(el.href, location.href);
          if (!el.target && (h.startsWith('#') || (u.origin === location.origin && u.pathname === location.pathname
                                                   && u.search === location.search && u.hash))) safe = true;
          else why = 'opens a page (checked by the link checker)';
        } else why = 'a choice in a form (made by the stories)';
        out.push({key: window.__e2eKey(el), label: window.__e2eLabel(el), kind, safe, why, keyboard: offscreen(el),
                  where: window.__e2eWhere(el)});
      }
      return out;
    },
    mark(key) {
      document.querySelectorAll('[data-e2e-press]').forEach(e => e.removeAttribute('data-e2e-press'));
      for (const el of document.querySelectorAll(SEL))
        if (shown(el) && window.__e2eKey(el) === key) { el.setAttribute('data-e2e-press', ''); return true; }
      return false;
    },
    watch() {
      window.__e2eMut = [];
      if (window.__e2eObs) window.__e2eObs.disconnect();
      window.__e2eObs = new MutationObserver(ms => { for (const m of ms)
        if (m.attributeName !== 'data-e2e-press') window.__e2eMut.push(path(m.target)); });
      window.__e2eObs.observe(document.documentElement, {attributes: true, childList: true, subtree: true,
                                                         characterData: true});
    },
    taken() { const m = [...new Set(window.__e2eMut || [])]; window.__e2eMut = []; return m; },
    onScreen() {
      const el = document.querySelector('[data-e2e-press]'); if (!el) return false;
      const r = el.getBoundingClientRect();
      return r.width > 1 && r.height > 1 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight;
    },
    where() {
      return {url: location.href, scroll: [Math.round(scrollX), Math.round(scrollY)],
              dialogs: document.querySelectorAll('dialog[open],[aria-modal=true]:not([hidden])').length};
    },
    layout() {
      const W = document.documentElement.clientWidth, sw = document.documentElement.scrollWidth;
      const wide = [];
      if (sw > W + 1) {
        const clipped = el => { for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
          const o = getComputedStyle(a).overflowX; if (o !== 'visible') return true; } return false; };
        for (const el of document.querySelectorAll('body *')) {
          const r = el.getBoundingClientRect();
          if (r.right > W + 1 && r.width > 0 && getComputedStyle(el).position !== 'fixed' && !clipped(el)
              && !wide.some(w => w.el.contains(el))) wide.push({el, right: Math.round(r.right)});
        }
      }
      return {
        width: W, scrollWidth: sw, wide: wide.slice(0, 4).map(w => describe(w.el) + ' reaches ' + w.right + 'px'),
        brokenImages: [...document.images].filter(i => i.complete && i.naturalWidth === 0 && i.getAttribute('src'))
          .map(i => i.getAttribute('src')),
        brokenFonts: [...document.fonts].filter(f => f.status === 'error').map(f => f.family + ' ' + f.weight),
        h1: document.querySelectorAll('h1').length, title: document.title.trim(),
        lang: document.documentElement.getAttribute('lang') || '',
        description: (document.querySelector('meta[name=description]') || {}).content || ''};
    },
    mask(words) {   // a booking's number and private links differ on every run: the picture shows a stand-in
      const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n; (n = walk.nextNode());) for (const w of words) if (n.nodeValue.includes(w))
        n.nodeValue = n.nodeValue.split(w).join('•'.repeat(Math.min(w.length, 8)));
      for (const i of document.querySelectorAll('input,textarea')) for (const w of words)
        if (i.value.includes(w)) i.value = i.value.split(w).join('•'.repeat(Math.min(w.length, 8)));
    },
  };
})();
""" % CONTROLS


def first_line(e: Exception) -> str:
    return str(e).strip().splitlines()[0][:160]


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "home"


# ====================================================================== the world the pages show
def _world(stage) -> dict:
    """Something on every page: trips in each state a rider can see them in — one under way, the car on its map —
    shared links (one before the day, one following the car, one that has ended), Celeste Stars switched on with a
    rider who has some, an enquiry and a calendar block for the owner."""
    rider = httpx.Client(base_url=stage.base, timeout=30)
    owner = httpx.Client(base_url=stage.base, timeout=30, follow_redirects=False, headers={"Origin": stage.base})
    assert owner.post("/admin/login", data={"password": ADMIN_PASSWORD}).status_code == 303

    def admin(path: str, **data) -> None:
        deps.limiter.reset()
        r = owner.post(path, data=data)
        if r.headers.get("location", "").endswith("/admin/login"):     # the clock moved past the owner's session
            assert owner.post("/admin/login", data={"password": ADMIN_PASSWORD}).status_code == 303
            r = owner.post(path, data=data)
        where = r.headers.get("location", "")
        assert r.status_code == 303 and "msg=" in where and "err=" not in where, \
            f"{path}: {r.status_code} {where} {r.text[:200]}"

    def book(person, local: str, origin: str = "bergen", destination: str = "jfk") -> dict:
        deps.limiter.reset()
        q = rider.post("/api/quotes", json={"origin": origin, "destination": destination, "pickup_local": local,
                                            "passengers": 2, "large_bags": 1}).json()
        assert q.get("bookable"), f"{local}: {q}"
        b = rider.post("/api/bookings", json={
            "quote_id": q["quote_id"], "accept_policy_version": q["policy"]["version"],
            "contact": {"name": person.name, "email": person.email, "phone": person.phone},
            "trip": {"pickup_address": "1 Crawl Way, Teaneck, NJ", "dropoff_address": "Terminal 4"}})
        assert b.status_code == 201, b.text
        return b.json()

    def pay(b: dict) -> None:
        stage.stripe.pay(stage.stripe.session_for({"id": b["booking_id"], "ref": b["ref"]}).id)
        stage.tick()

    for key in ("stars", "stars_spend", "referrals"):
        admin("/admin/stars/switch", key=key, on="on")
    # A finished trip first: the clock runs to its pickup and the chauffeur's buttons are pressed in turn.
    done = book(SAM, "2026-11-21T08:00")
    pay(done)
    stage.at("2026-11-21T07:40")
    for target in ("en_route", "arrived", "in_vehicle", "completed"):
        admin(f"/admin/bookings/{done['booking_id']}/advance", target=target)
    stage.at("2026-11-21T09:30")
    def share(b: dict) -> str:
        deps.limiter.reset()
        r = rider.post(f"/api/trips/{b['trip_token']}/share", json={"hours": 4})
        assert r.status_code == 200, f"sharing {b['ref']}: {r.status_code} {r.text[:200]}"
        return urlparse(r.json()["share_url"]).path

    paid = book(JORDAN, "2026-11-25T06:30")
    pay(paid)
    shared = share(paid)
    cancelled = book(PRIYA, "2026-11-27T09:00")
    pay(cancelled)
    ended = share(cancelled)                              # its link ends with the trip
    assert rider.post(f"/api/trips/{cancelled['trip_token']}/cancel", json={}).status_code == 200
    # A trip under way: the chauffeur has set off and the car's tracker has reported where it is.
    live = book(SAM, "2026-11-21T19:30", origin="manhattan", destination="lga")
    pay(live)
    following = share(live)
    admin(f"/admin/bookings/{live['booking_id']}/advance", target="en_route")
    s = get_settings()
    deps.limiter.reset()
    r = httpx.post(stage.base + "/api/tracking/traccar", timeout=30,
                   headers={"Authorization": f"Bearer {s.traccar_forward_token}"},
                   json={"device": {"uniqueId": s.tracker_vehicle_id},
                         "position": {"latitude": 40.7580, "longitude": -73.9855, "valid": True, "accuracy": 8,
                                      "speed": 12, "course": 90, "fixTime": stage.clock.now().isoformat()}})
    assert r.json().get("outcome") == "stored", f"the car's report wasn't kept: {r.text[:200]}"
    unpaid = book(JORDAN, "2026-11-28T10:00")             # straight to payment, not paid yet
    admin("/admin/instant", enabled="off")
    asked = book(SAM, "2026-11-29T11:00")                 # a request waiting for the owner
    approved = book(PRIYA, "2026-11-30T12:00")
    admin(f"/admin/bookings/{approved['booking_id']}/approve")
    admin("/admin/instant", enabled="on")
    rider.post("/api/inquiries", json={"kind": "custom_quote", "email": JORDAN.email, "message": "Cape May on the 30th"})
    admin("/admin/blocks", starts="2026-12-01T09:00", ends="2026-12-01T12:00", note="Service")
    deps.limiter.reset()
    rider.post("/api/stars/link", json={"email": SAM.email})
    stage.tick()
    stars_link = next((u for m in reversed(stage.mailbox.messages) if m.kind == "stars_link" for u in m.links
                       if "/stars/me" in u), None)
    customer = stage.one("SELECT id FROM customers WHERE email = %s", SAM.email)
    rider.close()
    owner.close()
    trips = {"a finished trip": done, "a paid trip": paid, "a cancelled trip": cancelled,
             "a trip waiting for payment": unpaid, "a request waiting for the owner": asked,
             "an approved request waiting for payment": approved, "a trip under way": live}
    pages = {f"trip page: {k}": f"/trip/{b['trip_token']}" for k, b in trips.items()}
    pages["shared trip page: before the day"] = shared
    pages["shared trip page: the car on the way"] = following
    pages["shared trip page: a link that has ended"] = ended
    if stars_link:
        u = urlparse(stars_link)
        pages["My Stars"] = u.path + ("?" + u.query if u.query else "")
    secrets = [b["ref"] for b in trips.values()] + [b["trip_token"] for b in trips.values()]
    # an ended link's page says so, and answers 404 (not found any more), so nothing treats it as a live page
    opens = {"shared trip page: a link that has ended": 404}
    refused = {"shared trip page: a link that has ended": (404,)}
    return {"pages": pages, "mask": secrets, "customer": str(customer["id"]) if customer else None,
            "opens": opens, "refused": refused}


# ====================================================================== one person's crawl
class Crawl:
    def __init__(self, story, win, who: str, mask: list[str]):
        self.story, self.win, self.page, self.who = story, win, win.page, who
        self.stage, self.device, self.mask = story.stage, win.device, mask
        self.label = f"{who}, {'phone' if win.device != 'desktop' else 'desktop'}"
        win.ctx.add_init_script(CRAWL_JS)
        win.guard = True
        self.problems: list[str] = []
        self.notes: list[str] = []
        self.facts: Counter = Counter()
        self.axe: dict[str, list[str]] = {}
        self.axe_detail: dict[str, dict] = {}
        self.titles: dict[str, str] = {}
        self.links_to: set[str] = set()
        self.pressed_keys: set[str] = set()
        self.acting: set[str] = set()
        self.looks: list[dict] = []
        self.head_checked: set[str] = set()

    # ------------------------------------------------------------------ helpers
    def problem(self, where: str, text: str) -> None:
        self.problems.append(f"[{self.label}] {where}: {text}")

    def open(self, path: str) -> int | None:
        # The crawl opens a page afresh for every control it presses, far faster than a person: the site's limits
        # on asking for prices and times (per minute, per address) start again with each page, as for a visitor.
        deps.limiter.reset()
        resp = self.page.goto(self.stage.base + path, wait_until="load")
        self.page.evaluate("document.fonts.ready.then(() => 1)")
        return resp.status if resp else None

    def all_pictures_loaded(self) -> None:
        self.page.evaluate("() => document.querySelectorAll('img[loading=lazy]').forEach(i => { i.loading = 'eager'; })")
        for _ in range(80):
            if self.page.evaluate("() => [...document.images].every(i => i.complete)"):
                break
            self.page.wait_for_timeout(50)
        self.page.evaluate("() => Promise.all([...document.images].map(i => i.decode().catch(() => null)))")

    # ------------------------------------------------------------------ one page
    def visit(self, name: str, path: str, *, expect: int = 200, look: bool = True, also: tuple = ()) -> list[str]:
        """Everything the crawl checks on one page; returns the site's pages it links to. `also`: statuses the page's
        own requests are refused with by design while it is open (a shared link that has ended, say)."""
        with self.win.expecting(*also) if also else _nothing():
            return self._visit(name, path, expect=expect, look=look)

    def _visit(self, name: str, path: str, *, expect: int, look: bool) -> list[str]:
        with self.win.expecting(expect) if expect != 200 else _nothing():
            status = self.open(path)
        self.facts["pages"] += 1
        if status != expect:
            self.problem(name, f"opened with {status} instead of {expect}")
            return []
        controls = self.win.look()
        for c in controls:
            if c.get("href"):
                self.links_to.add(c["href"])
        self.check_head_links(name)
        self.all_pictures_loaded()
        self.check_layout(name)
        self.page.emulate_media(reduced_motion="reduce")      # every section shown at once, nothing mid-fade
        try:
            self.check_accessibility(name)
            if look:
                self.compare_look(name)
        finally:
            self.page.emulate_media(reduced_motion="no-preference")
        self.press_everything(name, path)
        return [c["href"] for c in controls if c.get("href")]

    def check_head_links(self, name: str) -> None:
        """The canonical and alternate addresses in the page's head name the site's public address (search engines
        index what they name), and each opens here, as the type it says (each address once per crawl)."""
        for link in self.page.eval_on_selector_all(
                "head link[rel=canonical], head link[rel=alternate]",
                "els => els.map(e => ({rel: e.rel, href: e.getAttribute('href') || '', type: e.type}))"):
            u = urlparse(link["href"])
            if f"{u.scheme}://{u.netloc}" != PUBLIC_SITE:
                self.problem(name, f"its {link['rel']} address {link['href']} isn't on {PUBLIC_SITE}")
                continue
            path = (u.path or "/") + (f"?{u.query}" if u.query else "")
            if path in self.head_checked:
                continue
            self.head_checked.add(path)
            r = httpx.get(self.stage.base + path, timeout=30)
            media = r.headers.get("content-type", "").split(";")[0]
            if r.status_code != 200 or (link["type"] and media != link["type"]):
                self.problem(name, f"its {link['rel']} address {path} answers {r.status_code} ({media})")

    def check_layout(self, name: str) -> None:
        lay = self.page.evaluate("__e2eCrawl.layout()")
        if lay["scrollWidth"] > lay["width"] + 1:
            self.problem(name, f"the page is {lay['scrollWidth']}px wide on a {lay['width']}px screen, so it "
                               f"scrolls sideways ({'; '.join(lay['wide']) or 'cause not found'})")
        for src in lay["brokenImages"]:
            self.problem(name, f"a picture doesn't load: {src}")
        for font in lay["brokenFonts"]:
            self.problem(name, f"a font doesn't load: {font}")
        if lay["h1"] > 1:                     # none at all, no title, no language: axe's checks below say so
            self.problem(name, f"has {lay['h1']} main headings (h1) instead of one")
        self.titles[name] = lay["title"]

    def check_accessibility(self, name: str) -> None:
        from axe_playwright_python.sync_playwright import Axe
        res = Axe().run(self.page, options={"runOnly": {"type": "tag", "values": AXE_TAGS}, "xpath": True}).response
        found = []
        for v in res.get("violations", []):
            for node in v["nodes"]:
                # An element is named by where it sits (from the nearest id: //section[@id='how']/ol/li[2]/span),
                # not by axe's CSS selector, which picks the rarest classes on the page at that moment and so
                # changes with whatever else has loaded: the same problem must have the same name on every run.
                where = node.get("xpath") or node["target"]
                target = " ".join(" ".join(t) if isinstance(t, list) else str(t) for t in where)
                key = f"{v['id']}: {target}"
                found.append(key)
                why = next((c.get("message") for part in ("any", "all", "none") for c in node.get(part) or []
                            if c.get("message")), "")
                self.axe_detail[key] = {"rule": v["id"], "impact": v.get("impact"), "help": v["help"],
                                        "html": node.get("html", "")[:160], "why": why[:240]}
        self.axe[name] = sorted(set(found))
        self.facts["accessibility checks"] += 1

    def compare_look(self, name: str) -> None:
        # what differs on every run without being wrong shows a stand-in: a booking's number and private links,
        # the referral codes (made on first need, so looked up now) and the test server's address (a new port
        # each run, shown in referral links)
        codes = [r["referral_code"] for r in self.stage.all(
            "SELECT referral_code FROM customers WHERE referral_code IS NOT NULL")]
        self.page.evaluate("w => __e2eCrawl.mask(w)", self.mask + codes + [self.stage.base])
        png = self.page.screenshot(full_page=True, animations="disabled", caret="hide", scale="css")
        img = Image.open(io.BytesIO(png)).convert("RGB")
        width = LOOK_WIDTH["desktop" if self.device == "desktop" else "phone"]
        img = img.resize((width, max(1, round(img.height * width / img.width))), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=60, method=6)
        fresh = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
        device = "desktop" if self.device == "desktop" else "phone"
        file = f"{slug(self.who)}--{slug(name)}--{device}.webp"
        out = self.story.browsers.report_dir / "look"
        out.mkdir(parents=True, exist_ok=True)
        (out / file).write_bytes(buf.getvalue())
        golden = LOOK_DIR / file
        entry = {"page": name, "who": self.who, "device": device, "file": file, "result": "same as approved"}
        self.looks.append(entry)
        self.facts["pictures compared"] += 1
        if "look" in UPDATE or not golden.exists():
            entry["result"] = "approved now" if golden.exists() else "first picture"
            LOOK_DIR.mkdir(parents=True, exist_ok=True)
            golden.write_bytes(buf.getvalue())
            self.facts["pictures approved now"] += 1
            return
        old = Image.open(golden).convert("RGB")
        if abs(old.height - fresh.height) > max(6, 0.02 * old.height):
            entry["result"] = f"page length changed: {old.height} → {fresh.height}"
            self._side_by_side(old, fresh, out / f"diff-{file}")
            self.problem(name, f"looks different from the approved picture: the page is now "
                               f"{round(fresh.height * 100 / old.height)}% of its approved length (report: look/diff-{file})")
            return
        if fresh.size != old.size:
            fresh = fresh.resize(old.size, Image.LANCZOS)
        diff = ImageChops.difference(old.convert("L"), fresh.convert("L")).point(lambda p: 255 if p > 40 else 0)
        share = diff.histogram()[255] / (old.width * old.height)
        if share > LOOK_TOLERANCE:
            entry["result"] = f"{share:.1%} of the picture differs"
            self._side_by_side(old, fresh, out / f"diff-{file}", diff)
            self.problem(name, f"looks different from the approved picture: {share:.1%} of it changed "
                               f"(report: look/diff-{file})")

    @staticmethod
    def _side_by_side(old: Image.Image, new: Image.Image, path: Path, diff: Image.Image | None = None) -> None:
        h = max(old.height, new.height)
        panels = [old, new] + ([Image.composite(Image.new("RGB", diff.size, (220, 0, 0)), new, diff)] if diff else [])
        sheet = Image.new("RGB", (sum(p.width for p in panels) + 8 * (len(panels) - 1), h), (255, 255, 255))
        x = 0
        for p in panels:
            sheet.paste(p, (x, 0))
            x += p.width + 8
        sheet.save(path, "WEBP", quality=70)

    # ------------------------------------------------------------------ pressing
    def can_tell_a_dead_button(self, path: str) -> None:
        """Before trusting "does something you can see", press a button that does nothing on a busy page
        (photos changing by themselves): the crawl must say it did nothing."""
        self.open(path)
        self.page.evaluate("""() => { const b = document.createElement('button'); b.type = 'button';
          b.id = 'e2e-dead'; b.textContent = 'Does nothing'; b.style.cssText = 'position:fixed;top:4px;left:4px;z-index:99999';
          document.body.appendChild(b); }""")
        for _ in range(3):
            result = self.press("self-check", {"key": "button#e2e-dead", "label": "Does nothing", "kind": "button"})
            assert result and not result["effect"] or (result and result["noisy"]), \
                f"the crawl's change detector called a dead button live on {path}: it can't be trusted"
            if result and not result["effect"]:
                break
        else:
            raise AssertionError(f"{path} never kept still long enough to tell a dead button from a live one")
        self.page.evaluate("() => document.getElementById('e2e-dead').remove()")
        self.stage.ledger.forget_control(path, "button#e2e-dead")

    def press_everything(self, name: str, path: str) -> None:
        controls = self.page.evaluate("__e2eCrawl.controls()")
        for c in controls:
            if not c["safe"]:
                self.facts[f"not pressed: {c['why']}"] += 1
        todo, seen = [], set()
        for c in controls:
            if c["safe"] and c["key"] not in seen:
                seen.add(c["key"])
                if c["key"] in self.pressed_keys:          # the same control on an earlier page: pressed here too,
                    self.facts["pressed again on another page"] += 1   # since a page can wire it differently
                todo.append(c)
        presses = 0
        for c in todo:
            if presses >= MAX_PRESSES_PER_PAGE:
                self.notes.append(f"{name}: stopped after {MAX_PRESSES_PER_PAGE} controls")
                break
            presses += 1
            result = self.press_fresh(name, path, [c])
            if result is None or result.get("acted"):
                continue
            # what pressing it showed (a menu, a dialog, a panel): pressed in that state, one each
            for inner in result["new"][:14]:
                if inner["key"] in seen:
                    continue
                seen.add(inner["key"])
                presses += 1
                self.press_fresh(name, path, [c, inner])
        self.pressed_keys |= seen

    def press_fresh(self, name: str, path: str, chain: list[dict], retry: bool = True) -> dict | None:
        """Open the page afresh, press the chain's controls in turn and judge the last press."""
        self.open(path)
        for c in chain[:-1]:
            if not self.press(name, c, judge=False):
                return None
        result = self.press(name, chain[-1])
        if result and not result.get("acted") and not result["effect"]:
            if result["noisy"] and retry:                    # something on the page moves by itself: once more
                return self.press_fresh(name, path, chain, retry=False)
            way = " → ".join(f"“{c['label'] or c['key']}”" for c in chain)
            self.problem(name, f"pressing {way} ({chain[-1]['kind']}) does nothing you can see")
        return result

    def press(self, name: str, c: dict, judge: bool = True) -> dict | None:
        page, win = self.page, self.win
        if not page.evaluate("k => __e2eCrawl.mark(k)", c["key"]):
            return None                                          # not shown in this state
        target = page.locator("[data-e2e-press]").first
        if not c.get("keyboard"):
            try:
                target.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
        page.evaluate("__e2eCrawl.watch()")
        page.wait_for_timeout(250)
        noise = set(page.evaluate("__e2eCrawl.taken()"))
        before = page.evaluate("__e2eCrawl.where()")
        shown_before = {x["key"] for x in page.evaluate("__e2eCrawl.controls()")}
        n_problems, n_acted, path_before = len(win.problems), len(win.acted), urlparse(page.url).path
        try:
            if c.get("keyboard"):
                target.focus()
                if not page.evaluate("__e2eCrawl.onScreen()"):
                    self.problem(name, f"“{c['label']}” stays out of sight when it has keyboard focus")
                page.keyboard.press("Enter")
            else:
                target.click(timeout=4000)
        except Exception as e:
            self.problem(name, f"“{c['label'] or c['key']}” ({c['kind']}) can't be pressed: {first_line(e)}")
            return None
        self.facts["controls pressed"] += 1
        page.wait_for_timeout(350)
        try:
            after = page.evaluate("__e2eCrawl.where()")
            changed = set(page.evaluate("__e2eCrawl.taken()")) - noise
            now_shown = page.evaluate("__e2eCrawl.controls()")
            win.look()
        except Exception:                                        # it opened another page
            after, changed, now_shown = {"url": page.url}, {"another page"}, []
        acted = win.acted[n_acted:]
        new_problems = win.problems[n_problems:]
        del win.problems[n_problems:]
        if acted:
            # It tried to change something (stopped before it went): the stories press it for real.
            self.stage.ledger.unpress(c.get("where") or path_before, c["key"], self.story.name)
            self.acting.add(f"“{c['label']}” on {name} ({', '.join(sorted(set(acted)))})")
            self.facts["controls that act (left to the stories)"] += 1
            return {"acted": acted}
        for p in new_problems:
            self.problem(name, f"after pressing “{c['label'] or c['key']}”: {p}")
        return {"effect": bool(changed) or after != before, "noisy": bool(noise),
                "new": [x for x in now_shown if x["safe"] and x["key"] not in shown_before]}


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ====================================================================== the test
def _sitemap(stage) -> list[str]:
    xml = httpx.get(stage.base + "/sitemap.xml", timeout=30).text
    locs = [e.text.strip() for e in ElementTree.fromstring(xml).iter() if e.tag.endswith("loc") and e.text]
    return sorted({urlparse(u).path or "/" for u in locs})


def _crawl_site(cr: Crawl, starts: list[tuple[str, str]], allowed,
                extra: list[tuple[str, str, int, tuple]] = ()) -> None:
    """Visit the start pages, then every page they link to (once per kind of page)."""
    queue, done = list(starts), set()
    for name, path, *_ in list(starts) + list(extra):
        done.add(page_key(path.split("?")[0]))
    for name, path, expect, also in extra:
        cr.visit(name, path, expect=expect, also=also)
    while queue:
        name, path = queue.pop(0)
        for href in cr.visit(name, path):
            u = urlparse(href)
            if not href.startswith(cr.stage.base) or NOT_A_PAGE.search(u.path) or not allowed(u.path):
                continue
            key = page_key(u.path)
            if key in done:
                continue
            done.add(key)
            queue.append((u.path, u.path + ("?" + u.query if u.query else "")))


PRIVATE_PATHS = ("/admin", "/api/bookings", "/trip/{token}", "/s/{token}")


def _robots_and_health(stage, public: list[str], notes: list[str]) -> list[str]:
    """robots.txt names the sitemap, keeps search engines out of the private parts and lets them read every page
    the sitemap lists; the health check the host polls answers. Returns problems; adds notes."""
    problems = []
    r = httpx.get(stage.base + "/robots.txt", timeout=30)
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("text/plain"):
        problems.append(f"/robots.txt answers {r.status_code} ({r.headers.get('content-type')})")
    else:
        rules = RobotFileParser()
        rules.parse(r.text.splitlines())
        url = lambda path: stage.base + path.replace("{token}", "x")                    # noqa: E731
        open_ = [p for p in PRIVATE_PATHS if rules.can_fetch("*", url(p))]
        if open_:
            problems.append(f"/robots.txt lets search engines into private pages: {', '.join(open_)}")
        shut = [p for p in public if not rules.can_fetch("*", url(p))]
        if shut:
            problems.append(f"/robots.txt keeps search engines out of pages the sitemap lists: {', '.join(shut)}")
        if not any(urlparse(m).path == "/sitemap.xml" for m in rules.site_maps() or []):
            problems.append("/robots.txt doesn't name the sitemap")
        # a crawler follows only the group that names it: every group must close the private pages itself
        named = re.findall(r"(?im)^user-agent:\s*(\S+)", r.text)
        let_in = sorted({a for a in named if a != "*" and any(rules.can_fetch(a, url(p)) for p in PRIVATE_PATHS)})
        if let_in:
            problems.append(f"/robots.txt lets {', '.join(let_in)} into private pages (trip pages, shared trip "
                            f"links, the owner's pages): the group that names them must repeat the Disallow lines")
    h = httpx.get(stage.base + "/healthz", timeout=30)
    if h.status_code != 200 or h.headers.get("content-type", "").split(";")[0] != "application/json" \
            or h.json() != {"ok": True}:
        problems.append(f"/healthz answers {h.status_code}: {h.text[:80]}")
    return problems


def test_explore_pages(story):
    """Every page as a rider on a desktop and on an iPhone, and as the owner on both: links, safe controls,
    layout, pictures, fonts, accessibility and how each page looks."""
    story.golden = False
    stage = story.stage
    world = _world(stage)
    listed = _sitemap(stage)
    public = [p for p in listed if not NOT_A_PAGE.search(p)]
    problems, notes = [], []
    for p in sorted(set(listed) - set(public)):
        r = httpx.get(stage.base + p, timeout=30)
        if r.status_code != 200 or not r.text.strip():
            problems.append(f"{p} is in the sitemap but answers {r.status_code}")
        else:
            notes.append(f"The sitemap lists {p} ({r.headers.get('content-type', '?').split(';')[0]}) beside the "
                         f"pages: search engines may show it as a page of its own")
    problems += _robots_and_health(stage, public, notes)
    crawls: list[Crawl] = []
    for device in ("desktop", "phone"):
        cr = Crawl(story, story.browsers.open("rider", device), "rider", world["mask"])
        crawls.append(cr)
        cr.can_tell_a_dead_button("/")
        starts = [(p, p) for p in public]
        extra = [(name, path, world["opens"].get(name, 200), world["refused"].get(name, ()))
                 for name, path in world["pages"].items()]
        extra += [("a page that doesn't exist", "/no-such-page", 404, ())]
        _crawl_site(cr, starts, allowed=lambda p: not p.startswith(("/admin", "/trip/", "/s/")), extra=extra)
        # the sign-in page, as someone who isn't signed in
        cr.visit("owner sign-in", "/admin/login")
    for device in ("desktop", "phone"):
        owner = story.owner(device)
        cr = Crawl(story, owner.win, "owner", world["mask"])
        crawls.append(cr)
        starts = [("dashboard", "/admin"), ("cancellation terms", "/admin/policy"), ("Celeste Stars", "/admin/stars")]
        if world["customer"]:
            starts.append(("a rider's Stars", f"/admin/stars/customers/{world['customer']}"))
        _crawl_site(cr, starts, allowed=lambda p: p.startswith("/admin"))

    # ------------------------------------------------------------------ what the crawl found
    for cr in crawls:
        problems += cr.problems
        notes += cr.notes
    rider_desktop = crawls[0]
    reached = {urlparse(h).path for h in rider_desktop.links_to if h.startswith(stage.base)}
    for p in public:
        if p != "/" and p not in reached:
            notes.append(f"{p} is in the sitemap, but no page links to it")
    linked_public = {p for p in reached if not NOT_A_PAGE.search(p) and not p.startswith(("/admin", "/trip/", "/s/",
                                                                                           "/stars/me"))}
    for p in sorted(linked_public - set(public)):
        notes.append(f"{p} is linked from the site but missing from the sitemap")
    by_title = defaultdict(list)
    for name, title in rider_desktop.titles.items():
        if name in public:
            by_title[title].append(name)
    for title, names in by_title.items():
        if len(names) > 1:
            notes.append(f"{len(names)} pages share the title “{title}”: {', '.join(names)}")

    # accessibility: new problems fail, known ones are listed
    current = {f"{cr.label} | {name}": keys for cr in crawls for name, keys in cr.axe.items()}
    detail = {k: v for cr in crawls for k, v in cr.axe_detail.items()}
    baseline = json.loads(AXE_FILE.read_text()) if AXE_FILE.exists() else None
    if baseline is None or "axe" in UPDATE:
        AXE_FILE.write_text(json.dumps(current, indent=1, sort_keys=True) + "\n")
        baseline = current
        story.facts.append("Accessibility results approved as they are now (golden/axe.json).")
    for page, keys in current.items():
        for k in keys:
            if k not in baseline.get(page, []):
                d = detail.get(k, {})
                problems.append(f"accessibility, {page}: {d.get('help', k)} ({d.get('impact')}) — {k}: {d.get('html')}")
    rules = defaultdict(lambda: {"places": 0, "pages": set()})
    for page, keys in current.items():
        for k in keys:
            if k in baseline.get(page, []):
                d = detail.get(k, {})
                r = rules[(d.get("rule"), d.get("help"), d.get("impact"))]
                r["places"] += 1
                r["pages"].add(page.split(" | ", 1)[1])
    for (rule, help_, impact), r in sorted(rules.items(), key=lambda kv: -kv[1]["places"]):
        example = next(d for d in detail.values() if d.get("rule") == rule)
        notes.append(f"Accessibility (known, {impact}): {help_} [{rule}] — {r['places']} places on "
                     f"{len(r['pages'])} pages, e.g. {min(r['pages'])}: {example.get('why') or example.get('html')}")
    fixed = sum(1 for page, keys in baseline.items() for k in keys if k not in current.get(page, []))
    if fixed:
        notes.append(f"{fixed} known accessibility problems no longer show up: E2E_UPDATE=axe trims golden/axe.json")

    total = Counter()
    for cr in crawls:
        total.update(cr.facts)
        story.facts.append(f"{cr.label}: {cr.facts['pages']} pages, {cr.facts['controls pressed']} presses, "
                           f"{cr.facts['controls that act (left to the stories)']} controls left to the stories")
    story.facts.append("In all: " + ", ".join(f"{k} ×{n}" for k, n in sorted(total.items())))
    acting = sorted({a for cr in crawls for a in cr.acting})
    if acting:
        story.facts.append(f"Controls that act, left to the stories ({len(acting)}): " + "; ".join(acting[:40]))
    looks = [e for cr in crawls for e in cr.looks]
    (story.browsers.report_dir / "look").mkdir(parents=True, exist_ok=True)
    (story.browsers.report_dir / "look" / "index.json").write_text(json.dumps(looks, indent=1))
    story.notes.extend(notes)
    # the outbox: every email the world caused goes out before the story ends
    for _ in range(30):
        stage.wait(minutes=1)
        if not stage.mailbox.stuck():
            break
    new = story.sort_known(problems)
    assert not new, f"{len(new)} problems on the pages:\n- " + "\n- ".join(new)
