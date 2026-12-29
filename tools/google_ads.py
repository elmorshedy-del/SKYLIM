"""Google Ads: the sums and the checks behind the ads in ads/ (the plan: ads/README.md; the agent that uses this:
.claude/agents/google-ads.md). It reads files and prints or writes files here. It never signs in to Google, never
changes an ad account and never spends anything.

    python3 tools/google_ads.py costs                  what each kind of ride leaves, and the most a click is worth
    python3 tools/google_ads.py check                  is every word, price, page and setting of the ads right?
    python3 tools/google_ads.py build                  check, then write ads/out/: the file for Google Ads Editor and a preview
    python3 tools/google_ads.py terms <report.csv>     what people really typed: what to block, what to look at
    python3 tools/google_ads.py --plan ads/quick-50.json build      the $50 try: a sheet to paste into ads.google.com
    python3 tools/google_ads.py verdict nyc --spend 210 --clicks 40 --bookings 1      stop, wait, keep or grow?

Each reads ads/test-1.json unless --plan names another. Prices are never typed into an ad: copy says {bergen>jfk} or
{hourly}, and the figure comes from data.PRICING through marketing/prices.py, as on the website's own pages.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import data                                            # noqa: E402
import landing_pages                                   # noqa: E402
from app.config import LOCAL_TZ                        # noqa: E402
from app.domain import geo                             # noqa: E402
from app.domain.catalog import get_catalog             # noqa: E402
from marketing import prices                           # noqa: E402

PLAN = ROOT / "ads" / "test-1.json"
COSTS, OWN_COSTS = ROOT / "ads" / "costs.json", ROOT / "ads" / "costs.local.json"
OUT = ROOT / "ads" / "out"
WEST = {"NJ", "PA"}                                    # the Port Authority crossings are paid going into New York
MONTH = 30.4                                           # Google charges at most this many daily budgets in a month

# Google's limits for a Search ad, in characters (.claude/skills/google-ads/references/google-rules.md)
LIMITS = {"headline": 30, "description": 90, "path": 15, "sitelink": 25, "sitelink description": 35, "callout": 25}
CAPITALS = {"NJ", "NY", "NYC", "JFK", "LGA", "EWR", "TEB", "FBO", "US"}      # the only words in full capitals

# Words an ad may use only while they are true. Each is checked against data.py, so a fact that changes there stops
# the ad here. "Black Car" is the name of a kind of service; a black Escalade is a claim about our car.
CLAIMS = [
    (r"\besv\b|extended wheelbase", "the car is confirmed as an ESV",
     lambda: data.VEHICLE["wheelbase"] == "ESV"),
    (r"\bblack (?:cadillac|escalade|suv)\b", "the car's colour is confirmed as black",
     lambda: (data.VEHICLE["color"] or "").lower() == "black"),
    (r"\b(?:rated|reviews?|stars?|award|trusted by|best|top|no\.? ?1|#1|leading)\b", "there are published reviews to show",
     lambda: bool(data.REVIEWS)),
    (r"\b(?:licen[sc]ed|insured)\b", "a licence number is shown on the site",
     lambda: bool(data.BRAND["authority_display"])),
    (r"\bwi-?fi\b", "Wi-Fi is on board", lambda: data.AMENITIES["wifi"]["available"]),
    (r"\bcaptain.s chairs?\b", "captain's chairs are in the car", lambda: data.AMENITIES["captains"]["available"]),
    (r"\bchild seat\b", "a child seat can be asked for", lambda: data.AMENITIES["child_seat"]["available"]),
    (r"\bcharging\b", "phone charging is on board", lambda: data.AMENITIES["charging"]["available"]),
    (r"\bcancel", "free cancellation is in the policy", lambda: data.POLICY["refund_tiers"][0][1] == 100),
    (r"\b(?:24/7|any ?time|minutes away|now|today|tonight|same.day|immediate)\b", "rides can be booked at once",
     lambda: False),
]


# ------------------------------------------------------------------- facts and prices
def notice_hours() -> int:
    """How far ahead a ride must be reserved to be paid for online (app/config.py, INSTANT_MIN_NOTICE_MINUTES)."""
    m = re.search(r'"INSTANT_MIN_NOTICE_MINUTES", (\d+)', (ROOT / "app" / "config.py").read_text())
    return math.ceil(int(m.group(1)) / 60)


def at(day: str, end: bool = False) -> datetime:
    return datetime.combine(date.fromisoformat(day), time(23, 0) if end else time(0, 5), LOCAL_TZ)


def facts(when: datetime) -> dict:
    hours, percent = data.POLICY["refund_tiers"][0]
    hourly = prices.hourly(when).cents
    return {"name": data.BRAND["name"], "hourly": prices.money(hourly), "hourly_min": str(data.PRICING["hourly_min_hours"]),
            "hourly_total": prices.money(hourly * data.PRICING["hourly_min_hours"]),
            "airport_wait": str(data.PRICING["airport_wait_min"]), "cancel_hours": str(hours),
            "seats": str(data.VEHICLE["max_passengers"]), "notice": str(notice_hours())}


def fill(text: str, when: datetime) -> str:
    """An ad's words with today's facts and prices in place of its {tokens}."""
    known = facts(when)

    def one(m: re.Match) -> str:
        key = m.group(1)
        if ">" not in key:
            return known[key]
        fare = prices.journey(*key.split(">"), at=when)
        if fare is None:
            raise KeyError(f"{key} is arranged on request, so it has no price to advertise")
        return prices.money(fare.cents)
    return re.sub(r"\{([a-z_>-]+)\}", one, text)


# ------------------------------------------------------------------- what a ride leaves
def costs() -> dict:
    c = json.loads(COSTS.read_text())
    if OWN_COSTS.exists():
        c.update(json.loads(OWN_COSTS.read_text()))
    return c


def ride_left(ride: list, when: datetime, c: dict) -> dict:
    """What one ride leaves before advertising: its fare less the tolls, the card fee, the car's miles and the
    chauffeur's hours, from the home base and back to it empty. A ride is ["essex", "jfk"], or ["hours", 3]."""
    cat = get_catalog()
    p, base = cat.params, cat.places[data.OPERATIONS["home_base"]]
    if ride[0] == "hours":
        city = cat.places["manhattan"]
        legs, extra_minutes, extra_miles = [(base, city), (city, base)], ride[1] * 60, ride[1] * c["city_miles_per_hour"]
        fare = prices.hourly(when).cents * ride[1] / 100
        wait = p["early_arrival_min"]
    else:
        o, d = (cat.places[x] for x in ride)
        legs, extra_minutes, extra_miles = [(base, o), (o, d), (d, base)], 0, 0
        fare = prices.journey(*ride, at=when).cents / 100
        wait = p["airport_wait_min"] if o.is_airport else p["early_arrival_min"]
    miles, minutes = extra_miles, extra_minutes + wait + p["curbside_min"]
    for a, b in legs:
        mi, mn = (c["home_miles"], c["home_miles"] * 3) if a.code == b.code else \
            geo.leg(a.point, b.point, p, max(a.crossing_min, b.crossing_min))
        miles, minutes = miles + mi, minutes + mn * p["traffic_allowance"]
    into_ny = sum(a.state in WEST and b.state not in WEST for a, b in legs)
    tolls = (into_ny * p["panynj_crossing_cents"] + sum(max(a.mta, b.mta) for a, b in legs) * p["mta_bridge_cents"]
             + any(x.cbd for leg in legs for x in leg) * p["cbd_net_cents"]
             + any(x.state == "PA" for leg in legs for x in leg) * p["delaware_bridge_cents"]) / 100
    card = fare * c["card_percent"] / 100 + c["card_fixed"]
    left = fare - tolls - card - miles * c["car_per_mile"] - minutes / 60 * c["chauffeur_per_hour"]
    return {"ride": ride, "fare": fare, "hours": minutes / 60, "miles": miles, "tolls": tolls, "left": left}


