"""
Single source of truth for the business. Edit here; code and pages follow.

Consumed by:
  * build.py / marketing/  -> index.html, pricing.md, robots.txt, sitemap.xml
  * app/                   -> server-side quotes, eligibility, launch gates
  * tools/rate_model.py    -> the pricing proposal for owner review

TRUTH RULES (enforced by app/config.py launch gates before payments go live):
  * no placeholder contact details, invented reviews, ratings, ride counts,
    experience claims, licence numbers or amenities that are not in the car
  * prices are shown as *estimates confirmed before payment* until the owner
    sets PRICING["approved"] = True
"""

# ----------------------------------------------------------------- business
BRAND = {
    "name": "Celeste Luxury Limo",            # the business name (logo: static/brand, tools/make_brand.py)
    "short": "Celeste",                       # the wordmark; also the title suffix " | Celeste"
    "tagline": "Luxury Limousine",            # set under the name in the logo (tools/make_brand.py)
    "descriptor": "Private chauffeur service",
    "website_domain": "celesteluxurylimo.com",  # public marketing and indexing
    "domain": "celesteluxurylimo.com",        # the booking host (PUBLIC_BASE_URL); owner, December 28, 2026
    "phone_display": "+1 (862) 425-8150",     # reservations line
    "phone_raw": "+18624258150",
    "email": "reserve@celesteluxurylimo.com",  # the reservations inbox
    "authority_display": "",                  # e.g. "NJ limousine licence #… · USDOT #…" — only once issued
    "review_url": "",                         # Google Business Profile "Ask for reviews" link (g.page/r/...)
    "same_as": [],                            # official profile URLs once live: Google Business Profile, Yelp, LinkedIn…
    "placeholder": False,                     # True while any field above is a stand-in (a launch gate)
}

OPERATIONS = {
    # Flip once the owner confirms the licences and insurance behind every class switched on below:
    # NYC TLC vehicle + driver licences and base affiliation, TLC-minimum insurance for the vehicle's
    # class, and — for into_nyc trips from New Jersey — the base's interstate (FMCSA) authority; for
    # nj_intrastate, the NJ municipal limousine licence; for interstate, FMCSA interstate authority.
    # December 17, 2026: the owner confirmed holding the NJ limousine licence and FMCSA interstate authority (USDOT/MC).
    # December 28, 2026: the owner confirmed the NYC TLC vehicle and driver licences, the base affiliation and the
    # insurance, and asked for payments to be switched on (docs/PRICE-CHANGES.md, "Payments switched on").
    "authority_confirmed": True,
    "home_base": "essex",                     # place code the car starts and ends its day — CONFIRM
    "hours_label": "Reservations 24/7",
    # Pickup times offered in the booking form, like appointment slots (New York time).
    "slots": {"first": "04:00", "last": "23:30", "step_minutes": 30},
    "availability_note": "Limited availability during our launch — reserve early to secure your time.",
    # Which trips may be booked online (instantly or on approval). Every other route becomes a
    # "we'll arrange it" request — never refused. Classes are defined in domain/pricing.route_class.
    #   nyc_pickup        starts in NYC — covered by the owner's NYC TLC licence (dispatched via the TLC base)
    #   into_nyc          starts outside NYC, ends in it — owner reports this is covered. Crossing a state line
    #                     (e.g. Newark -> Manhattan) is interstate: FMCSA requires interstate operating authority
    #                     (USDOT/MC) for for-hire passenger carriers. The owner confirmed holding interstate
    #                     authority (USDOT/MC) on December 17, 2026.
    #   nj_intrastate     both ends in NJ (e.g. Summit -> Newark Airport) — needs an NJ municipal limousine
    #                     licence. The owner confirmed holding it on December 17, 2026, and it was switched on that
    #                     day so Newark is priced from New Jersey; until then it was off ("not held").
    #   interstate        crosses a state line without NYC (e.g. Stamford or White Plains -> Newark Airport) —
    #                     needs FMCSA interstate authority (USDOT/MC). The owner confirmed holding it on December 17,
    #                     2026, and it was switched on that day, so Newark is priced from New York's suburbs and
    #                     Connecticut.
    #   other_intrastate  both ends in one other state, outside NYC (e.g. Westchester -> HPN)
    # Switching a class off again turns its trips back into requests everywhere (the Pricing page's fares map
    # shows them "On request"); the tests then ask for the copy that names one of its prices to change
    # (tests/test_seo.py::test_every_advertised_journey_can_be_sold_online). docs/PRICE-CHANGES.md, December 17.
    "authority": {"nyc_pickup": True, "into_nyc": True, "nj_intrastate": True, "interstate": True,
                  "other_intrastate": False},
}

# Launch fleet. Seeded into the database on boot; later vehicles and chauffeurs are added as rows
# (vehicles/drivers tables) without code changes. Nothing here is advertised until it is true.
VEHICLE = {
    "code": "escalade-2021",
    "display_name": "2021 Cadillac Escalade",
    "class_name": "Cadillac Escalade",
    "color": None,                            # e.g. "Black" — CONFIRM
    "trim": None,                             # Luxury / Premium Luxury / Sport / Platinum — CONFIRM
    "wheelbase": None,                        # "standard" or "ESV" — CONFIRM (changes luggage space a lot)
    "max_passengers": 6,                      # second-row captain's chairs + third row
    # Signature features of the actual vehicle: the three under the cabin's photographs.
    "features": [
        ("captains", "Captain's Chairs", "Two individual leather seats in the second row."),
        ("sunroof", "Panoramic Sunroof", "Open the shade for the view, or close it for privacy."),
        ("wifi", "Onboard Wi-Fi", "Network details are on the card beside your seat."),
    ],
    "child_seats": [{"type": "TO CONFIRM (e.g. convertible / booster)", "count": 1}],
    # What fits, in luggage "units": a large checked bag = 2, a carry-on = 1.
    # Basis (standard wheelbase): 25.5 cu ft behind the third row — Edmunds' load test of the same GM
    # platform with that exact volume fit two 26-inch checked bags, three carry-on roll-aboards and a
    # duffel (8 units). Third row folded: 72.6 cu ft. If the car is an ESV (41.5 / 94.1 cu ft), use
    # [(3, 22), (4, 18), (6, 13)]. Anything beyond capacity is confirmed with the client, never refused.
    "luggage_capacity": [(3, 16), (4, 12), (6, 8)],      # (up to N guests, units available)
    "luggage_guide": [
        ("Up to 6 Guests", "2 large + 3 carry-ons", "All three rows in use"),
        ("4 Guests", "4 large + 4 carry-ons", "Part of the third row folded"),
        ("Up to 3 Guests", "6 large + 4 carry-ons", "Third row folded"),
    ],
    "capacity_tested": True,                  # December 28, 2026: the owner confirmed the luggage guide in the car
}

# NYC TLC black-car insurance minimums for 1–7 passengers.
# The owner confirmed a black-car SUV with standard minimum commercial coverage on Dec 28, 2026.
# These are regulatory minimums, not a promise of payment in any individual claim.
INSURANCE = {
    "source": "https://www.nyc.gov/site/tlc/vehicles/get-a-for-hire-vehicle-license.page",
    "limits": [
        ("$100,000", "Bodily injury liability per person"),
        ("$300,000", "Bodily injury liability per occurrence"),
        ("$100,000", "Personal Injury Protection (PIP) per person"),
        ("$10,000", "Property damage liability per occurrence"),
    ],
}

DRIVER = {"code": "ahmed", "display_name": "Ahmed"}     # first chauffeur; name shown to confirmed riders

# Everything on board, grouped the way executives think about a ride. Only available=True is shown.
AMENITY_GROUPS = ["Work", "Comfort", "Refreshment", "Care"]
AMENITIES = {
    "wifi":     {"group": "Work", "label": "Onboard Wi-Fi", "available": True},   # test with two devices
    "charging": {"group": "Work", "label": "Fast charging — USB-C and Lightning", "available": True},
    "newspapers": {"group": "Work", "label": "Today's newspapers", "available": True},
    "captains": {"group": "Comfort", "label": "Second-row captain's chairs", "available": True},
    "sunroof":  {"group": "Comfort", "label": "Panoramic sunroof", "available": True},
    "climate":  {"group": "Comfort", "label": "Cabin set to your temperature before pickup", "available": True},
    "water":    {"group": "Refreshment", "label": "VOSS water", "available": True},
    "snacks":   {"group": "Refreshment", "label": "Complimentary snacks", "available": True},
    "towels":   {"group": "Refreshment", "label": "Unscented refresh towels", "available": True},
    "umbrella": {"group": "Care", "label": "Umbrella at the door", "available": True},
    "luggage":  {"group": "Care", "label": "Every bag handled for you", "available": True},
    "child_seat": {"group": "Care", "label": "Child seat on request", "available": True},
}

# Cancellation: the owner sets the refund windows in /admin ("Cancellation & Refunds"); each save is a new
# version, and every booking keeps the windows it was sold with. These are the terms until the first save.
POLICY = {
    "version": "2026-12-default",             # bump if the default tiers below change
    "approved": True,                         # December 28, 2026: the owner approved 24 h full refund, none after
    "refund_tiers": [(24, 100)],              # (cancel at least N hours before pickup, % refunded); later: nothing
    "wait_included_min": 15,
}

