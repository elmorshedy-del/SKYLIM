"""Real browsers for the stories: Chromium as a desktop and as an iPhone, cut off from the internet.

Each Window is one person's browser. It
  * keeps the page's clock on the stage's clock (Date.now() in the page is the story's "now");
  * sends https://checkout.stripe.com to the Stripe stand-in, serves the map library the trip page loads
    (the identical file, checked against the page's integrity hash) and a blank map tile, and blocks every
    other address outside the site, noting it;
  * notes every button, tab, checkbox, menu and link the person can see, and every one they press, in the
    coverage ledger;
  * collects anything that went wrong on the page — a script error, a console error, a request the site
    refused — so the story fails on it unless the story said to expect it.
"""
from __future__ import annotations

import base64
import contextlib
import html
import io
import re
import tarfile
import threading
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .ledger import page_key
from .mailbox import normal_link
from .stripe_sim import CHECKOUT_ORIGIN

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".e2e-cache"
LEAFLET = {"leaflet.js": "application/javascript", "leaflet.css": "text/css"}
BLANK_TILE = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==")

DESKTOP = {"viewport": {"width": 1280, "height": 900}, "device_scale_factor": 1}
# Requests that only ask the site something (a price, the free times, an address) and change nothing a person sees.
ASKS_ONLY = ("/api/quotes", "/api/slots", "/api/places/")
CONTROLS = ("a[href],button,summary,select,input[type=checkbox],input[type=radio],input[type=submit],"
            "[role=button],[role=tab]")

# Runs in every page before the site's own scripts: names each control the same way on every visit and
# reports presses to the test.
PRESS_JS = r"""
(() => {
  const SEL = %r;
  const txt = el => (el.getAttribute('aria-label') || el.innerText || el.value || el.title || '')
    .replace(/\s+/g, ' ').trim();
  const norm = h => h && h.replace(/\/(trip|s)\/[A-Za-z0-9_-]{20,}/, '/$1/{token}').replace(/cs_test_[A-Za-z0-9]+/, '{session}')
    .replace(/[0-9a-f]{8}-[0-9a-f-]{27,}/g, '{id}').replace(/[?&]v=[0-9a-f]+/, '').replace(/[?&]t=[^&#]+/, '?t={token}')
    .replace(/^\/admin\/emails\/[a-z_]+/, '/admin/emails/{email}');
  // Dates in a label (a saved version, a trip) change from story to story: the key names the control, not the day.
  const DATES = new RegExp('\\b(Mon(day)?|Tue(s(day)?)?|Wed(nesday)?|Thu(rs(day)?)?|Fri(day)?|Sat(urday)?|Sun(day)?'
    + '|Jan(uary)?|Feb(ruary)?|Mar(ch)?|Apr(il)?|May|June?|July?|Aug(ust)?|Sep(t(ember)?)?|Oct(ober)?|Nov(ember)?'
    + '|Dec(ember)?)\\b\\.?|\\b[AP]M\\b', 'g');
  window.__e2eLabel = el => txt(el).slice(0, 90);
  // The reservation card, the booking window and Contact us are the same on every page that has them (one template
  // each, marketing/sections.py and booking.py): their controls count once, wherever they are used.
  const PARTS = [['#reserve-sheet', 'the reservation card'], ['#book', 'the booking window'],
                 ['#contact-sheet', 'the contact window']];
  window.__e2eWhere = el => { const part = PARTS.find(([sel]) => el.closest(sel)); return part ? part[1] : ''; };
  window.__e2eKind = el => el.tagName === 'A' ? 'link' : (el.type === 'checkbox' || el.type === 'radio') ? el.type
    : el.tagName === 'SELECT' ? 'menu' : el.tagName === 'SUMMARY' ? 'disclosure'
    : el.getAttribute('role') === 'tab' ? 'tab' : 'button';
  window.__e2eKey = el => {
    if (el.id) return el.tagName.toLowerCase() + '#' + el.id;
    const cls = ['slot', 'chip', 'mt', 'jr', 'svc'].find(c => el.classList.contains(c));
    const form = el.closest('form');
    const action = form && norm(form.getAttribute('action') || '');
    const name = el.getAttribute('name'), val = el.getAttribute('value');
    const ds = el.dataset.service ? 'service=' + el.dataset.service : el.hasAttribute('data-close') ? 'close' : '';
    const href = norm(el.getAttribute('href'));
    let label = (cls === 'slot' || cls === 'chip') ? ''
      : txt(el).replace(DATES, '~').replace(/\d[\d,.:]*/g, '#').slice(0, 50);
    return [el.tagName.toLowerCase() + (cls ? '.' + cls : ''), action && 'form=' + action,
      name && ('name=' + name + (val && /radio|checkbox|hidden|submit/.test(el.type || '') ? '=' + val : '')),
      ds, href && 'href=' + href, label && '"' + label + '"'].filter(Boolean).join(' ');
  };
  const report = el => { if (el && window.__e2ePressed)
    window.__e2ePressed(window.__e2eKey(el), window.__e2eLabel(el), window.__e2eKind(el),
                        window.__e2eWhere(el) || location.pathname); };
  document.addEventListener('click', e => report(e.target.closest && e.target.closest(SEL)), true);
  document.addEventListener('change', e => { if (e.target.matches && e.target.matches('select')) report(e.target); }, true);
})();
""" % CONTROLS