def group_left(group: dict, when: datetime, c: dict) -> float:
    rides = [ride_left(r, when, c)["left"] for r in group["rides"]]
    return sum(rides) / len(rides)


def max_click(group: dict, when: datetime, c: dict) -> float:
    """The most to pay for a click: what a booking leaves x the share of clicks that book, rounded down to 10 cents."""
    return math.floor(group_left(group, when, c) * c["clicks_that_book"] * 10) / 10


def budget_of(plan: dict, camp: dict) -> float:
    """A campaign's money for the whole test: a total Google can't pass (total_budget), or so much a day."""
    days = (date.fromisoformat(plan["end"]) - date.fromisoformat(plan["start"])).days + 1
    return camp.get("total_budget") or camp["daily_budget"] * days


def campaign_left(camp: dict, when: datetime, c: dict) -> float:
    live = [g for g in camp["ad_groups"] if g.get("status", "Enabled") == "Enabled"]
    return sum(group_left(g, when, c) for g in live) / len(live)


def name(ride: list) -> str:
    return f"{ride[1]} hours in the city" if ride[0] == "hours" else \
        " → ".join(get_catalog().places[x].short for x in ride)


# ------------------------------------------------------------------- checking the ads
def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def blocks(negative: str, search: str) -> bool:
    """A phrase negative blocks a search that holds its words, in order and side by side (never close variants)."""
    n, s = words(negative), words(search)
    return any(s[i:i + len(n)] == n for i in range(len(s) - len(n) + 1))