# ----------------------------------------------------------- Celeste Stars
# The rewards and referral programme (rules: app/domain/rewards.py; ledger: app/services/rewards.py). These are
# the starting values. The owner changes any of "settings" in /admin → Celeste Stars, where each save is a new
# version, and switches the programme, spending and referrals on or off. Riders see nothing until it is on.
STARS = {
    "name": "Celeste Stars",
    # A Star is always worth this, and always shown with its dollar value: "1,240 Stars ($62)". Not in the /admin
    # editor, because changing it changes the dollar value of every balance riders already hold.
    "star_value_cents": 5,
    "settings": {
        # Status comes from what a rider paid in the last status_window_months; it sets how many Stars each $1
        # earns. Perks are shown to riders beside each level — leave empty unless the business can keep them.
        "tiers": [
            {"name": "Member", "min_spend_cents": 0, "stars_per_dollar": "1", "perks": ""},           # 5% back
            {"name": "Gold", "min_spend_cents": 150_000, "stars_per_dollar": "1.2", "perks": ""},     # 6%: above a family's ~$1,400 a year
            {"name": "Black", "min_spend_cents": 500_000, "stars_per_dollar": "1.4", "perks": ""},    # 7%: above an executive's ~$4,500
        ],
        "status_window_months": 12,
        "welcome_stars": 500,                 # once, after a rider's first completed ride ($25)
        "spend_min_stars": 500,               # Stars can be used once a rider has this many…
        "spend_step_stars": 100,              # …in steps of this many ($5)
        "spend_max_percent": 50,              # Stars pay at most this share of a fare, so a real payment remains
        "spend_below_min_fare": True,         # may Stars take a fare below the minimum fare (rates.minimum_cents)?
        "friend_percent": 15,                 # a referred friend's first ride: this much off…
        "friend_max_cents": 5_000,            # …up to $50
        "referrer_stars_per_dollar": "1",     # the referrer earns this many Stars per $1 the friend pays…
        "referrer_months": 12,                # …during the friend's first 12 months…
        "referrer_cap_per_friend": 5_000,     # …up to 5,000 Stars ($250) per friend…
        "referrer_cap_per_year": 20_000,      # …and 20,000 Stars ($1,000) a year in all
        "expiry_months": 12,                  # a balance expires after this long without a ride…
        "reminder_days": 30,                  # …and the rider is reminded this many days before
    },
    "code_minutes": 10,                       # the emailed code for using Stars on a new device lasts this long
    "link_days": 30,                          # a "My Stars" link in an email works this long
    "pass_days": 30,                          # a device stays verified this long after a link or code
    "referral_link_days": 60,                 # a referral link opened on a device is remembered this long
    "notice_days": 30,                        # the programme terms promise this much notice before rules change
    # Questions on the /stars page. Words in {braces} are filled in from the settings in force (the list is
    # StarsTerms.words() in app/domain/rewards.py), so changing a number in /admin changes every answer. "when"
    # shows a question only while spending or referrals are switched on.
    "faqs": [
        {"q": "What are Celeste Stars?",
         "a": "Celeste Stars is our rewards program. Earn {earn_rate} for every $1 spent ({percent_back} back). "
              "Each Star is worth {star_value} toward a future fare, and your balance also shows its dollar value. No separate account or "
              "password is required; Stars are linked to your booking email address."},
        {"q": "How do I earn them?",
         "a": "Stars are earned after a completed, paid ride, based on the amount you paid after any Stars, discounts or "
              "refunds. Your first completed ride earns a welcome bonus of {welcome}. Higher membership tiers earn more: "
              "{tiers}, based on what you paid in the last {status_months} months."},
        {"q": "How do I use them?", "when": "spend",
         "a": "Once your balance reaches {spend_min}, select “Use my Stars” when booking. Redeem Stars in increments "
              "of {spend_step}, up to {spend_max_percent} of the fare. The discount and revised "
              "total are shown before you pay."},
        {"q": "Why am I asked for a code?", "when": "spend",
         "a": "For your security, we verify your email address before you redeem Stars on a new device. We send a six-digit "
              "code to your booking email address. You can also verify using the Stars link in our emails."},
        {"q": "What happens to my Stars if I cancel?",
         "a": "If you receive a full refund, all Stars redeemed for that ride are restored. A partial "
              "refund restores a proportional amount. If you cancel before paying, all redeemed Stars are restored. If no refund is due, redeemed Stars are not restored."},
        {"q": "Do Stars expire?",
         "a": "Stars expire after {expiry_months} months without a completed ride. We email a reminder {reminder_days} days "
              "before expiration. Any completed ride resets the expiration period for your full balance."},
        {"q": "How do referrals work?", "when": "referrals",
         "a": "Share your link from My Stars. A new {brand} customer receives up to {friend_percent} off their first ride (maximum {friend_max}). You earn {referrer_rate} for every $1 they pay during their first {referrer_months} "
              "months, up to {referrer_cap_friend} per friend and {referrer_cap_year} per year. Referral rewards are subject to the program terms."},
        {"q": "Can I swap Stars for cash or give them to someone?",
         "a": "Stars have no cash value and cannot be sold or transferred. Bookings made under one email address share one "
              "balance. If you use both a work and personal email address, contact us to request that your balances be combined."},
        {"q": "Who collects the Stars when someone books for me?",
         "a": "Stars are credited to the email address associated with the booking."},
    ],
}

# ---------------------------------------------------------------- services
# Service lines shown on the site. "booking" says how each is reserved online.
# Later phase (not offered yet): ("corporate", "Corporate accounts", "...", "inquiry").
SERVICES = [
    ("airport", "Airports & Private Aviation",
     "Newark, JFK and LaGuardia — and Teterboro, Morristown and Westchester for private flights. "
     "Met at the terminal or planeside, bags handled.", "transfer"),
    ("hourly", "By the Hour",
     "A car and chauffeur at your disposal for meetings, roadshows and the in-between. "
     "Plans change; your chauffeur waits.", "hourly"),
    ("transfer", "Across Town & Beyond",
     "Office to dinner, hotel to the next appointment, or out to the Hamptons, the Shore, Philadelphia and "
     "Connecticut — any address, door to door.", "transfer"),
    ("events", "Evenings & Occasions",
     "Galas, Broadway, the Garden, weddings. Dropped at the door, collected when you are ready.", "hourly"),
]

# ------------------------------------------------------------------ places
# Bookable pickup and destination areas. Exact addresses are taken at booking; these
# drive price, timing and authority. mta = MTA bridge/tunnel crossings each way from NJ.
PLACE_GROUPS = ["Airports & Private Aviation", "New York City", "New Jersey", "Long Island",
                "Westchester & Hudson Valley", "Connecticut", "Further Afield"]
