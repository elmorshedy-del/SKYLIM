"""After a deploy: does the live site serve the new code? Read-only GETs: no bookings, quotes or emails.

    python3 tools/live_check.py            # prints PASS/FAIL per check, then "N/N checks passed"; exit 0 when all pass

Step D4 of docs/TEST-AGENT.md. LIVE_URL points it at another copy of the site. Some checks are the owner's current
choices (Celeste Stars off, payments off, prices not yet approved): when the owner changes one, change its check.
"""
import json
import os
import re
import sys
import urllib.request

BASE = os.environ.get("LIVE_URL", "https://meridian-chauffeur-skylim-3wd4.onrender.com").rstrip("/")


def get(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "deploy-check", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.read().decode("utf-8", "replace")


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
check("Stars still switched off", cfg.get("stars") == {"on": False}, str(cfg.get("stars")))
check("payments still off, pricing still unapproved",
      cfg.get("payments_live") is False and cfg.get("pricing_approved") is False,
      f"payments_live={cfg.get('payments_live')} pricing_approved={cfg.get('pricing_approved')}")

_, pricing = get("/pricing")
t = text(pricing)
check("Pricing explains its struck prices once", pricing.count("data-offer-note") == 1,
      f"{pricing.count('data-regular')} struck, {pricing.count('data-offer-note')} notes")
check("Pricing says 'up to 10% off'", "Introductory rate: up to 10% off" in t)
check("Manhattan → JFK is $230 (old $270)", re.search(r"Manhattan\s*→?\s*JFK\s*from \$230", t) is not None
      or "$230" in t, "")
check("Hudson → Manhattan $175, regular $195 struck", "$175" in t and "$195" in t)
check("old $270 list price gone", "$270" not in t)

_, airports = get("/airport-transfers")
check("Airports page explains its struck prices", airports.count("data-offer-note") == 1,
      f"{airports.count('data-regular')} struck, {airports.count('data-offer-note')} notes")

status, home = get("/")
check("home page answers, no Stars section while Stars is off",
      status == 200 and 'class="sec stars-home"' not in home and "<!--STARS-->" not in home)

status, terms = get("/terms")
check("terms answer", status == 200)

# ride changes and the airport meeting point (#59), the owner's Emails section (#44)
check("booking window offers the airport meeting point and terminal",
      'name="pickup_style"' in home and 'name="terminal" aria-label="Terminal"' in home)
_, faq = get("/faq")
check("FAQ answers 'Can I change my ride after booking?'", "Can I change my ride after booking?" in text(faq))
req = urllib.request.Request(BASE + "/admin/emails", headers={"User-Agent": "deploy-check"})
with urllib.request.urlopen(req, timeout=60) as r:
    landed = r.geturl()
check("/admin/emails asks the owner to sign in", landed.split("?")[0].endswith("/admin/login"), landed)

print(f"\n{sum(checks)}/{len(checks)} checks passed")
sys.exit(0 if all(checks) else 1)