def negatives(plan: dict, camp: dict, group: dict | None = None) -> list[tuple[str, str]]:
    """(words, why) of every search blocked for a campaign, and for one ad group of it."""
    out = [(t, n["why"]) for n in plan["negatives"] + camp.get("negatives", []) for t in n["words"]]
    return out + [(t, n["why"]) for n in (group or {}).get("negatives", []) for t in n["words"]]


def page_prices(path: str) -> set[str]:
    """Every journey whose price the landing page shows ("bergen>jfk"), and the hourly tokens it uses."""
    p = landing_pages.BY_PATH.get(path)
    if p is None:
        return {f"{a}>{b}" for a, b in data.POPULAR_JOURNEYS} | {"hourly"} if path == "/pricing" else set()
    return {f"{a}>{b}" for a, b in p["routes"]} | set(re.findall(r"\{([a-z_>-]+)\}", json.dumps(p)))


def check_text(kind: str, raw: str, plan: dict) -> list[str]:
    bad = []
    try:
        text, last = fill(raw, at(plan["start"])), fill(raw, at(plan["end"], end=True))
    except KeyError as err:
        return [f'{kind} "{raw}": {err.args[0]}']
    if text != last:
        bad.append(f'reads "{text}" on the first day and "{last}" on the last: end the ads before the price changes')
    if len(text) > LIMITS[kind]:
        bad.append(f"{len(text)} characters, {LIMITS[kind]} allowed")
    if re.search(r"\$\s*\d", raw):
        bad.append("a price is typed in: use a {token}, so it follows the website")
    spoken = text.replace(data.BRAND["name"], "")                      # the registered name is the one exception
    never = re.search(r"Never: ([^.]+)\.", data.VOICE["tone"]).group(1).split(",")
    bad += [f'house style never says "{w.strip()}"' for w in never if re.search(rf"\b{re.escape(w.strip())}\b", spoken, re.I)]
    bad += [f'"{m.group(0)}" needs proof: only when {what}' for pattern, what, true in CLAIMS
            for m in [re.search(pattern, spoken, re.I)] if m and not true()]
    if "!" in text:
        bad.append("no exclamation marks")
    if re.search(r"[^\x20-\x7e’–—]", text) or re.search(r"[*^~|<>{}_=\\]", text):
        bad.append("a symbol Google may refuse")
    if re.search(r"  |^ | $| [,.;:?]", text):
        bad.append("odd spacing")
    if re.search(r"\d{3}[-. )]+\d{3}[-. ]+\d{4}", text):
        bad.append("a phone number: Google refuses it in ad text")
    bad += [f'"{w}" in capitals' for w in re.findall(r"\b[A-Z]{2,}\b", text) if w not in CAPITALS]
    if re.search(r"& [a-z]", text):
        bad.append("a capital follows every &")
    return [f'{kind} "{text}": {b}' for b in bad]