PLACES = [
    {"code": "ewr", "name": "Newark Liberty International (EWR)", "short": "Newark (EWR)", "kind": "airport",
     "state": "NJ", "group": "Airports & Private Aviation", "lat": 40.6895, "lon": -74.1745, "crossing_min": 10},
    {"code": "jfk", "name": "JFK International", "short": "JFK", "kind": "airport", "state": "NY", "nyc": True,
     "group": "Airports & Private Aviation", "lat": 40.6413, "lon": -73.7781, "crossing_min": 25, "mta": 1},
    {"code": "lga", "name": "LaGuardia (LGA)", "short": "LaGuardia", "kind": "airport", "state": "NY", "nyc": True,
     "group": "Airports & Private Aviation", "lat": 40.7769, "lon": -73.8740, "crossing_min": 20, "mta": 1},
    {"code": "teb", "name": "Teterboro (TEB) — Private Aviation", "short": "Teterboro", "kind": "aviation",
     "state": "NJ", "group": "Airports & Private Aviation", "lat": 40.8501, "lon": -74.0608, "crossing_min": 5},
    {"code": "mmu", "name": "Morristown (MMU) — Private Aviation", "short": "Morristown", "kind": "aviation",
     "state": "NJ", "group": "Airports & Private Aviation", "lat": 40.7994, "lon": -74.4149, "crossing_min": 5},
    {"code": "hpn", "name": "Westchester County (HPN)", "short": "Westchester (HPN)", "kind": "airport",
     "state": "NY", "group": "Airports & Private Aviation", "lat": 41.0670, "lon": -73.7076, "crossing_min": 10},
    {"code": "phl", "name": "Philadelphia International (PHL)", "short": "Philadelphia (PHL)", "kind": "airport",
     "state": "PA", "group": "Airports & Private Aviation", "lat": 39.8744, "lon": -75.2424, "crossing_min": 15},
    {"code": "manhattan", "name": "Manhattan", "short": "Manhattan", "kind": "city", "state": "NY", "nyc": True,
     "group": "New York City", "lat": 40.7549, "lon": -73.9840, "crossing_min": 20, "cbd": True,
     "towns": ["Midtown", "Downtown", "Upper East Side", "Upper West Side", "Tribeca", "Financial District"]},
    {"code": "brooklyn", "name": "Brooklyn", "short": "Brooklyn", "kind": "city", "state": "NY", "nyc": True,
     "group": "New York City", "lat": 40.6782, "lon": -73.9442, "crossing_min": 20, "mta": 1},
    {"code": "queens", "name": "Queens", "short": "Queens", "kind": "city", "state": "NY", "nyc": True,
     "group": "New York City", "lat": 40.7282, "lon": -73.7949, "crossing_min": 20, "mta": 1},
    {"code": "bronx", "name": "The Bronx", "short": "Bronx", "kind": "city", "state": "NY", "nyc": True,
     "group": "New York City", "lat": 40.8448, "lon": -73.8648, "crossing_min": 15},
    {"code": "staten", "name": "Staten Island", "short": "Staten Island", "kind": "city", "state": "NY", "nyc": True,
     "group": "New York City", "lat": 40.5795, "lon": -74.1502, "crossing_min": 10},
    {"code": "hudson", "name": "Hudson County", "short": "Hudson", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.728, "lon": -74.078, "towns": ["Jersey City", "Hoboken", "Bayonne", "Union City", "Weehawken", "Secaucus", "North Bergen", "Kearny"]},
    {"code": "bergen", "name": "Bergen County", "short": "Bergen", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.886, "lon": -74.043, "towns": ["Hackensack", "Fort Lee", "Englewood", "Paramus", "Ridgewood", "Teaneck", "Fair Lawn", "Mahwah"]},
    {"code": "essex", "name": "Essex County", "short": "Essex", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.79, "lon": -74.23, "towns": ["Newark", "Montclair", "Livingston", "Bloomfield", "West Orange", "Millburn", "Short Hills", "Belleville"]},
    {"code": "union", "name": "Union County", "short": "Union", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.66, "lon": -74.3, "towns": ["Elizabeth", "Westfield", "Summit", "Cranford", "Scotch Plains", "Springfield", "Berkeley Heights", "Linden"]},
    {"code": "passaic", "name": "Passaic County", "short": "Passaic", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.9, "lon": -74.2, "towns": ["Paterson", "Clifton", "Wayne", "Passaic", "Hawthorne", "Totowa", "West Milford"]},
    {"code": "morris", "name": "Morris County", "short": "Morris", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.797, "lon": -74.481, "towns": ["Morristown", "Parsippany", "Madison", "Chatham", "Florham Park", "Randolph", "Denville", "Mendham"]},
    {"code": "sussex", "name": "Sussex County", "short": "Sussex", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 41.058, "lon": -74.753, "towns": ["Newton", "Sparta", "Vernon", "Hopatcong", "Franklin", "Hamburg"]},
    {"code": "warren", "name": "Warren County", "short": "Warren", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "North Jersey", "lat": 40.76, "lon": -74.98, "towns": ["Phillipsburg", "Hackettstown", "Washington", "Belvidere", "Blairstown"]},
    {"code": "middlesex", "name": "Middlesex County", "short": "Middlesex", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 40.5, "lon": -74.4, "towns": ["New Brunswick", "Edison", "Woodbridge", "Piscataway", "Perth Amboy", "Metuchen", "Old Bridge"]},
    {"code": "somerset", "name": "Somerset County", "short": "Somerset", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 40.59, "lon": -74.62, "towns": ["Somerville", "Bridgewater", "Bernardsville", "Bedminster", "Franklin Township", "Hillsborough"]},
    {"code": "monmouth", "name": "Monmouth County", "short": "Monmouth", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 40.3, "lon": -74.15, "towns": ["Red Bank", "Freehold", "Middletown", "Asbury Park", "Rumson", "Colts Neck", "Holmdel"]},
    {"code": "mercer", "name": "Mercer County", "short": "Mercer", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 40.3, "lon": -74.67, "towns": ["Princeton", "Trenton", "Hamilton", "Lawrenceville", "West Windsor", "Hopewell"]},
    {"code": "hunterdon", "name": "Hunterdon County", "short": "Hunterdon", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 40.51, "lon": -74.86, "towns": ["Flemington", "Clinton", "Lambertville", "Readington", "Califon"]},
    {"code": "ocean", "name": "Ocean County", "short": "Ocean", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "Central Jersey", "lat": 39.95, "lon": -74.2, "towns": ["Toms River", "Brick", "Point Pleasant", "Lakewood", "Jackson", "Manahawkin"]},
    {"code": "burlington", "name": "Burlington County", "short": "Burlington", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.95, "lon": -74.9, "towns": ["Mount Laurel", "Moorestown", "Medford", "Marlton", "Willingboro", "Bordentown"]},
    {"code": "camden", "name": "Camden County", "short": "Camden", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.93, "lon": -75.03, "towns": ["Cherry Hill", "Camden", "Haddonfield", "Voorhees", "Collingswood", "Gloucester City"]},
    {"code": "gloucester", "name": "Gloucester County", "short": "Gloucester", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.78, "lon": -75.12, "towns": ["Deptford", "Washington Township", "Glassboro", "Woodbury", "Mullica Hill"]},
    {"code": "cumberland", "name": "Cumberland County", "short": "Cumberland", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.49, "lon": -75.03, "towns": ["Vineland", "Millville", "Bridgeton"]},
    {"code": "salem", "name": "Salem County", "short": "Salem", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.62, "lon": -75.4, "towns": ["Salem", "Pennsville", "Woodstown", "Carneys Point"]},
    {"code": "atlantic", "name": "Atlantic County", "short": "Atlantic", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.43, "lon": -74.55, "towns": ["Atlantic City", "Egg Harbor Township", "Hammonton", "Galloway", "Ventnor", "Brigantine"]},
    {"code": "cape-may", "name": "Cape May County", "short": "Cape May", "kind": "area", "state": "NJ",
     "group": "New Jersey", "region": "South Jersey", "lat": 39.08, "lon": -74.82, "towns": ["Cape May", "Wildwood", "Ocean City", "Sea Isle City", "Avalon", "Stone Harbor"]},
    # New York State and Connecticut commuter counties. One representative point per county (where most
    # trips start: Garden City, Hauppauge, Southampton, White Plains, New Haven, ...); "mta" approximates
    # the bridge/tunnel tolls each way (MTA, Thruway or Port Authority).
    {"code": "nassau", "name": "Nassau County (Long Island), NY", "short": "Nassau", "kind": "area",
     "state": "NY", "group": "Long Island", "lat": 40.7268, "lon": -73.6343, "crossing_min": 20, "mta": 1,
     "towns": ["Garden City", "Great Neck", "Manhasset", "Oyster Bay", "Roslyn", "Rockville Centre"]},
    {"code": "suffolk", "name": "Suffolk County (Long Island), NY", "short": "Suffolk", "kind": "area",
     "state": "NY", "group": "Long Island", "lat": 40.8257, "lon": -73.2023, "crossing_min": 20, "mta": 1,
     "towns": ["Huntington", "Hauppauge", "Smithtown", "Stony Brook", "Islip", "Babylon", "Port Jefferson"]},
    {"code": "hamptons", "name": "The Hamptons & East End, NY", "short": "The Hamptons", "kind": "area",
     "state": "NY", "group": "Long Island", "lat": 40.8843, "lon": -72.3895, "crossing_min": 20, "mta": 1,
     "towns": ["Southampton", "East Hampton", "Bridgehampton", "Sag Harbor", "Montauk"]},
    {"code": "westchester", "name": "Westchester County, NY", "short": "Westchester", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.0340, "lon": -73.7629, "crossing_min": 10,
     "towns": ["White Plains", "Scarsdale", "Rye", "Bronxville", "Chappaqua", "Purchase", "Tarrytown"]},
    {"code": "rockland", "name": "Rockland County, NY", "short": "Rockland", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.0890, "lon": -74.0140, "crossing_min": 10, "mta": 1,
     "towns": ["Nyack", "Nanuet", "New City", "Pearl River", "Suffern", "Piermont"]},
    {"code": "putnam", "name": "Putnam County, NY", "short": "Putnam", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.4300, "lon": -73.6800, "crossing_min": 10,
     "towns": ["Carmel", "Brewster", "Mahopac", "Cold Spring", "Garrison", "Patterson"]},
    {"code": "orange-ny", "name": "Orange County, NY", "short": "Orange County", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.4000, "lon": -74.3200, "crossing_min": 10, "mta": 1,
     "towns": ["Newburgh", "Goshen", "Middletown", "Warwick", "Monroe", "Cornwall", "Tuxedo Park"]},
    {"code": "dutchess", "name": "Dutchess County, NY", "short": "Dutchess", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.7000, "lon": -73.9200, "crossing_min": 10,
     "towns": ["Poughkeepsie", "Beacon", "Rhinebeck", "Fishkill", "Millbrook", "Wappingers Falls"]},
    {"code": "ulster", "name": "Ulster County, NY", "short": "Ulster", "kind": "area", "state": "NY",
     "group": "Westchester & Hudson Valley", "lat": 41.8300, "lon": -74.0500, "crossing_min": 10, "mta": 1,
     "towns": ["Kingston", "New Paltz", "Woodstock", "Saugerties", "Ellenville"]},
    {"code": "fairfield", "name": "Fairfield County, CT", "short": "Fairfield County", "kind": "area",
     "state": "CT", "group": "Connecticut", "lat": 41.0534, "lon": -73.5387, "crossing_min": 10, "mta": 1,
     "towns": ["Greenwich", "Stamford", "Darien", "New Canaan", "Westport", "Norwalk", "Ridgefield"]},
    {"code": "new-haven", "name": "New Haven County, CT", "short": "New Haven", "kind": "area",
     "state": "CT", "group": "Connecticut", "lat": 41.3080, "lon": -72.9280, "crossing_min": 10, "mta": 1,
     "towns": ["New Haven", "Milford", "Guilford", "Madison", "Hamden", "Branford", "Cheshire"]},
    {"code": "litchfield", "name": "Litchfield County, CT", "short": "Litchfield", "kind": "area",
     "state": "CT", "group": "Connecticut", "lat": 41.7470, "lon": -73.1890, "crossing_min": 10, "mta": 1,
     "towns": ["Litchfield", "Washington", "Kent", "New Milford", "Salisbury", "Woodbury"]},
    {"code": "philadelphia", "name": "Philadelphia, PA", "short": "Philadelphia", "kind": "city", "state": "PA",
     "group": "Further Afield", "lat": 39.9526, "lon": -75.1652, "crossing_min": 15},
]

# Shown on the site as "from" prices. Each must be a route the authority rules allow.
POPULAR_JOURNEYS = [("manhattan", "jfk"), ("manhattan", "ewr"), ("teb", "manhattan"), ("manhattan", "lga"),
                    ("bergen", "jfk"), ("ewr", "manhattan"), ("hudson", "manhattan"), ("brooklyn", "ewr"),
                    ("essex", "lga"), ("manhattan", "philadelphia")]