INVENTORY_JS = """(sel) => {
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    // Content inside a closed <details> keeps its size in Chromium but isn't drawn: checkVisibility() knows.
    const r = el.getBoundingClientRect(), st = getComputedStyle(el);
    if (!r.width || !r.height || st.visibility === 'hidden' || el.closest('[hidden],[inert]')
        || (el.checkVisibility && !el.checkVisibility({visibilityProperty: true}))) continue;
    out.push({key: window.__e2eKey(el), label: window.__e2eLabel(el), kind: window.__e2eKind(el),
              where: window.__e2eWhere(el), href: el.tagName === 'A' ? el.href : null});
  }
  return out;
}"""


def good_contact_link(href: str) -> bool:
    """A phone, text or email link a phone can act on. A phone number may carry the visual separators people
    type (spaces, dashes, dots, brackets): phones ignore them."""
    from urllib.parse import unquote
    if href.startswith(("tel:", "sms:")):
        number = re.sub(r"[\s.()-]", "", unquote(href.split(":", 1)[1]))
        return bool(re.fullmatch(r"\+?\d{10,15}", number))
    return bool(re.fullmatch(r"mailto:[^@\s]+@[^@\s]+\.[a-z]{2,}(\?.*)?", href))


def leaflet_file(name: str) -> bytes | None:
    """The map library the trip page loads from unpkg, from the npm registry once and cached (the browser
    still checks it against the integrity hash in the page)."""
    path = CACHE / name
    if not path.exists():
        try:
            r = httpx.get("https://registry.npmjs.org/leaflet/-/leaflet-1.9.4.tgz", timeout=30)
            r.raise_for_status()
            CACHE.mkdir(exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(r.content)) as tar:
                for n in LEAFLET:
                    (CACHE / n).write_bytes(tar.extractfile(f"package/dist/{n}").read())
        except Exception:
            return None
    return path.read_bytes()