def check(plan: dict) -> tuple[list[str], list[str]]:
    """(what must be put right, what is worth knowing)."""
    wrong, note = [], []
    start, c = at(plan["start"]), costs()
    known = {"/", "/faq", "/pricing", "/terms", "/stars"} | set(landing_pages.BY_PATH)
    if not data.PRICING["approved"] or not data.OPERATIONS["authority_confirmed"]:
        wrong.append("prices or licences are not confirmed in data.py: no advertising yet")
    if date.fromisoformat(plan["end"]) <= date.fromisoformat(plan["start"]):
        wrong.append("the end date must come after the start date")
    if len({x["name"] for x in plan["campaigns"]}) < len(plan["campaigns"]):
        wrong.append("two campaigns share a name")

    seen = {}
    for camp in plan["campaigns"]:
        if not camp["locations"]:
            wrong.append(f'{camp["name"]}: no location, so the ads would show in the whole world')
        for s in camp["sitelinks"]:
            wrong += check_text("sitelink", s["text"], plan)
            for d in s["descriptions"]:
                wrong += check_text("sitelink description", d, plan)
            if s["path"] not in known:
                wrong.append(f'sitelink "{s["text"]}": the site has no page {s["path"]}')
        for x in camp["callouts"]:
            wrong += check_text("callout", x, plan)
        for title, listed in (("sitelinks' pages", [s["path"] for s in camp["sitelinks"]]), ("callouts", camp["callouts"])):
            wrong += [f'{camp["name"]}: {title} repeat {x}' for x, n in Counter(listed).items() if n > 1]

        for g in camp["ad_groups"]:
            where, cap = f'{camp["name"]} / {g["name"]}', max_click(g, start, c)
            if g["path"] not in known:
                wrong.append(f'{where}: the site has no page {g["path"]}')
            for kind, items, least, most in (("headline", g["headlines"], 3, 15), ("description", g["descriptions"], 2, 4)):
                if not least <= len(items) <= most:
                    wrong.append(f"{where}: {len(items)} {kind}s, Google takes {least} to {most}")
                for t in items:
                    wrong += [f"{where}: {b}" for b in check_text(kind, t, plan)]
                wrong += [f'{where}: the {kind} "{t}" is there twice' for t, n in Counter(map(str.lower, items)).items() if n > 1]
            for t in g["display_path"]:
                wrong += [f"{where}: {b}" for b in check_text("path", t, plan)]

            rides = [r for r in g["rides"] if r[0] != "hours"]
            for r in rides:
                if prices.journey(*r, at=start) is None:
                    wrong.append(f"{where}: {name(r)} can't be booked online")
            for t in g["headlines"] + g["descriptions"]:
                for key in re.findall(r"\{([a-z-]+>[a-z-]+)\}", t):
                    if key not in page_prices(g["path"]):
                        wrong.append(f'{where}: "{t}" gives a price its page {g["path"]} does not show')
                    lowest = min((prices.journey(*r, at=start).cents for r in rides), default=None)
                    if re.search(rf"[Ff]rom \{{{key}\}}", t) and lowest != prices.journey(*key.split(">"), at=start).cents:
                        wrong.append(f'{where}: "{t}" is not the lowest price of its rides ({prices.money(lowest)})')

            blocked = negatives(plan, camp, g)
            for k in g["keywords"]:
                text = k["text"]
                if len(text) > 80 or len(words(text)) > 10 or text != " ".join(words(text)):
                    wrong.append(f'{where}: the keyword "{text}" is too long, or has capitals or symbols')
                if (camp["name"], text) in seen:
                    wrong.append(f'{where}: "{text}" is already in {seen[camp["name"], text]}')
                seen[camp["name"], text] = g["name"]
                wrong += [f'{where}: blocking "{n}" ({why}) also blocks our own keyword "{text}"'
                          for n, why in blocked if blocks(n, text)]
            dear = [k for k in g["keywords"] if k.get("cpc") and k["cpc"] > cap]
            if dear:
                note.append(f'{where}: {len(dear)} of {len(g["keywords"])} keywords average more a click than our ${cap:.2f} limit, '
                            f'so they may rarely show (dearest: "{max(dear, key=lambda k: k["cpc"])["text"]}")')
            theme = Counter(w for k in g["keywords"] for w in words(k["text"]) if len(w) > 2).most_common(1)[0][0]
            if not any(theme in words(fill(h, start)) for h in g["headlines"]):
                note.append(f'{where}: no headline has the word its keywords share most, "{theme}"')
            if cap < 1:
                wrong.append(f"{where}: a booking leaves too little to pay for clicks (${group_left(g, start, c):.0f})")
    return wrong, note


# ------------------------------------------------------------------- the files
COLUMNS = (["Campaign", "Campaign Type", "Networks", "Campaign Daily Budget", "Bid Strategy Type", "End Date",
            "Campaign Status", "EU political ads", "AI Max", "Text customization", "Final URL expansion",
            "Final URL suffix", "Location", "Ad Group", "Max CPC", "Ad Group Status", "Keyword", "Criterion Type"]
           + [f"Headline {i}" for i in range(1, 16)] + [f"Description {i}" for i in range(1, 5)]
           + ["Path 1", "Path 2", "Final URL", "Link Text", "Description Line 1", "Description Line 2", "Callout text", "Status"])