# ----------------------------------------------------------------- pricing
# Inputs to the pricing in app/domain/rates.py. Every number is the owner's to confirm.
# The one source of every price and discount: change a number here and, at the next deploy, every price follows: the
# reservation form's quote, the Pricing page and its fares map, the landing pages, pricing.md, the rates for search
# engines, and Stars (they keep to the same minimum fare). How, step by step: docs/PRICE-CHANGES.md, "How to change a
# price or a discount". The code that turns these numbers into the price a client sees: app/domain/pricing.py
# (journey_fare, hourly_fare, decide_quote); the pages get it through marketing/prices.py.
PRICING = {
    "approved": True,                     # December 28, 2026: the owner approved today's prices as final
    "version": "2026-12-31-between-uber-and-elite",
    # by the hour, all-in (gratuity included) — the market's Escalade-class hourly rate
    "hourly_cents": 15000,
    "hourly_min_hours": 3,
    "hourly_max_hours": 12,

    # ---- point to point: our price is a place between two fixed ones (rates.market_cents, docs/PRICING.md) ----
    # The first fixed point: Uber Premier SUV's typical price, from the trips Uber was read on and a formula.
    # 473 prices the owner read off the Uber app (Premier SUV, before promotions and tip): Sunday December 13, 2026 in
    # the morning (calm) from 21 New Jersey towns and 33 on Long Island, in Westchester and in Connecticut; Tuesday
    # December 15 at 5:30-6 pm (rush) from New Jersey train stations, malls and hotels and 12 of those New York and
    # Connecticut towns; and Wednesday December 16 at 3:15-3:30 am (pre-dawn, calm) from 23 New Jersey pickups — the
    # ones read only at rush hour before among them — and 21 in New York and Connecticut; to Penn Station, JFK,
    # LaGuardia, Newark and Philadelphia airport, with a ladder of trips across New Jersey. Each route's road miles
    # measured, its tolls taken out. One price at any hour, any day: Uber's typical price, halfway between its calm
    # and its rush-hour price — a trip's Sunday price (its pre-dawn one where it has none: the same as Sunday's from
    # New Jersey, 8% higher from New York and Connecticut, few cars being about at 3 am, so that much comes off) plus
    # its region's average rush uplift (Uber's rush price runs about 26% above its calm one from New Jersey, on 58
    # trips read both ways, and 29% from New York and Connecticut, on 48: +13% and +15%). The calm readings are the
    # steady ones: the same trip from two towns a few miles apart differs by about 10% on a Sunday morning, by 13-20%
    # at rush hour, when Uber prices each pickup by how busy it is that minute (three Princeton-area pickups read
    # within the same minute: $448, $460 and $317 to JFK).
    #   * tested_trips (benchmarks/tested_trips.json, each trip's typical price worked out by tools/tested_trips.py):
    #     the area map (rates.area_map, rates.area_level). A journey between a suburban place (an exact address or a
    #     county, outside New York City and Pennsylvania) and an airport or Manhattan pays the formula x its area's
    #     level: the levels (typical price over the formula, tolls aside) of the trips of its kind read around it,
    #     each counting e^(-d^2 / 2 spread_mi^2) at d miles (out to 3 x spread_mi), a trip read only at rush hour
    #     counting rush_only_weight (a pre-dawn reading counts as a calm one), one off its neighbours by more than
    #     off_tolerance counting in proportion less, and the formula — corrected by the kind of trip's average level
    #     — counting formula_weight. JFK and LaGuardia are one kind (alike). So the price moves smoothly from one town
    #     to the next, two neighbours apart only by their miles, and a place far from every reading pays the corrected
    #     formula (tools/tested_trips.py --check: how close it sits to each trip, and to towns it never saw).
    #   * tariff: the formula (rates.tariff_cents), fitted to the halfway price of every reading:
    #         (base + the larger airport amount of the two ends + the rate per mile) x shore x Manhattan + tolls
    #     "nj" where any place that isn't a commercial airport is in New Jersey or Pennsylvania, and between two
    #     airports; "ny_ct" otherwise (New York, the city included, and Connecticut). Per mile: per_mile_cents for the
    #     first first_miles, per_mile_after_cents after (short trips). airport_cents: a trip to or from that airport
    #     (the larger one when both ends are airports). From New Jersey, LaGuardia is priced as JFK and White Plains
    #     as Newark (no New Jersey trip to either was read); from New York and Connecticut, JFK and LaGuardia add
    #     nothing, White Plains as Newark. Teterboro and Morristown (private aviation) and every other place: none.
    #   * shore_factor: any place of the journey in a Jersey Shore county. manhattan_factor: any place in Manhattan
    #     and neither end a commercial airport (Uber's rush jump is biggest into Manhattan).
    #   * the journey's tolls, one way and the same both ways (rates.trip_tolls_cents): Google's estimate for the
    #     route at E-ZPass rates where the quote service has one (Turnpike, Parkway, Atlantic City Expressway,
    #     bridges and tunnels), else the crossings: the Hudson (Port Authority) between New Jersey or Pennsylvania
    #     and New York or Connecticut, an MTA crossing (the place's "mta"), the Manhattan congestion charge when any
    #     place is in the zone, the Delaware into Pennsylvania.
    #   * minimum_cents: the least any journey costs (the regular price; the launch offer still takes its share), and
    #     the floor Stars keep to while the owner has them stop at the minimum fare (rates.minimum_cents).
    # Rounded up to $5, all-in (tolls, congestion charges, gratuity). One price both ways (Uber charges about 1.5
    # times as much for the same trip starting in New York City). No cost floor: a discount takes off what it says.
    # Priced on exact addresses where the pickup and drop-off are given (Google road miles and tolls,
    # app/services/maps.py), else on the place's point.
    "tested_trips": {"file": "benchmarks/tested_trips.json", "spread_mi": 6, "formula_weight": 0.6,
                     "rush_only_weight": 0.3, "off_tolerance": 0.15, "alike": {"lga": "jfk"}},
    "tariff": {
        "nj": {"base_cents": 2800, "per_mile_cents": 680, "first_miles": 15, "per_mile_after_cents": 390,
               "airport_cents": {"jfk": 8900, "lga": 8900, "ewr": 800, "hpn": 800, "phl": 700}},
        "ny_ct": {"base_cents": 5600, "per_mile_cents": 265, "airport_cents": {"ewr": 2200, "hpn": 2200}},
        "shore_factor": 1.30,
        "shore_counties": ["monmouth", "ocean", "atlantic", "cape-may"],
        "manhattan_factor": 1.10,
        "minimum_cents": 15000,                                          # December 16, 2026 — owner's decision
    },
    # What a sedan costs beside an SUV, on Uber: Premier over Premier SUV on the owner's readings showing both (16%,
    # 14% and 14% cheaper, December 28-29, 2026). It sets what 1-2 guests pay beside 3-6, and puts Elite's sedan fares
    # on the same footing as Uber's SUV.
    "sedan_share": 0.85,

    # ---- the other fixed point: Elite Rides NJ (rates.elite_cents) ----
    # The company closest to ours: New Jersey based, a sedan and an Escalade, all-in prices, no surge. Its sedan's
    # price, worked out from its published fares and exact on all 18 it prices by distance from Newark
    # (benchmarks/elite_rides_nj.json, read December 31, 2026):
    #     tip x (base + per mile x road miles + tolls + the airport's fee)
    # and, between an airport and Manhattan, the fares it sets by hand (to_manhattan_cents).
    "elite": {"base_cents": 5000, "per_mile_cents": 350, "tip": 1.15,
              "airport_cents": {"ewr": 2000, "jfk": 2500, "lga": 1500},
              "to_manhattan_cents": {"ewr": 14900, "jfk": 16900, "lga": 13900}},

    # ---- the plans: where our price sits between Uber's and Elite's ----
    # 0 is Uber's price, 1 is Elite's, 0.5 halfway. A plan has one number for each group of journeys, and a group is a
    # reason, never a town (rates.plan_group; the first that fits):
    #     unread       airport journeys no Uber price was ever read on ("unread" below), where our copy of it can't be
    #                  trusted: too low from the city ($115 to JFK), above Elite from New Jersey to LaGuardia. Elite's.
    #     shore        the Jersey Shore. Uber adds an extra for the place itself, about 30%, and the miles don't explain
    #                  it; Elite charges by the mile wherever it is, so its price leaves that extra out.
    #     new_jersey   the rest of New Jersey, and Pennsylvania. Uber is already dear there: its price is ours.
    #     elsewhere    Long Island, Westchester, the Hudson Valley, Connecticut, and within the city. Uber is too cheap
    #                  for a chauffeured car and Elite too dear for a client who also looks at Uber: halfway.
    # "plan" names the plan in use: one word switches every price on the site, the map, the quotes, the emails and ride
    # changes. To move one group, change its number. See any trip under every plan before switching:
    #     python3 tools/price_plans.py --trip "Greenwich, CT" jfk
    # How we got here, decision by decision: docs/PRICING.md.
    "plan": "celeste",
    "plans": {
        "celeste": {"unread": 1,   "shore": 1,   "new_jersey": 0,   "elsewhere": 0.5},     # December 31, 2026
        "uber":    {"unread": 0,   "shore": 0,   "new_jersey": 0,   "elsewhere": 0},
        "middle":  {"unread": 0.5, "shore": 0.5, "new_jersey": 0.5, "elsewhere": 0.5},
        "elite":   {"unread": 1,   "shore": 1,   "new_jersey": 1,   "elsewhere": 1},
    },
    # The airports Uber was never read to, by where the ride's other end is: "city", or its tariff ("nj", "ny_ct";
    # rates.region). Once real prices are in benchmarks/tested_trips.json, take the airport out: the journey joins its
    # own group.
    "unread": {"city": ("ewr", "jfk", "lga"), "nj": ("lga",)},

    # The Solo & Couples Rate: 1-2 guests pay sedan_share of the price above, point to point, in the same Escalade
    # (rates.small_party_cents), never below the minimum: they compare us with Uber's sedan, not its SUV. It applies to
    # parties of up to max_guests with up to max_large_bags; everyone else, and rides by the hour, pay the standard
    # price. The pages, the quote, the emails and ride changes all read it from here: None switches it off everywhere.
    "small_party": {"name": "Solo & Couples Rate", "max_guests": 2, "max_large_bags": 2},

    # Uber's published Black SUV averages (benchmarks/uber_routes.json): not used to price, only shown beside
    # our prices in the owner's pricing plan (tools/rate_model.py), to see where we sit.
    "uber_benchmark": {
        "file": "benchmarks/uber_routes.json", "tip": 0.20,
        # which Uber price: "suburb" — the direction starting outside NYC, what a client sees in the app when
        # booking from home; "average" — both directions averaged
        "side": "suburb",
        # thin data: one direction only and far off every other published price for the route
        "exclude": [("somerset", "manhattan"), ("hamptons", "manhattan"), ("hamptons", "jfk")],
        # Uber's average Black SUV fare LaGuardia -> Midtown West, published by Uber and quoted by Gotham Ride
        "extra": [{"route": ("manhattan", "lga"), "black_suv": 162,
                   "source": "Uber average LGA to Midtown West (gothamride.com/blog/black-car-vs-uber-black-nyc)"}],
    },
    # Road miles where Google has none for the exact addresses. To or from an airport or Manhattan: the drive measured
    # from the nearest town (benchmarks/road_miles.json; tools/road_miles.py measures them again). Any other journey:
    # straight line x (road_factor + road_factor_near x e^(-straight/road_factor_scale_mi)), as urban trips wind more
    # than highway runs; refitted December 2026 on 84 measured road routes, 6% from the road distance on average.
    "measured_roads": "benchmarks/road_miles.json",
    "road_factor": 1.18, "road_factor_near": 0.6, "road_factor_scale_mi": 15,
    # Where the roads go around water, a drive is measured through the place they all pass, either way round: from
    # these areas to those named ("to"), or to anywhere north of a latitude ("north_of").
    "road_via": (
        # The Jersey Shore: every road north goes around Raritan and Lower New York Bay, through the Garden State
        # Parkway / Turnpike corridor at Woodbridge (Driscoll Bridge). Miles only: its drive times match the road
        # measured straight, and which of its journeys are priced online was settled on them.
        {"from": ("monmouth", "ocean", "atlantic", "cape-may"), "north_of": 40.52, "through": (40.52, -74.30),
         "miles_only": True},
        # Long Island: no bridge crosses the Sound, so Connecticut, Westchester and the Hudson Valley are reached
        # over the Throgs Neck Bridge.
        {"from": ("nassau", "suffolk", "hamptons"),
         "to": ("hpn", "westchester", "putnam", "dutchess", "rockland", "orange-ny", "ulster",
                "fairfield", "new-haven", "litchfield"), "through": (40.80, -73.79)},
    ),

    # ---- the car's commitment: scheduling, and which journeys are quoted personally (not the price) ----
    # Out from the price reference, waiting at the pickup, the journey, the drop-off and the empty drive back
    # (rates.Estimate.committed_minutes); real bookings are scheduled from the home base (OPERATIONS["home_base"]).
    "price_reference": "manhattan",       # the car's commitment worked out from Midtown
    "max_committed_min_for_instant_price": 480,
    # drive-time planning model (straight line x detour, distance-dependent speed, crossing penalty)
    "detour_factor": 1.3, "base_mph": 30, "max_extra_mph": 25, "mph_per_mile": 0.25,
    "early_arrival_min": 10, "curbside_min": 10, "min_approach_min": 15,
    "airport_wait_min": 45,
    "stop_dwell_min": 5,                  # a changed ride: each stop on the way (docs/RIDE-CHANGES.md)
    "traffic_allowance": 1.2, "return_traffic_allowance": 1.1,
    # crossing tolls where Google's route estimate isn't available (rates.crossing_tolls_cents), E-ZPass, class 1,
    # 2026: Port Authority Hudson crossings $16.79 peak, collected entering New York only; the Manhattan zone $9 peak
    # less up to $3 tunnel credit; MTA bridges and tunnels $7.50; the Delaware River bridges $6, into Pennsylvania.
    "panynj_crossing_cents": 1679, "cbd_net_cents": 600,
    "mta_bridge_cents": 750,
    "delaware_bridge_cents": 600,
    "service_buffer_min": 20,             # padding after the empty return before the next job

    # Introductory offer: percent_off off every regular price, quotes and pages alike, rounded down to $5
    # (rates.introductory), until ends_local (New York time); "active": False ends it at once. While it runs the pages
    # strike the regular price through and say why once; past ends_local clients pay the regular price and the pages
    # show it by themselves, even before the next deploy.
    # formula_gives: which price the formula above (and hourly_cents) gives (rates.regular_cents).
    #   "today"   (since December 17, 2026, the owner's choice): the price clients pay while the offer runs. The
    #             regular price is that price / (1 - percent_off), rounded up to $5, so the offer taken off it lands
    #             back on the formula's price: e.g. East Hampton -> JFK $455 today, regular $510.
    #   "regular" (until December 17, 2026): the formula gives the regular price and the offer takes percent_off off
    #             it ($455 regular, $405 today). docs/PRICE-CHANGES.md, December 17.
    # Ending a discount meets far less resistance than raising a posted price (Kahneman,
    # Knetsch & Thaler, AER 1986). NYC rule 6 RCNY 5-95: offered at launch (service not sold for more than
    # six weeks before), and the regular price must then be charged for at least 30 days.
    "introductory": {"active": True, "label": "Introductory rate", "percent_off": 10,
                     "ends_local": "2027-01-31T23:59", "formula_gives": "today"},
}