class Window:
    """One person's browser window, for one story."""

    def __init__(self, browsers: "Browsers", who: str, device: str):
        self.browsers, self.stage, self.who, self.device = browsers, browsers.stage, who, device
        opts = DESKTOP if device == "desktop" else browsers.playwright.devices["iPhone 13"]
        self.ctx = browsers.browser.new_context(**opts, base_url=self.stage.base)
        # a browser lets the page it shows copy to the clipboard after a click (a story can take this away)
        self.ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=self.stage.base)
        self.ctx.clock.set_fixed_time(self.stage.clock.now())
        self.stage.clock.on_change(self._follow_clock)
        self.ctx.route("**/*", self._route)
        self.ctx.expose_binding("__e2ePressed", self._pressed)
        self.ctx.add_init_script(PRESS_JS)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(15_000)
        self.problems: list[str] = []
        self.allowed: set[int] = set()
        # While `guard` is on (the crawl), anything the page tries to send to the site other than a page or file
        # being fetched is stopped before it goes and noted in `acted`: the crawl presses controls without
        # changing anything, and leaves controls that act to the stories, which press them for real.
        self.guard = False
        self.acted: list[str] = []
        self.asks_only = tuple(self.stage.base + p for p in ASKS_ONLY)
        self.dialogs: list[str] = []
        self.page.on("console", self._console)
        self.page.on("pageerror", lambda e: self.problems.append(f"script error: {e}"))
        self.page.on("response", self._response)
        self.page.on("dialog", self._dialog)
        self._shot = 0

    # ------------------------------------------------------------------ plumbing
    def _follow_clock(self, now):
        if threading.current_thread() is self.browsers.thread:
            self.ctx.clock.set_fixed_time(now)

    def _route(self, route, request):
        url = request.url
        if url.startswith(self.stage.base):
            if self.guard and request.method not in ("GET", "HEAD") and not url.startswith(self.asks_only):
                self.acted.append(f"{request.method} {url.replace(self.stage.base, '')}")
                route.abort("blockedbyclient")
                return
            if request.is_navigation_request():
                # A page the person opens is fetched here and handed to the browser as it came (cookies too).
                # The browser follows a redirect itself without asking this router again, so a redirect out
                # of the site (to Stripe's page) is handed over as a page that goes there at once: that visit
                # comes back through here like any other.
                resp = route.fetch(max_redirects=0)
                target = resp.headers.get("location", "")
                if 300 <= resp.status < 400 and target.startswith(("http://", "https://")) \
                        and not target.startswith(self.stage.base):
                    route.fulfill(status=200, content_type="text/html",
                                  body=f'<meta http-equiv="refresh" content="0;url={html.escape(target)}">')
                else:
                    route.fulfill(response=resp)
            else:
                route.continue_()
            return
        if url.startswith(CHECKOUT_ORIGIN):
            self.stage.stripe.handle(route, request)
            return
        host = urlparse(url).hostname or ""
        if host == "unpkg.com" and "/leaflet@1.9.4/dist/" in url:
            name = url.rsplit("/", 1)[-1]
            body = leaflet_file(name) if name in LEAFLET else None
            if body is not None:
                route.fulfill(status=200, body=body, content_type=LEAFLET[name],
                              headers={"Access-Control-Allow-Origin": "*"})
                return
        if host == "tile.openstreetmap.org":
            route.fulfill(status=200, body=BLANK_TILE, content_type="image/png",
                          headers={"Access-Control-Allow-Origin": "*"})
            return
        self.browsers.blocked.add(url)
        self.stage.ledger.finding(self.stage.story, "outside request blocked", url)
        route.abort("blockedbyclient")

    def _pressed(self, source, key, label, kind, path):
        self.stage.ledger.pressed(path, key, label, kind, self.stage.story)

    def _console(self, msg):
        if msg.type != "error":
            return
        text = msg.text
        if "ERR_BLOCKED_BY_CLIENT" in text or "net::ERR_FAILED" in text:
            return                                    # an outside address we blocked: noted in _route
        if re.search(r"Failed to load resource: the server responded with a status of (\d+)", text):
            return                                    # judged by _response, which knows what is expected
        if text.startswith("Blocked script execution in 'about:srcdoc'"):
            return                                    # our own helper script (it runs in every frame) refused by
                                                      # the owner's sandboxed email preview, as it should be; the
                                                      # emails themselves carry no script (tests/test_email_templates)
        self.problems.append(f"console error on {page_key(urlparse(self.page.url).path)}: {text}")

    def _response(self, resp):
        if resp.url.startswith(self.stage.base) and resp.status >= 400 and resp.status not in self.allowed:
            self.problems.append(f"{resp.request.method} {resp.url.replace(self.stage.base, '')} answered "
                                 f"{resp.status}")

    def _dialog(self, dialog):
        self.dialogs.append(dialog.message)
        dialog.accept() if self.browsers.accept_dialogs else dialog.dismiss()

    # ------------------------------------------------------------------ what stories use
    @contextlib.contextmanager
    def expecting(self, *statuses: int):
        """Inside this block the site may refuse a request with these statuses (the story checks the message)."""
        self.allowed |= set(statuses)
        try:
            yield
        finally:
            self.allowed -= set(statuses)

    def take_problems(self, pattern: str) -> list[str]:
        """Take the problems matching `pattern` off this window's list: the story has seen them and reports them
        itself (as a note), so they don't fail it."""
        taken = [p for p in self.problems if re.search(pattern, p)]
        self.problems = [p for p in self.problems if p not in taken]
        return taken

    def go(self, path: str) -> None:
        url = path if path.startswith("http") else self.stage.base + path
        self.page.goto(url, wait_until="load")
        self.look()

    def look(self) -> list[dict]:
        """Note every control visible now (buttons in the ledger; links checked once per kind of link)."""
        try:
            controls = self.page.evaluate(INVENTORY_JS, CONTROLS)
        except Exception:
            return []                                   # mid-navigation: the next look catches it
        path = urlparse(self.page.url).path
        by_where: dict[str, list[dict]] = {}
        for c in controls:
            if c["kind"] != "link":
                by_where.setdefault(c.get("where") or path, []).append(c)
        for where, seen in by_where.items():
            self.stage.ledger.saw_controls(where, seen, self.stage.story)
        for c in controls:
            if c["href"]:
                self.browsers.check_link(c["href"], page_key(path), self)
        return controls

    def snap(self, name: str, *, full: bool = False) -> Path:
        self._shot += 1
        out = self.browsers.shots_dir(self.stage.story) / f"{self._shot:02d}-{self.who}-{self.device}-{name}.png"
        if full:
            # Sections fade in as they scroll into view, so a whole-page picture would show the unvisited ones blank.
            # For the picture only, ask for reduced motion: the site's CSS then shows every section at once.
            self.page.emulate_media(reduced_motion="reduce")
            # Photos further down load as they come into view: load them all now, so none is pictured blank.
            self.page.evaluate("() => document.querySelectorAll('img[loading=lazy]').forEach(i => { i.loading = 'eager'; })")
            for _ in range(60):
                if self.page.evaluate("() => [...document.images].every(i => i.complete)"):
                    break
                self.page.wait_for_timeout(50)
            self.page.evaluate("() => Promise.all([...document.images].map(i => i.decode().catch(() => null)))")
            try:
                self.page.screenshot(path=str(out), full_page=True, animations="disabled")
            finally:
                self.page.emulate_media(reduced_motion="no-preference")
        else:
            self.page.screenshot(path=str(out))
        self.browsers.gallery.setdefault(self.stage.story, []).append(
            {"file": out.name, "who": self.who, "device": self.device, "name": name})
        return out

    def text(self, selector: str = "body") -> str:
        return self.page.inner_text(selector)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.ctx.close()