def editor_rows(plan: dict) -> list[dict]:
    """The rows Google Ads Editor imports, one item each. The campaigns arrive Paused, so nothing can run until the
    owner switches them on; everything Google turns on by itself (AI Max and its parts) arrives off."""
    when, c, rows = at(plan["start"]), costs(), []
    for camp in plan["campaigns"]:
        n = {"Campaign": camp["name"]}
        rows.append({**n, "Campaign Type": "Search", "Networks": "Google Search",
                     "Campaign Daily Budget": f'{camp["daily_budget"]:.2f}', "Bid Strategy Type": "Manual CPC",
                     "End Date": plan["end"], "Campaign Status": "Paused",
                     "EU political ads": "Doesn't have EU political ads", "AI Max": "Disabled",
                     "Text customization": "Disabled", "Final URL expansion": "Disabled",
                     "Final URL suffix": f'utm_source=google&utm_medium=cpc&utm_campaign={plan["id"]}-{camp["id"]}'
                                         "&utm_content={adgroupid}&utm_term={keyword}"})
        rows += [{**n, "Location": x} for x in camp["locations"]]
        rows += [{**n, "Keyword": t, "Criterion Type": "Campaign Negative Phrase"} for t, _ in negatives(plan, camp)]
        for s in camp["sitelinks"]:
            rows.append({**n, "Link Text": fill(s["text"], when), "Final URL": plan["site"] + s["path"], "Status": "Enabled",
                         **{f"Description Line {i}": fill(d, when) for i, d in enumerate(s["descriptions"], 1)}})
        rows += [{**n, "Callout text": fill(x, when), "Status": "Enabled"} for x in camp["callouts"]]
        for g in camp["ad_groups"]:
            a = {**n, "Ad Group": g["name"]}
            rows.append({**a, "Max CPC": f"{max_click(g, when, c):.2f}", "Ad Group Status": g.get("status", "Enabled")})
            rows += [{**a, "Keyword": k["text"], "Criterion Type": m, "Status": "Enabled"}
                     for k in g["keywords"] for m in ("Exact", "Phrase")]
            rows += [{**a, "Keyword": t, "Criterion Type": "Negative Phrase"}
                     for x in g.get("negatives", []) for t in x["words"]]
            rows.append({**a, "Final URL": plan["site"] + g["path"], "Status": "Enabled",
                         **{f"Headline {i}": fill(h, when) for i, h in enumerate(g["headlines"], 1)},
                         **{f"Description {i}": fill(d, when) for i, d in enumerate(g["descriptions"], 1)},
                         **{f"Path {i}": t for i, t in enumerate(g["display_path"], 1)}})
    return rows


def paste_sheet(plan: dict) -> str:
    """What to paste into ads.google.com, for a test with a total budget: Google Ads Editor can't import those yet."""
    when, out = at(plan["start"]), [f'# {plan["name"]}: what to paste into Google Ads', "",
                                    "Written by `python3 tools/google_ads.py --plan ads/quick-50.json build`.", ""]
    for camp in plan["campaigns"]:
        g = camp["ad_groups"][0]
        link = f'{plan["site"]}{g["path"]}?utm_source=google&utm_medium=cpc&utm_campaign={plan["id"]}'
        if all(ride[0] == "hours" for ride in g["rides"]):       # the form then opens on By the hour (static/site.js)
            link += "&service=hourly"
        blocks_ = [("Settings", [f'Name: {camp["name"]}', f'Total budget: ${camp["total_budget"]}, {plan["start"]} to {plan["end"]}',
                                 f'Bidding: clicks, highest bid ${camp["click_limit"]:.2f}', "Networks: Google Search only",
                                 "AI Max: off", "Locations: " + ", ".join(camp["locations"])]),
                   ("Keywords", [f'"{k["text"]}"' for k in g["keywords"]]), ("Final URL", [link]),
                   ("Display path", [" / ".join(g["display_path"])]), ("Headlines", [fill(h, when) for h in g["headlines"]]),
                   ("Descriptions", [fill(d, when) for d in g["descriptions"]]),
                   ("Negative keywords", [f'"{t}"' for t, _ in negatives(plan, camp)])]
        for title, lines in blocks_:
            out += [f"## {title}", "", "```", *lines, "```", ""]
    return "\n".join(out)