# ----------------------------------------------------------------- ride changes
# What a rider can change from the private trip page once a ride is confirmed (docs/RIDE-CHANGES.md): the stops on
# the way, the drop-off, the hours of a ride by the hour, and how they meet the chauffeur at the airport. One revised
# total; only the difference is paid (on a Stripe page of its own) or refunded to the card. Pickup time and date,
# guests and the kind of service stay as booked: for those, cancel under the policy and reserve again, or call.
RIDE_CHANGES = {
    "notice_minutes": 120,           # online until this long before pickup; after that, a call
    "max_stops": 3,
    "quote_minutes": 5,              # a quoted change holds this long
    # one nearby stop per ride is on us: at most this much extra driving, its curbside dwell included
    "courtesy": {"max_miles": 1.0, "max_minutes": 5.0, "dwell_min": 2},
    "extend_step_minutes": 30,       # a ride by the hour grows in these steps, at the rate it was booked at
}

# Meeting the chauffeur at a commercial airport: inside, at baggage claim (the default, as promised), or at the curb.
# The terminal helps the chauffeur, who follows the flight either way, and names the lot they use. Airport parking
# stays in the all-in fare: never a separate charge. Lots as published
# by the airports, checked December 8, 2026; Terminal A at LaGuardia is closed to the commercial public.
AIRPORT_PICKUP = {
    "jfk": [("Terminal 1", "Terminal 8 Red lot, while the Terminal 1 lot is closed"),
            ("Terminal 4", "Terminal 4 Blue lot"), ("Terminal 5", "Terminal 5 Zone A (Yellow)"),
            ("Terminal 6", "Terminal 6 Zone A (Yellow)"), ("Terminal 8", "Terminal 8 Red lot")],
    "lga": [("Terminal B", "Terminal B garage"), ("Terminal C", "Terminal C garage")],
    "ewr": [("Terminal A", "Short Term A"), ("Terminal B", "Short Term B"), ("Terminal C", "Short Term C")],
    "hpn": [("Main Terminal", "Main Terminal Garage")],
    "phl": [("Terminal A", ""), ("Terminal B", ""), ("Terminal C", ""), ("Terminal D", ""), ("Terminal E", ""),
            ("Terminal F", "")],
}