class Browsers:
    def __init__(self, stage, playwright, report_dir: Path):
        self.stage, self.playwright = stage, playwright
        self.browser = playwright.chromium.launch()
        self.thread = threading.current_thread()
        self.report_dir = report_dir
        self.windows: list[Window] = []
        self.blocked: set[str] = set()
        self.gallery: dict[str, list[dict]] = {}
        self.accept_dialogs = True
        self._links: dict[str, str] = {}

    def open(self, who: str = "rider", device: str = "desktop") -> Window:
        w = Window(self, who, device)
        self.windows.append(w)
        return w

    def shots_dir(self, story: str) -> Path:
        d = self.report_dir / "shots" / story
        d.mkdir(parents=True, exist_ok=True)
        return d

    def end_story(self) -> list[str]:
        problems = []
        for w in self.windows:
            problems += [f"[{w.who}, {w.device}] {p}" for p in w.problems]
            w.close()
        self.windows.clear()
        return problems

    def check_link(self, href: str, where: str, win: Window) -> None:
        """Every link on every page: on this site it must open (as this person, with their cookies);
        elsewhere it is only checked for form (the run never leaves the site)."""
        base = self.stage.base
        key = normal_link(href, base)
        self.stage.ledger.saw_link(key, where, self.stage.story)
        if key in self._links:
            return
        if href.startswith(("tel:", "mailto:", "sms:")):
            result = "ok (not dialled)" if good_contact_link(href) else "malformed"
            if result == "malformed":
                win.problems.append(f"link {href} on {where} is malformed")
        elif not href.startswith(base):
            result = "outside the site (form checked, not visited)" if urlparse(href).scheme in ("https", "http") \
                else "unknown scheme"
        elif re.search(r"/trip/[^/]+/pay$", href) or "/admin/logout" in href:
            result = "acts when opened: pressed by a story instead"
        else:
            page_url = href.split("#", 1)[0]
            r = win.ctx.request.get(page_url, max_redirects=5, fail_on_status_code=False)
            result = f"{r.status} ok" if r.status < 400 else f"{r.status} BROKEN"
            frag = href.split("#", 1)[1] if "#" in href else ""
            if r.status < 400 and frag and frag not in ("reserve", "contact", "top", "main") \
                    and f'id="{frag}"' not in r.text():
                result = f"#{frag} missing on the page"
            if r.status >= 400 or "missing" in result:
                win.problems.append(f"link {key} on {where}: {result}")
        self._links[key] = result
        self.stage.ledger.link_result(key, result)

    def render_email(self, message, story: str) -> dict:
        """Picture a designed email as a mail app shows it: in a desktop reading pane and on a phone."""
        shots = {}
        for device, opts in (("desktop", {"viewport": {"width": 760, "height": 900}, "device_scale_factor": 1}),
                             ("phone", self.playwright.devices["iPhone 13"])):
            ctx = self.browser.new_context(**opts)
            try:
                page = ctx.new_page()
                page.set_content(message.html, wait_until="load")
                page.evaluate("document.fonts.ready")
                out = self.shots_dir(story) / f"mail-{message.n:02d}-{message.kind}-{device}.png"
                page.screenshot(path=str(out), full_page=True)
                shots[device] = out.name
                width = page.evaluate("document.documentElement.scrollWidth")
                limit = opts["viewport"]["width"]
                if width > limit:
                    message.problems.append(f"the designed copy is {width}px wide on a {limit}px {device} screen")
            finally:
                ctx.close()
        return shots