def preview(plan: dict) -> str:
    when, c = at(plan["start"]), costs()
    out = [f'# {plan["name"]}: the ads as written', "",
           "Written by `python3 tools/google_ads.py build`; change `ads/test-1.json`, not this file.",
           "Google picks up to three headlines and two descriptions each time an ad shows.", ""]
    for camp in plan["campaigns"]:
        out += [f'## {camp["name"]}', "", f'${camp["daily_budget"]} a day until {plan["end"]}. Shown to people in: '
                + "; ".join(x.replace(", United States", "") for x in camp["locations"]) + ".", ""]
        for g in camp["ad_groups"]:
            state = "" if g.get("status", "Enabled") == "Enabled" else " (waiting: switched off at launch)"
            out += [f'### {g["name"]}{state}', "", f'Most we pay for a click: ${max_click(g, when, c):.2f}. '
                    f'A booking leaves about ${group_left(g, when, c):.0f} before ads. Page: `{g["path"]}`', "",
                    "Headlines: " + " · ".join(fill(h, when) for h in g["headlines"]), ""]
            out += [f"- {fill(d, when)}" for d in g["descriptions"]] + ["", "| Search | Searches a month, US | Average click |", "|---|---|---|"]
            out += [f'| {k["text"]} | {k.get("volume") if k.get("volume") is not None else "not measured"} | '
                    f'{"$%.2f" % k["cpc"] if k.get("cpc") else "not measured"} |' for k in g["keywords"]] + [""]
        out += ["Links under the ad: " + " · ".join(fill(s["text"], when) for s in camp["sitelinks"]), "",
                "Short points: " + " · ".join(fill(x, when) for x in camp["callouts"]), ""]
    out += ["## Searches we never pay for", ""] + [f'- **{n["why"]}:** {", ".join(n["words"])}' for n in plan["negatives"]]
    for camp in plan["campaigns"]:
        out += [f'- **{camp["name"]} only, {n["why"]}:** {", ".join(n["words"])}' for n in camp.get("negatives", [])]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------- the search terms report
def read_report(path: Path) -> list[dict]:
    """A search terms report as Google Ads downloads it: a few title lines, then a header row; commas or tabs."""
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    lines = text.splitlines()
    head = next((i for i, x in enumerate(lines) if re.search(r'(^|[,\t"])search term($|[,\t"])', x, re.I)), None)
    if head is None:
        raise SystemExit("No 'Search term' column: download the report under Insights and reports > Search terms.")
    rows = csv.DictReader(io.StringIO("\n".join(lines[head:])), delimiter="\t" if "\t" in lines[head] else ",")

    def number(x) -> float:
        return float(re.sub(r"[^\d.]", "", x or "") or 0)
    out = []
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else "" for k, v in r.items()}
        term = r.get("search term", "")
        if term and not term.lower().startswith("total"):
            out.append({"term": term.lower(), "campaign": r.get("campaign", ""), "group": r.get("ad group", ""),
                        "clicks": number(r.get("clicks")), "cost": number(r.get("cost")), "booked": number(r.get("conversions"))})
    return out


def sort_terms(plan: dict, rows: list[dict]) -> dict:
    """Each search as: booked (never touch), block (a list we already have covers it, so it is missing in the
    account), look (it holds a word we don't know) or fine; and what the unknown words cost together."""
    known = {w for camp in plan["campaigns"] for g in camp["ad_groups"] for k in g["keywords"] for w in words(k["text"])}
    known |= {w for p in data.PLACES for w in words(" ".join([p["name"], p.get("short", ""), *p.get("towns", [])]))}
    known |= set("a an and at by for from in near me my of on or the to with airport airports terminal new york jersey city "
                 "private professional executive corporate luxury suv escalade cadillac pickup drop off round trip".split())
    out, unknown = {"booked": [], "block": [], "look": [], "fine": []}, {}
    for r in rows:
        camp = next((x for x in plan["campaigns"] if x["name"] == r["campaign"]), None)
        group = next((g for g in (camp or {}).get("ad_groups", []) if g["name"] == r["group"]), None)
        lists = negatives(plan, camp or {}, group)
        hit = next(((n, why) for n, why in lists if blocks(n, r["term"])), None)
        new = [w for w in words(r["term"]) if w not in known and not w.isdigit()]
        kind = "booked" if r["booked"] else "block" if hit else "look" if new else "fine"
        out[kind].append({**r, "why": f'"{hit[0]}": {hit[1]}' if hit else ", ".join(new)})
        if kind == "look":
            for w in set(new):
                n, cost = unknown.get(w, (0, 0))
                unknown[w] = (n + r["clicks"], cost + r["cost"])
    for kind in out:
        out[kind].sort(key=lambda r: -r["cost"])
    return {**out, "unknown": sorted(unknown.items(), key=lambda x: -x[1][1])}