# Competitors on the same journeys — what clients compare us with, beside Uber Black SUV
# (benchmarks/uber_routes.json, PRICING["uber_benchmark"]); these show where we sit against chauffeur services.
# all_in = what the client pays door to door: fare + tolls + fees + a 20% gratuity where not included.
# Routes are place codes, in the direction the price is quoted. Optional "at": the town the price is quoted for.
BENCHMARKS = [
    # --- Detailed Drivers, Escalade ESV, all-in, published for every region with route miles ----------
    *[{"route": r, "at": at, "miles": mi, "who": "Detailed Drivers (Escalade ESV)", "role": "check",
       "all_in_cents": c * 100, "checked": "2026-11-22", "source": src}
      for r, at, mi, c, src in [
        (("manhattan", "lga"), "Midtown", 10.1, 210, "detaileddrivers.com/guides/nyc-car-service-cost"),
        (("manhattan", "jfk"), "Midtown", 17.7, 270, "detaileddrivers.com/guides/nyc-car-service-cost"),
        (("manhattan", "ewr"), "Midtown", 16.4, 260, "detaileddrivers.com/guides/nyc-car-service-cost"),
        (("manhattan", "teb"), "Midtown", None, 240, "detaileddrivers.com/guides/nyc-car-service-cost"),
        (("manhattan", "nassau"), "Garden City", 22, 300, "detaileddrivers.com/locations/long-island"),
        (("nassau", "jfk"), "Garden City", 20, 290, "detaileddrivers.com/locations/long-island"),
        (("nassau", "lga"), "Garden City", 22, 300, "detaileddrivers.com/locations/long-island/airport-transfer"),
        (("manhattan", "suffolk"), "Hauppauge", 50, 500, "detaileddrivers.com/locations/long-island"),
        (("suffolk", "jfk"), "Hauppauge", 45, 460, "detaileddrivers.com/locations/long-island/airport-transfer"),
        (("manhattan", "hamptons"), "the Hamptons", 95, 810, "detaileddrivers.com/locations/long-island"),
        (("hamptons", "jfk"), "Southampton to Montauk, from", None, 750,
         "detaileddrivers.com/guides/jfk-car-service-cost"),
        (("westchester", "lga"), "White Plains", 20, 290,
         "detaileddrivers.com/locations/westchester/airport-transfer"),
        (("westchester", "jfk"), "White Plains", 30, 360,
         "detaileddrivers.com/locations/westchester/airport-transfer"),
        (("hpn", "manhattan"), "Midtown", None, 380,
         "detaileddrivers.com/locations/new-york/airport-transfer/hpn-westchester-county-airport"),
        (("fairfield", "jfk"), "Greenwich, from", None, 430, "detaileddrivers.com/guides/jfk-car-service-cost"),
        (("new-haven", "manhattan"), "New Haven", 79, 700, "detaileddrivers.com/locations/connecticut/new-haven"),
        (("new-haven", "jfk"), "New Haven", 76, 680, "detaileddrivers.com/locations/connecticut/new-haven"),
        (("new-haven", "lga"), "New Haven", 73, 650, "detaileddrivers.com/locations/connecticut/new-haven"),
        (("hudson", "jfk"), "Jersey City / Newark, from", None, 320,
         "detaileddrivers.com/guides/jfk-car-service-cost"),
      ]],
    # --- checks: Manhattan airport routes --------------------------------------------------------------
    {"route": ("manhattan", "lga"), "who": "NYC Lux Ride (Escalade ESV)", "role": "check", "all_in_cents": 22800,
     "checked": "2026-11-22", "source": "nycluxride.com/rates: $190 incl. tolls, fees, taxes + 20% tip"},
    {"route": ("manhattan", "jfk"), "who": "NYC Lux Ride (Escalade ESV)", "role": "check", "all_in_cents": 26400,
     "checked": "2026-11-22", "source": "nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip"},
    {"route": ("manhattan", "ewr"), "who": "NYC Lux Ride (Escalade ESV)", "role": "check", "all_in_cents": 26400,
     "checked": "2026-11-22", "source": "nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip"},
    {"route": ("manhattan", "teb"), "who": "NYC Lux Ride (Escalade ESV)", "role": "check", "all_in_cents": 26400,
     "checked": "2026-11-22", "source": "nycluxride.com/rates: $220 incl. tolls, fees, taxes + 20% tip"},
    {"route": ("manhattan", "lga"), "who": "Gotham Ride (Business SUV)", "role": "check", "all_in_cents": 27000,
     "checked": "2026-11-22", "source": "gothamride.com/car-service-rates-nyc: incl. tolls and gratuity"},
    {"route": ("manhattan", "jfk"), "who": "Gotham Ride (Business SUV)", "role": "check", "all_in_cents": 28600,
     "checked": "2026-11-22", "source": "gothamride.com/car-service-rates-nyc: incl. tolls and gratuity"},
    {"route": ("manhattan", "ewr"), "who": "Gotham Ride (Business SUV)", "role": "check", "all_in_cents": 29600,
     "checked": "2026-11-22", "source": "gothamride.com/car-service-rates-nyc: incl. tolls and gratuity"},
    {"route": ("manhattan", "lga"), "who": "Uber Black SUV (average)", "role": "check", "all_in_cents": 19500,
     "checked": "2026-11-22", "source": "gothamride.com/blog/black-car-vs-uber-black-nyc: $162 + 20% tip"},
    {"route": ("manhattan", "ewr"), "who": "Uber Black SUV (average)", "role": "check", "all_in_cents": 26200,
     "checked": "2026-11-22", "source": "gothamride.com/blog/black-car-vs-uber-black-nyc: $218 + 20% tip"},
    # --- checks: New Jersey and Rockland (Air Brook; SUV fare + 20% gratuity + tolls) -------------------
    {"route": ("bergen", "jfk"), "at": "Hackensack", "who": "Air Brook (SUV)", "role": "check",
     "all_in_cents": 36500, "checked": "2026-11-22",
     "source": "airbrook.com/service-area/jfk-airport-car-service: from $284.40 + 20% + ~$24 tolls"},
    {"route": ("bergen", "lga"), "at": "Rochelle Park", "who": "Air Brook (SUV)", "role": "check",
     "all_in_cents": 35000, "checked": "2026-11-22", "source": "airbrook.com: from $272.72 + 20% + ~$24 tolls"},
    {"route": ("bergen", "manhattan"), "at": "Rochelle Park", "who": "Air Brook (SUV)", "role": "check",
     "all_in_cents": 31000, "checked": "2026-11-22",
     "source": "airbrook.com: from $239.68 + 20% + ~$23 tolls and congestion charge"},
    {"route": ("essex", "jfk"), "at": "Newark", "who": "Air Brook (SUV)", "role": "check",
     "all_in_cents": 34500, "checked": "2026-11-22",
     "source": "airbrook.com/service-area/jfk-airport-car-service: from $274.80 + 20% + ~$17 tolls"},
    {"route": ("rockland", "jfk"), "at": "Nanuet", "who": "Air Brook (SUV)", "role": "check",
     "all_in_cents": 37500, "checked": "2026-11-22",
     "source": "airbrook.com/service-area/jfk-airport-car-service: from $302.25 + 20% + ~$13 tolls"},
    # --- checks: Princeton (local operators) ------------------------------------------------------------
    {"route": ("mercer", "jfk"), "at": "Princeton", "who": "Princeton Car Service (Luxury SUV, from)", "role": "check",
     "all_in_cents": 41300, "plus": "+ gratuity if not included", "checked": "2026-11-23",
     "source": "princetoncarservice.com/princeton-to-jfk-airport: Escalade / Denali / Suburban from $413"},
    {"route": ("mercer", "jfk"), "at": "Princeton", "who": "Islip Limo (SUV)", "role": "check",
     "all_in_cents": 42800, "plus": "+ extras marked *", "checked": "2026-11-23",
     "source": "isliplimocarservice.com/service-area/princeton-car-service: JFK to Princeton SUV $428*"},
    {"route": ("mercer", "jfk"), "at": "Princeton → JFK only", "who": "Uber Premier (sedan, owner's app check)",
     "role": "check", "all_in_cents": 36000, "checked": "2026-11-23",
     "source": "Uber app, Princeton to JFK: Premier $300 + 20% tip; Uber shows no Black SUV from Princeton"},
    # --- checks: Long Island ---------------------------------------------------------------------------
    {"route": ("hamptons", "manhattan"), "who": "Wheely (Business SUV)", "role": "check", "all_in_cents": 70000,
     "plus": "+ tolls, taxes, fees", "checked": "2026-11-22",
     "source": "wheely.com/en/essentials/the-hamptons-by-wheely: $700 excl. taxes, regulatory fees, tolls"},
    # --- hourly ----------------------------------------------------------------------------------------
    # (qualitative competitors are in COMPETITOR_NOTES)
    {"route": None, "unit": "hour", "who": "Detailed Drivers (Escalade ESV)", "role": "check",
     "all_in_cents": 15000, "checked": "2026-11-22", "source": "detaileddrivers.com: $150/h all-in, 3-hour minimum"},
    {"route": None, "unit": "hour", "who": "Gotham Ride (Business SUV)", "role": "check",
     "all_in_cents": 18000, "checked": "2026-11-22",
     "source": "gothamride.com: from $180/h incl. gratuity, 2-hour minimum"},
    {"route": None, "unit": "hour", "who": "NYC Executive Car (Escalade ESV)", "role": "check",
     "all_in_cents": 14400, "checked": "2026-11-22", "source": "nycexecutivecar.com: $120/h + 20% tip, 2-hour minimum"},
]

# Competitors that publish no prices: how they charge, from their own sites (checked 2026-11-23).
COMPETITOR_NOTES = [
    {"who": "EmpireCLS", "source": "empirecls.com/faq",
     "how": "Quote or account only. A flat-rate transfer is billed for the time the vehicle leaves its "
            "facility until it returns, plus an $18 airport fee, a fuel surcharge, an administration fee, "
            "gratuity, tolls and parking; $20-30 per extra stop; $25 between midnight and 5am."},
    {"who": "Dav El | BostonCoach", "source": "bostoncoach.com/faq",
     "how": "Quote or account only. Flat rates for selected destinations; otherwise billed in 30-minute "
            "increments plus a positioning charge at 1.5x the hourly rate, an operating-cost surcharge, an "
            "administrative fee, tolls, parking and taxes; waiting $8.25 per 5 minutes."},
]

# --------------------------------------------------------------- scheduling
# How trips fit around each other (app/services/availability.fit). Each trip blocks only its own time —
# on site before pickup until the drop-off — and the next trip starts from the previous drop-off.
# Between two trips the chauffeur needs the drive plus a buffer for what can't be predicted:
#   * time that fits with the buffer       -> reserved and paid instantly
#   * time that fits only if all runs on time -> offered "on request"; the owner judges (flight status,
#                                               traffic) and approves or suggests another time
#   * time that does not fit at all        -> not offered
SCHEDULING = {
    "buffer_after_min": {                     # margin after a trip, by what can make it run late
        "airport_arrival": 60,                # flight delays, baggage, customs; the start isn't ours to set
        "hourly": 30,                         # the client may ask to stay a little longer
        "standard": 30,                       # traffic
        "block": 0,                           # the owner's own blocked time
    },
    # Days the roads are known to be worse: drive and trip times multiplied (local dates).
    "heavy_days": {"2026-11-25": 1.30, "2026-11-29": 1.25},  # Thanksgiving getaway Wednesday, return Sunday
}

# ---------------------------------------------------------------- test trip
# The owner's $1 test trip (app/services/test_trip.py): /admin -> "Start a $1 test trip" books and pays
# a real trip to check booking, Stripe, confirmation and the trip page, then cancel it to test the
# refund. It never blocks a client's time and never counts as revenue. Set "enabled": False when done.
TEST_TRIP = {
    "enabled": True,
    "amount_cents": 100,                      # $1.00
    "route": ("manhattan", "jfk"),            # any route the booking rules allow
    "lead_hours": 48,                         # pickup time shown on the test trip (next free hour after it)
}

