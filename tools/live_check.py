"""After a deploy: does the live site serve the new code? It only reads: no bookings, quotes or emails.

    python3 tools/live_check.py            # prints PASS/FAIL per check, then "N/N checks passed"; exit 0 when all pass

Step D4 of docs/TEST-AGENT.md. LIVE_URL points it at another copy of the site. Some checks are the owner's current
choices (Celeste Stars on with spending and referrals, payments off, prices not yet approved): when the owner
changes one, change its check.

The price checks need no change when a price or the offer changes: they expect what this checkout computes from
data.PRICING (through marketing/prices.py, as build.py writes the pages at every deploy). Run it from the commit that
is deployed.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import landing_pages                                  # noqa: E402  (the pages build.py writes)
from marketing import fare_map, page, prices, seo     # noqa: E402

BASE = os.environ.get("LIVE_URL", "https://meridian-chauffeur-skylim-3wd4.onrender.com").rstrip("/")


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "deploy-check", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:          # a 404 or 500 is a failed check, not a crash
        return err.code, err.read().decode("utf-8", "replace")


def ask(path, body):
    """A question the pages ask with a POST (an address to look up): nothing is kept."""
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={
        "User-Agent": "deploy-check", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as err:
        return err.code, {}


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#x27;", "'").replace("&#39;", "'")


checks = []


def check(name, ok, detail=""):
    checks.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


status, _ = get("/healthz")
check("/healthz answers", status == 200, str(status))

_, cfg = get("/api/config")
cfg = json.loads(cfg)
stars = cfg.get("stars") or {}
check("Celeste Stars, using Stars and referrals are on",
      stars.get("on") is True and stars.get("spend") is True and stars.get("referrals") is True,
      str({k: stars.get(k) for k in ("on", "spend", "referrals")}))
check("prices approved by the owner (payments follow once Render's payment settings are in)",
      cfg.get("pricing_approved") is True,
      f"payments_live={cfg.get('payments_live')} pricing_approved={cfg.get('pricing_approved')}")

# Prices: the ones this checkout computes (see the docstring), so these follow data.PRICING on their own
offer = prices.offer()
_, pricing = get("/pricing")
_, airports = get("/airport-transfers")
if offer:
    for name, html in (("Pricing", pricing), ("Airports page", airports)):
        check(f"{name} explains its struck prices once", html.count("data-offer-note") == 1,
              f"{html.count('data-regular')} struck, {html.count('data-offer-note')} notes")
    check("Pricing words the offer as data.PRICING sets it", prices.offer_sentence(offer) in text(pricing),
          prices.offer_sentence(offer))
else:
    check("no offer runs, and no price is struck through", "data-regular" not in pricing + airports)


def amounts(html):
    """Every price a page shows, in order ($1,234)."""
    return re.findall(r"\$[\d,]+", html)


built = [(p, page.render_landing(p)) for p in landing_pages.PAGES] + \
        [(p, page.render_menu(p)) for p in landing_pages.MENU_PAGES]
wrong = [p["path"] for p, html in built
         if amounts(pricing if p["path"] == "/pricing" else get(p["path"])[1]) != amounts(html)]
if amounts(get("/pricing.md")[1]) != amounts(seo.pricing_md()):
    wrong.append("/pricing.md")
jfk = prices.journey("manhattan", "jfk")
example = (f"Manhattan → JFK {prices.money(jfk.cents)}" + (f", regular {prices.money(jfk.list_cents)}" if jfk.offer
                                                            else "")) if jfk else "Manhattan → JFK on request"
check("every price on every page is this commit's", not wrong,
      f"differ: {', '.join(wrong)}" if wrong else f"{len(built) + 1} pages, e.g. {example}")


def map_fares(doc):
    """{(state, town, destination): {party: [regular, today]} or None} from the fares map's data."""
    return {(st, pin["name"], to): f for st, s in doc.get("states", {}).items() for pin in s["pins"]
            for to, f in pin["fares"].items()}


shown = re.search(r'<script id="pm-data" type="application/json">(.*?)</script>', pricing, re.S)
want, got = map_fares(fare_map.map_data()), map_fares(json.loads(shown.group(1)) if shown else {})
off = sorted({" ".join(k) for k in set(want) | set(got) if want.get(k) != got.get(k)})
check("the fares map's prices are this commit's", bool(want) and not off,
      f"{len(off)} differ, e.g. {', '.join(off[:3])}" if off else f"{len(want)} town fares")

status, home = get("/")
check("home page shows Celeste Stars with its photo, and the referral band",
      status == 200 and 'class="sec stars-home"' in home and "/static/images/stars.webp" in home
      and 'class="stars-ref"' in home and "<!--STARS-->" not in home)
status, programme = get("/stars")
check("/stars answers, with the invitation photo",
      status == 200 and 'class="stars-photo"' in programme and "/static/images/stars.webp" in programme, str(status))

status, terms = get("/terms")
check("terms answer", status == 200)

# ride changes and the airport meeting point (#59), the owner's Emails section (#44)
check("booking window offers the airport meeting point and terminal",
      'name="pickup_style"' in home and 'name="terminal" aria-label="Terminal"' in home)
# the address box
status, found = ask("/api/places/suggest", {"text": "12 prospect ave, montclair", "session": str(uuid.uuid4())})
first = (found.get("suggestions") or [{}])[0]
check("a typed address is found", status == 200 and first.get("main", "").startswith("12 Prospect Ave"),
      f"{status} {first.get('main')} {first.get('secondary')}")
_, faq = get("/faq")
check("FAQ answers 'Can I change my ride after booking?'", "Can I change my ride after booking?" in text(faq))
req = urllib.request.Request(BASE + "/admin/emails", headers={"User-Agent": "deploy-check"})
with urllib.request.urlopen(req, timeout=60) as r:
    landed = r.geturl()
check("/admin/emails asks the owner to sign in", landed.split("?")[0].endswith("/admin/login"), landed)

print(f"\n{sum(checks)}/{len(checks)} checks passed")
sys.exit(0 if all(checks) else 1)