# ------------------------------------------------------------------- the verdict
def chance(bookings: int, expected: float) -> float:
    """The chance of this many bookings or fewer when `expected` are due (Poisson)."""
    return sum(math.exp(-expected) * expected ** k / math.factorial(k) for k in range(bookings + 1))


def verdict(left: float, spend: float, bookings: int, budget: float) -> tuple[str, str]:
    """(stop | wait | keep | grow, why). At break-even an ad brings one booking for every `left` dollars spent; it
    stops once what we see would be a 1-in-20 accident for an ad that breaks even (3 x left spent with no booking)."""
    due = spend / left
    unlucky = chance(bookings, due)
    each = f"${spend / bookings:.0f} of ads per booking, against ${left:.0f} a booking leaves" if bookings else "no booking yet"
    if unlucky <= 0.05:
        return "stop", f"{each}. An ad that breaks even would do this badly at most 1 time in 20: switch it off."
    if bookings >= 3 and spend / bookings <= left and 1 - chance(bookings - 1, due) <= 0.2:
        return "grow", f"{each}, on {bookings} bookings. Raise its daily budget by a quarter, then look again in two weeks."
    if bookings and spend / bookings <= left:
        return "keep", f"{each}. It pays so far, on too few bookings to be sure: change nothing."
    if spend >= budget * 0.95 and unlucky > 0.5:
        return "wait", (f"{each}, and the test's money is spent. Too little money to judge bookings by: read what people "
                        "typed (terms) and what a click cost, then decide on a bigger test.")
    if spend >= budget * 0.95:
        return "stop", f"{each}, and the test's money is spent. Not proven either way: don't renew it as it is."
    return "wait", (f"{each}. Too early to say. With {bookings} booking{'s' * (bookings != 1)} it stops at about "
                    f"${next(s for s in range(1, 100000) if chance(bookings, s / left) <= 0.05)} spent.")