# ------------------------------------------------------------------ payment
# What clients see at Stripe Checkout (Dashboard -> Settings -> Payment methods). Keep in step with Stripe.
PAYMENT = {
    "processor": "Stripe",
    "wallets": ["Apple Pay", "Google Pay"],
    "cards": ["Visa", "Mastercard", "American Express", "Discover"],
    "pay_later": "Klarna",                     # instalments; None to hide
}

# ------------------------------------------------------------------- voice
VOICE = {
    "mantra": "No surprises.",                   # internal test for every decision
    "tagline": "Time Well Traveled.",
    "tagline_alternatives": ["Set before you sit.", "Your time, attended to."],
    "promise": "What You Can Expect on Every Ride.",
    "tone": "Five-star hospitality: composed, precise, warm, discreet. Short sentences. No exclamation marks. "
            "Never: cheap, deal, luxury, elevate, VIP, seamless, world-class. (The registered name "
            "Celeste Luxury Limo is the one exception.)",
    "standard": [
        ("A Cadillac Escalade, Every Time", "Second-row captain's chairs, a panoramic sunroof and onboard Wi-Fi."),
        ("All-Inclusive Pricing", "Your fare includes tolls, congestion charges and gratuity."),
        ("Only Times We Can Keep", "Every time offered is checked against the calendar — the drive to you, "
                                   "your journey and the drive back."),
        ("Discretion as Standard", "Your itinerary, your calls and your conversations stay in the car."),
        ("Live Trip Sharing", "Send a private link so the person meeting you can follow your arrival."),
    ],
    "lines": [
        "Your office between appointments.",
        "The only surge here is legroom.",
        "Tolls ride free. So does the gratuity.",
        "The quote is the receipt.",
        "Manhattan looks better through a panoramic roof.",
        "Your laptop opens before the door closes.",
        "Captain's chairs. Nobody climbs over anybody.",
    ],
    "seasonal": {
        "thanksgiving": [
            "Skip the airport parking. Not the pie.",
            "The day before Thanksgiving is one of the worst on the road. Reserve your Wednesday ride early.",
            "Grandma gets the captain's chair.",
        ],
    },
}

# ----------------------------------------------------------------- content
INCLUDED = [
    ("Tolls and congestion charges", "Every bridge, tunnel and congestion charge on your route."),
    ("Gratuity", "Included. Nothing is expected at the door."),
    ("Meet and greet", "At the terminal, the FBO or your lobby."),
    ("Waiting time", "15 minutes at your door; 45 minutes at the airport, with your flight followed."),
    ("Your cabin, prepared", "Temperature, music and conversation set before you sit."),
]

# The FAQ page (/faq): what a guest actually asks before reserving, in the order they ask it, each answered once —
# no two answers repeat a fact (tested). Figures in braces are filled from the rates at build time (seo.fill).
FAQS = [
    ("Where does Celeste operate?",
     "We serve New Jersey, New York City, Westchester, Long Island, Fairfield County and Philadelphia, including "
     "major commercial and private airports. Contact us to arrange a journey outside our usual service area."),
    ("How do I make a reservation?",
     "Select Reserve, enter your trip details and choose an available pickup time. Trips with an online fare can be "
     "reserved and paid for online. If a trip requires individual arrangements, submit a request and we will confirm availability "
     "and send you a quote or secure payment link."),
    ("What is included in my fare?",
     "Your quoted fare includes tolls, applicable congestion charges, airport parking and gratuity. "
     "There is no surge pricing. Your confirmed fare applies to the booked itinerary."),
    ("Does my fare depend on how many guests are riding?",
     "Yes, for a journey from one place to another. The {small_party_name} is a lower fare for {small_party_covers}. "
     "{larger_party}, or a smaller party with more large bags, travel at our standard fare. Everyone rides in the same "
     "Cadillac Escalade. Hourly reservations are one rate for up to {max_guests} guests."),
    ("What vehicle will I travel in?",
     "Every Celeste ride is in a Cadillac Escalade with individual second-row captain’s chairs, a panoramic sunroof, "
     "high-speed Wi-Fi and complimentary refreshments. The vehicle seats up to six passengers."),
    ("How much luggage can I bring?",
     "For five or six passengers: 2 large suitcases and 3 carry-ons. For four: 4 large suitcases and 4 carry-ons. "
     "For up to three: 6 large suitcases and 4 carry-ons. Specify your luggage count in the reservation form to confirm capacity."),
    ("Are child seats available?",
     "Yes, on request at no additional charge. Include your child's age and weight when booking so we can confirm "
     "that a suitable seat is available."),
    ("Can I reserve a chauffeur by the hour?",
     "Yes. Your chauffeur remains at your disposal between appointments, stops or events. Hourly reservations "
     "have a {hourly_min}-hour minimum."),
    ("What happens if my flight is delayed?",
     "We monitor your flight using the flight number or, for private aviation, the tail number. We adjust your "
     "pickup time when availability permits. Airport pickups include {airport_wait} minutes of complimentary waiting time."),
    ("How do I meet my chauffeur?",
     "At commercial airports, choose meet-and-greet near baggage claim or curbside pickup. For private flights, "
     "we meet you at your FBO or planeside where permitted. Your private trip page shows your chauffeur’s name, "
     "vehicle details and license plate."),
    ("Can I track my trip and share it with someone?",
     "Yes. Follow your chauffeur’s arrival and trip status in real time from your private trip page. "
     "You can also create a location-only link to share with someone meeting you."),
    ("When is my booking confirmed?",
     "Your reservation is confirmed after successful payment. Your confirmation and receipt are emailed to you, "
     "with a link to manage your trip. For trips arranged individually, we first confirm availability and send a payment link."),
    ("How can I pay for my reservation?",
     "Payments are processed through Stripe’s secure payment gateway using industry-standard encryption. "
     "Pay by credit or debit card, Apple Pay or Google Pay, or choose installments with Klarna. "
     "Klarna’s eligibility criteria and terms apply."),
    ("Can I change my reservation?",
     "You can make eligible itinerary changes through your private trip page at least {change_notice} before pickup. "
     "Add or remove stops, change your destination, extend hourly service or update meeting arrangements. "
     "Review the revised fare before confirming; only the difference is charged or refunded. One nearby stop is "
     "complimentary. To change your pickup time, contact us directly."),
    ("What is your cancellation policy?", "{cancellation}"),   # worded from the policy in force (/admin)
    ("How do Celeste Stars work?",
     "Celeste Stars is our rewards program. Earn Stars on completed, paid trips and use them toward future fares "
     "under the program terms. Your rewards are linked to the email address you use to book."),
    ("Is Celeste insured?",
     "The Celeste Escalade carries commercial for-hire insurance. Coverage is subject to the policy’s terms, "
     "conditions and exclusions."),
]

# Only real, attributable reviews, published with the client's permission. None yet.
REVIEWS = []

# The wording of every email the site sends: "the original wording" the owner can change in /admin → Emails
# (app/services/email_templates.py lists each email and the placeholders it can use). A {placeholder} is filled in
# for each trip; a line holding an optional placeholder with nothing to show is left out. Subjects and messages in
# sentence case, headings (shown in the designed version) in Title Case. The receipt keeps a design of its own:
# its extra words (preheader to stars_link) are the sentences around the facts it lays out.
_SIGN = "\n\n{signature}\n"
EMAILS = {
    "request_received": {
        "subject": "We received your request — {ref}",
        "heading": "Request Received",
        "body": "Hi {first_name},\n\nThank you. Your trip request is in, and no payment has been taken.\n\n{summary}\n\n"
                "Next: we check the calendar for your trip — including the drive to you and back — and reply with a "
                "secure payment link, usually within a few hours. The time is reserved for you once your trip is "
                "approved, and confirmed when payment clears.\n\nYour private trip page: {trip_url}\n\n{policy}" + _SIGN,
    },
    "payment_link": {
        "subject": "Your trip is approved — complete payment ({ref})",
        "heading": "Your Trip Is Approved",
        "body": "Hi {first_name},\n\nGood news: the car is available and held for you until {hold_until}.\n\n"
                "The price is now {new_price}, changed from the {first_price} first quoted: {price_change_reason}\n\n"
                "A note about the price: {price_note}\n\n{summary}\n\nPay securely with Stripe here: {trip_url}\n\n"
                "Your trip is confirmed the moment payment clears. If the hold lapses first, the time is released."
                "\n\n{policy}" + _SIGN,
    },
    "finish_payment": {
        "subject": "Finish reserving your trip — {ref}",
        "heading": "Finish Reserving Your Trip",
        "body": "Hi {first_name},\n\nYour trip is held for you until {hold_until}, but payment hasn't gone through "
                "yet.\n\n{summary}\n\nFinish securely with Stripe from your trip page: {trip_url}\n\nYour "
                "confirmation arrives by email the moment payment clears. If you've changed your mind, there's "
                "nothing to do: the time is released when the hold ends, and nothing is charged." + _SIGN,
    },
    "confirmed": {
        "subject": "Confirmed: {pickup} — receipt {ref}",
        "heading": "You’re Confirmed",
        "body": "Hi {first_name},\n\nYou're confirmed. This email is your receipt.\n\n{summary}\n"
                "Paid:      {paid} (card via Stripe)\n\nYour trip page shows your chauffeur, the car and plate, and "
                "— once your chauffeur sets off — the car's live position: {trip_url}\n\nCancelling\n{policy}\n"
                "{refund_schedule}\n\nTo cancel, open your trip page and press \"Cancel this trip\". You can do it "
                "any time before pickup, and any refund is sent straight back to your original payment method:\n"
                "{cancel_url}\n\n{stars_heading}\nThis trip earns about {stars_earn} once it is complete.\n"
                "Your balance: {stars_balance}.\nSee your Stars: {stars_url}" + _SIGN,
        "preheader": "Your receipt, your trip page and how to cancel.",
        "kicker": "Receipt",
        "intro": "your chauffeur is booked. This email is your receipt.",
        "paid_label": "Paid",
        "paid_note": "Charged to your card through Stripe.",
        "button": "View your trip",
        "trip_note": "Your trip page shows your chauffeur, the car and plate, and the car’s live position once "
                     "your chauffeur sets off.",
        "cancel_heading": "Cancelling",
        "cancel_link": "Cancel this trip",
        "cancel_note": "any time before pickup. A refund goes straight back to your card.",
        "stars_link": "See your Stars",
    },
    "en_route": {
        "subject": "Your chauffeur is on the way — {ref}",
        "heading": "Your Chauffeur Is on the Way",
        "body": "Hi {first_name},\n\n{chauffeur} has set off for your {pickup} pickup. Follow the car on your trip "
                "page: {trip_url}\n\n{vehicle}" + _SIGN,
    },
    "en_route_undone": {
        "subject": "Correction: your chauffeur hasn't set off yet — {ref}",
        "heading": "Not on the Way Yet",
        "body": "Hi {first_name},\n\nWe emailed you that your chauffeur was on the way. That was a mistake, and we're "
                "sorry for the confusion: your chauffeur hasn't set off yet. Your trip is confirmed as before, and we "
                "will email you again when your chauffeur is on the way.\n\n{summary}\n\nTrip page: {trip_url}"
                + _SIGN,
    },
    "arrived": {
        "subject": "Your car is outside — {ref}",
        "heading": "Your Car Is Outside",
        "body": "Hi {first_name},\n\n{chauffeur} has arrived at {pickup_address}.\n{vehicle}\nYour price includes "
                "{wait_minutes} minutes of waiting.\n\nTrip page: {trip_url}" + _SIGN,
    },
    "review_request": {
        "subject": "How was your journey?",
        "heading": "Thank You",
        "body": "Hi {first_name},\n\nThank you for travelling with us — trip {ref}, {pickup}.\n\n{stars_lines}\n\n"
                "Know someone who would enjoy the ride? {referral_line}\n{referral_url}\n\nIf everything was as it "
                "should be, a short Google review helps others find us — it takes a minute: {review_url}\n\nIf "
                "anything fell short, simply reply to this email. It comes straight to us." + _SIGN,
    },
    "review_request_stars": {
        "subject": "Thank you — {stars_earned} earned",
        "heading": "Thank You",
        "body": "Hi {first_name},\n\nThank you for travelling with us — trip {ref}, {pickup}.\n\n{stars_lines}\n\n"
                "Know someone who would enjoy the ride? {referral_line}\n{referral_url}\n\nIf everything was as it "
                "should be, a short Google review helps others find us — it takes a minute: {review_url}\n\nIf "
                "anything fell short, simply reply to this email. It comes straight to us." + _SIGN,
    },
    "declined": {
        "subject": "About your request {ref}",
        "heading": "About Your Request",
        "body": "Hi {first_name},\n\nWe're sorry — we can't take this trip{reason}. No payment was taken.\n\n"
                "{summary}\n\n{stars_returned} used on this trip are back in your balance.\n\nIf another time works, "
                "reply to this email and we'll check it for you." + _SIGN,
    },
    "expired": {
        "subject": "Your hold has lapsed — {ref}",
        "heading": "Your Hold Has Lapsed",
        "body": "Hi {first_name},\n\nThe time held for your trip has been released because payment wasn't "
                "completed. No payment was taken. If you still need the ride, book it again on our website: "
                "{site_url}\n\n{summary}\n\n{stars_returned} used on this trip are back in your balance." + _SIGN,
    },
    "cancelled": {
        "subject": "Cancelled: {ref}",
        "heading": "Trip Cancelled",
        "body": "Hi {first_name},\n\n{cancel_line}\n\n{summary}\n\n{refund_line}\n\n{stars_returned} used on this "
                "trip are back in your balance." + _SIGN,
    },
    "refunded": {
        "subject": "Refund issued — {ref}",
        "heading": "Refund Issued",
        "body": "Hi {first_name},\n\nA refund of {refund} has been issued to your card. It usually appears within "
                "5–10 business days.\n\n{summary}\n\n{stars_returned} used on this trip are back in your balance."
                + _SIGN,
    },
    "late_payment_refunded": {
        "subject": "Your payment has been refunded — {ref}",
        "heading": "Your Payment Is Refunded",
        "body": "Hi {first_name},\n\nYour payment of {payment} reached us {arrived_when}, so we {refund_action} it in "
                "full. {refund_timing}\n\n{summary}\n\nIf you still need the ride, you can reserve it again on our "
                "website: {site_url}" + _SIGN,
    },
    "second_payment_refunded": {
        "subject": "Your second payment has been refunded — {ref}",
        "heading": "Second Payment Refunded",
        "body": "Hi {first_name},\n\nThis trip had already been paid for when a second payment of {payment} reached "
                "us, so we {refund_action} that second payment in full. {refund_timing} Your trip is confirmed as "
                "before.\n\n{summary}" + _SIGN,
    },
    "ride_changed": {
        "subject": "Your ride has been changed — {ref}",
        "heading": "Your Ride Is Changed",
        "body": "Hi {first_name},\n\nYour ride has been changed as asked. {change}\n\n{change_money}\n\n{summary}\n\n"
                "Your trip page always shows the ride as it stands now: {trip_url}" + _SIGN,
    },
    "change_proposed": {
        "subject": "A change to your ride to confirm — {ref}",
        "heading": "A Change to Confirm",
        "body": "Hi {first_name},\n\nAs we discussed, here is the change to your ride for you to confirm: {change}\n\n"
                "{change_price}\n\nNothing changes until you confirm it on your trip page, by {confirm_by}:\n"
                "{change_url}\n\n{summary}" + _SIGN,
    },
    "change_not_applied": {
        "subject": "Your change couldn't be made — refunded — {ref}",
        "heading": "Your Change Couldn’t Be Made",
        "body": "Hi {first_name},\n\nYour payment of {payment} for a change to your ride reached us after the change "
                "could no longer be made ({change}), so we have refunded it in full. {refund_timing}\n\nYour ride as "
                "it stands now:\n\n{summary}\n\nTo change it, open your trip page and look at the change again, or "
                "call us: {trip_url}" + _SIGN,
    },
    "owner_new_request": {
        "subject": "New request {ref} — {pickup}",
        "heading": "New Request",
        "body": "{summary}\n\nRider: {rider}\nFlight: {flight}\nNotes: {notes}\nReview flag: {review_flag}\n"
                "Park:      {lot}\n\nApprove or decline: {admin_url}\n",
    },
    "owner_confirmed": {
        "subject": "Confirmed and paid: {ref} — {pickup}",
        "heading": "Confirmed and Paid",
        "body": "{summary}\nPaid:      {paid}\nPark:      {lot}\n\nRider: {rider}\nFlight: {flight}\nNotes: {notes}\n"
                "Check: {review_flag}\n\nNothing to approve: it is on your calendar. {admin_url}\n",
    },
    "owner_cancelled": {
        "subject": "Rider cancelled {ref} — {pickup}",
        "heading": "Rider Cancelled",
        "body": "{summary}\n\nRider: {rider}\nReason: {cancel_reason}\n\n{refund_line}\nThe time is free again on "
                "your calendar.\n",
    },
    "owner_ride_changed": {
        "subject": "Ride changed: {ref} — {pickup}",
        "heading": "Ride Changed",
        "body": "{change}\nFare: {old_fare} → {new_fare}. {money_moved}.\n\n{summary}\nPark:      {lot}\n\n"
                "Rider: {rider}\nYour calendar now holds this trip until about {calendar_until} (a cautious estimate "
                "of when the drop-off is done). {admin_url}\n",
    },
    "inquiry": {
        "subject": "New {inquiry_kind} from {email}",
        "heading": "New Message",
        "body": "From: {name} · {email} · {phone}\n\n{message}\n\nReply directly to the rider. — {brand_short} "
                "website\n",
    },
    "stars_code": {
        "subject": "Your code for {stars_name}: {code}",
        "heading": "Your Code",
        "body": "Hi {first_name},\n\nYour code is {code}. Enter it where you are reserving to use your Stars. It works "
                "once, for the next {code_minutes} minutes.\n\nIf you didn't ask for it, you can ignore this email: "
                "nothing changes without the code." + _SIGN,
    },
    "stars_link": {
        "subject": "Your {stars_name}",
        "heading": "Your {stars_name}",
        "body": "Hi {first_name},\n\nHere is the link to your {stars_name}: your balance, your status and your "
                "referral link.\n{stars_url}\n\nIt works for {link_days} days. If you didn't ask for it, you can "
                "ignore this email." + _SIGN,
    },
    "stars_expiry_reminder": {
        "subject": "Your {stars_name} expire on {expiry_short}",
        "heading": "Your Stars Expire Soon",
        "body": "Hi {first_name},\n\nA reminder that your {balance} expire on {expiry_date}, as it will soon be a year "
                "since your last ride with us. Your next completed ride keeps them, and every Star you hold can go "
                "towards it.\n\nReserve: {site_url}\nYour Stars: {stars_url}" + _SIGN,
    },
    "stars_referral": {
        "subject": "A friend rode with us — {earned} for you",
        "heading": "Thank You for the Referral",
        "body": "Hi {first_name},\n\nA friend you referred has ridden with {brand_short}. Thank you: you earned "
                "{earned}.\nYour balance: {balance}.\n\nYour Stars: {stars_url}" + _SIGN,
    },
}