# ------------------------------------------------------------------- the commands
def show_costs(plan: dict) -> None:
    when, c = at(plan["start"]), costs()
    print(f'Assumed (ads/costs.json{", with ads/costs.local.json" if OWN_COSTS.exists() else ""}): chauffeur '
          f'${c["chauffeur_per_hour"]}/hour, car ${c["car_per_mile"]}/mile, card {c["card_percent"]}% + ${c["card_fixed"]:.2f}, '
          f'{c["clicks_that_book"]:.0%} of clicks book.\nThe car leaves from and returns to {data.OPERATIONS["home_base"]}.\n')
    rides = [r for camp in plan["campaigns"] for g in camp["ad_groups"] for r in g["rides"]] + plan.get("compare", [])
    print(f'{"Ride":34}{"Fare":>7}{"Hours":>7}{"Tolls":>7}{"Leaves":>8}{"Most for a click":>18}')
    for r in sorted({tuple(r) for r in rides}, key=lambda r: -ride_left(list(r), when, c)["left"]):
        x = ride_left(list(r), when, c)
        print(f'{name(list(r)):34}{x["fare"]:7.0f}{x["hours"]:7.1f}{x["tolls"]:7.0f}{x["left"]:8.0f}'
              f'{max(0, x["left"] * c["clicks_that_book"]):18.2f}')
    days = (date.fromisoformat(plan["end"]) - date.fromisoformat(plan["start"])).days + 1
    print(f"\n{days} days. What the test could bring, by how many clicks book:")
    for camp in plan["campaigns"]:
        live = [g for g in camp["ad_groups"] if g.get("status", "Enabled") == "Enabled"]
        pairs = [(min(k["cpc"], max_click(g, when, c), camp.get("click_limit", 99)), k["volume"]) for g in live for k in g["keywords"] if k.get("cpc") and k.get("volume")]
        click = sum(a * b for a, b in pairs) / sum(b for _, b in pairs)
        budget, left = budget_of(plan, camp), campaign_left(camp, when, c)
        most = camp.get("total_budget") or camp["daily_budget"] * MONTH
        print(f'  {camp["name"]}: ${budget:.0f} (never above ${most:.0f} in a month), about ${click:.2f} a '
              f'click, {budget / click:.0f} clicks if there are enough searches; a booking leaves ${left:.0f}')
        for rate in (0.01, 0.02, 0.03, 0.05):
            n = budget / click * rate
            print(f"    {rate:.0%} book: {n:4.1f} bookings, {n * left - budget:+6.0f} after ads")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", type=Path, default=PLAN)
    sub = ap.add_subparsers(dest="do", required=True)
    for x in ("costs", "check", "build"):
        sub.add_parser(x)
    t = sub.add_parser("terms")
    t.add_argument("report", type=Path)
    t.add_argument("--would-block", metavar="WORDS", help="what blocking these words would also block")
    v = sub.add_parser("verdict")
    v.add_argument("campaign", help="the campaign's id in the plan")
    v.add_argument("--spend", type=float, required=True)
    v.add_argument("--clicks", type=int, required=True)
    v.add_argument("--bookings", type=int, required=True, help="paid bookings that came from the ads (/admin)")
    v.add_argument("--left", type=float, help="what these bookings really left, if known")
    a = ap.parse_args()
    plan = json.loads(a.plan.read_text())

    if a.do == "costs":
        show_costs(plan)
    elif a.do in ("check", "build"):
        wrong, note = check(plan)
        for x in note:
            print("NOTE ", x)
        for x in wrong:
            print("WRONG", x)
        if wrong:
            print(f"{len(wrong)} to put right. Nothing was written.")
            return 1
        print(f"Checked: nothing wrong, {len(note)} to know.")
        if a.do == "build":
            OUT.mkdir(parents=True, exist_ok=True)
            if any("total_budget" in camp for camp in plan["campaigns"]):
                (OUT / f'{plan["id"]}-paste.md').write_text(paste_sheet(plan))
                print(f'Wrote {OUT.relative_to(ROOT)}/{plan["id"]}-paste.md: paste it into ads.google.com.')
                return 0
            rows = editor_rows(plan)
            with open(OUT / f'{plan["id"]}-google-ads-editor.csv', "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, COLUMNS, restval="")
                w.writeheader()
                w.writerows(rows)
            (OUT / f'{plan["id"]}-ads.md').write_text(preview(plan))
            print(f"Wrote {len(rows)} rows for Google Ads Editor, and the preview, in {OUT.relative_to(ROOT)}/.")
    elif a.do == "terms":
        rows = read_report(a.report)
        if a.would_block:
            hit = [r for r in rows if blocks(a.would_block, r["term"])]
            own = [k["text"] for c in plan["campaigns"] for g in c["ad_groups"] for k in g["keywords"] if blocks(a.would_block, k["text"])]
            print(f'"{a.would_block}" would block {len(hit)} searches, ${sum(r["cost"] for r in hit):.2f}, '
                  f'{sum(r["booked"] for r in hit):.0f} bookings; our own keywords: {", ".join(own) or "none"}')
            return 0
        s = sort_terms(plan, rows)
        print(f'{len(rows)} searches, ${sum(r["cost"] for r in rows):.2f}, {sum(r["booked"] for r in rows):.0f} bookings')
        for kind, title in (("booked", "Booked: never block"), ("block", "Already on our lists, so missing in the account"),
                            ("look", "Has a word we don't know: read it"), ("fine", "Fine")):
            print(f"\n{title} ({len(s[kind])})")
            for r in s[kind][:40]:
                print(f'  ${r["cost"]:7.2f} {r["clicks"]:4.0f} clicks  {r["term"]}' + (f'   [{r["why"]}]' if r["why"] else ""))
        print("\nThe words we don't know, by what they cost: " + (", ".join(f"{w} ${x[1]:.2f}" for w, x in s["unknown"][:25]) or "none"))
    else:
        camp = next((c for c in plan["campaigns"] if c["id"] == a.campaign), None)
        if camp is None:
            raise SystemExit("No such campaign: " + ", ".join(c["id"] for c in plan["campaigns"]))
        left = a.left or campaign_left(camp, at(plan["start"]), costs())
        what, why = verdict(left, a.spend, a.bookings, budget_of(plan, camp))
        print(f'{camp["name"]}: {what.upper()}. {why}')
        if a.clicks:
            print(f"${a.spend / a.clicks:.2f} a click, {a.bookings / a.clicks:.1%} of clicks booked; "
                  f"it breaks even at {a.spend / a.clicks / left:.1%}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
