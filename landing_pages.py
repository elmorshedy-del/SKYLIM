"""
Copy for the search landing pages — one page per real search intent — and for the Pricing and FAQ pages the
menu opens (MENU_PAGES, at the end).

Business facts (places, prices, policy, vehicle) still come from data.py; this file
holds only the words on each page and the searches it answers.

Price tokens are filled from the live cost model at build time, so copy can never
drift from what the booking engine charges:
    {ewr>manhattan}   "from" price for that journey ("a price on request" if not instantly priced)
    {hourly}          hourly rate          {hourly_min}  minimum hours
    {hourly_today}    "$150 per hour until January 31, 2027 (regularly $170)"; the rate alone with no offer running
    {offer_line}      the introductory offer in a sentence, after regular prices; nothing with no offer running
    {airport_wait}    minutes of waiting included at airport pickups

Rules (tested in tests/test_seo.py):
  * every journey listed in "routes" must be one the authority rules let us sell online
  * the primary search phrase appears in the title, the H1 and the description —
    and is never repeated so often that it reads unnaturally (Google spam policies)
  * brand voice: none of data.VOICE's banned words
  * "searches" records the target queries and their measured US monthly volume
    (Ubersuggest, 2026-11-21) for docs/SEO-PLAN.md; it is never written into the page
"""

AIRPORTS = {
    "path": "/airport-transfers",
    "parent": None,
    "crumb": "Airport transfers",
    "link": "Airport car service",
    "title": "Airport Car Service — Newark, JFK, LaGuardia & Teterboro",
    "description": "Airport car service in a Cadillac Escalade for Newark, JFK, LaGuardia, Teterboro and four more "
                   "airports. Met inside, flight followed, tolls and gratuity included.",
    "primary": "airport car service",
    "serves": ["ewr", "jfk", "lga", "teb", "mmu", "hpn", "phl"],
    "searches": [("airport car service newark airport", 1600), ("car service at jfk airport", 880),
                 ("laguardia airport car service", 1300)],
    "eyebrow": "Airports & Private Aviation",
    "h1": "Airport Car Service for New York and New Jersey.",
    "lede": "Seven airports, one standard. Your chauffeur follows your flight, meets you inside and carries "
            "every bag to a Cadillac Escalade — with tolls, parking and gratuity already in the price.",
    "points": ["{airport_wait} minutes of waiting included", "Flight or tail number followed",
               "Met inside, not at the curb"],
    "preset": ("", "ewr"),
    "airports": [
        ("ewr", "/airport-transfers/newark", "Terminals A, B and C. Often the quickest airport from Midtown.",
         ("manhattan", "ewr")),
        ("jfk", "/airport-transfers/jfk", "Every terminal. The region's main international gateway.",
         ("bergen", "jfk")),
        ("lga", "/airport-transfers/laguardia", "Terminals B and C. Mostly domestic, closest to Midtown.",
         ("bergen", "lga")),
        ("teb", "/airport-transfers/teterboro", "Private aviation, about twelve miles from Midtown.",
         ("teb", "manhattan")),
        ("mmu", None, "Private aviation in the heart of Morris County.", ("manhattan", "mmu")),
        ("hpn", None, "Westchester County Airport, for commercial and private flights.", ("manhattan", "hpn")),
        ("phl", None, "Philadelphia International, for South Jersey and beyond.", ("manhattan", "phl")),
    ],
    "routes": [],
    "sections": [
        ("What Every Airport Journey Includes", [
            "Your flight number tells your chauffeur when you actually land, not when you were scheduled to. "
            "{airport_wait} minutes of waiting are part of every airport pickup — time for the aircraft, passport "
            "control and baggage — and the airport parking is ours to pay.",
            "Departures are planned the other way round: we work back from your flight and the traffic at that hour, "
            "and offer only times we can keep.",
        ]),
    ],
    "steps": [],
    "faqs": [
        ("Which airports do you serve?",
         "Newark, JFK and LaGuardia; Teterboro, Morristown and Westchester for private and business aviation; and "
         "Philadelphia International. The form above prices your exact journey."),
        ("Is waiting time included at the airport?",
         "Yes. {airport_wait} minutes of waiting and the airport parking are included in every airport pickup."),
        ("Do you meet me inside the terminal?",
         "Yes. Your chauffeur waits in the arrivals hall near baggage claim, or at your FBO for private flights. "
         "Your trip page shows their name, the vehicle and its plate."),
    ],
    "related": ["/airport-transfers/newark", "/airport-transfers/jfk", "/airport-transfers/laguardia",
                "/airport-transfers/teterboro"],
}

NEWARK = {
    "path": "/airport-transfers/newark",
    "parent": "/airport-transfers",
    "crumb": "Newark (EWR)",
    "link": "Newark Airport car service",
    "title": "Newark Airport Car Service — EWR to NYC & New Jersey",
    "description": "Newark Airport car service in a Cadillac Escalade, to and from Manhattan and all of New York "
                   "City. Met at baggage claim, flight followed, tolls and gratuity included.",
    "primary": "newark airport car service",
    "serves": ["ewr"],
    "searches": [("car service nyc to ewr", 2400), ("car service at newark airport", 1900),
                 ("airport car service newark airport", 1600), ("nj car service to newark airport", 1300),
                 ("newark airport town car service", 1000), ("ewr limo service nj", 1000),
                 ("car service from newark airport", 880), ("newark airport limo service nj", 720),
                 ("car service from newark airport to manhattan", 210), ("newark airport to manhattan", 5400)],
    "eyebrow": "Newark Liberty International · EWR",
    "h1": "Newark Airport Car Service, Met at Baggage Claim.",
    "lede": "Your chauffeur follows your flight, waits in the arrivals hall at Terminal A, B or C and carries your "
            "bags to a Cadillac Escalade. Manhattan, Brooklyn or anywhere in New York City, with the tunnel, "
            "the congestion charge and gratuity already in the price.",
    "points": ["{airport_wait} minutes of waiting included", "Flight monitoring",
               "Up to 6 guests and their luggage"],
    "preset": ("ewr", ""),
    "routes": [("ewr", "manhattan"), ("manhattan", "ewr"), ("ewr", "brooklyn"), ("brooklyn", "ewr"),
               ("ewr", "queens"), ("queens", "ewr"), ("staten", "ewr"), ("bronx", "ewr")],
    "routes_h2": "All-Inclusive Prices, Newark and New York City.",
    "sections": [
        ("Newark Airport to Manhattan", [
            "Newark is often the quickest way into Manhattan from the air, but the Hudson decides the journey. By "
            "car it is typically 30 to 60 minutes to Midtown, longer at the evening peak. Your price already "
            "includes the tunnel toll and Manhattan's congestion charge, so the traffic is our concern, not "
            "your bill.",
            "The honest comparison: AirTrain and a train to Penn Station costs least, with a change and your bags "
            "to manage. A taxi or ride-hail from the curb varies with the hour and the queue. A private chauffeur "
            "makes sense when you have luggage, are travelling together, land late, or want to work on the way — "
            "booked ahead, met inside, one price, door to door.",
        ]),
    ],
    "steps_h2": "How Your Newark Pickup Works.",
    "steps": [
        ("We Follow Your Flight", "Add your flight number when you reserve. Your chauffeur watches it "
                                  "on the day and times the pickup to your actual landing."),
        ("Met in Arrivals", "Your chauffeur waits near baggage claim in your terminal. Your trip page shows "
                            "when they are in position."),
        ("Bags Handled", "Every bag carried to the car, parked a short walk away."),
        ("Straight to Your Door", "Tolls, tunnel and congestion charge are already in your price."),
    ],
    "faqs": [
        ("How much is a car service from Newark Airport to Manhattan?",
         "From {ewr>manhattan} one way, all-inclusive: tolls, Manhattan's congestion charge, airport parking and "
         "gratuity. Manhattan to Newark is from {manhattan>ewr}. Check your fare and pickup time before confirming your reservation."),
        ("How long will my chauffeur wait if my flight is late?",
         "{airport_wait} minutes of waiting are included at the airport. Because we follow your flight number, a "
         "delay moves your pickup with it whenever the calendar allows, and your trip page always shows the "
         "current plan."),
        ("Where exactly do we meet at Newark?",
         "Inside the arrivals hall of your terminal — A, B or C — near baggage claim. Before pickup, your trip page "
         "shows your chauffeur's name, the vehicle and its plate."),
        ("Do you serve Newark Airport from Brooklyn and Queens?",
         "Yes — from {brooklyn>ewr} from Brooklyn and {queens>ewr} from Queens, one way and all-inclusive. "
         "New Jersey is priced the same way: from {morris>ewr} from Morris County and {mercer>ewr} from Mercer "
         "County."),
        ("Is it a town car or a limousine?",
         "Neither. Every journey is in a Cadillac Escalade with second-row captain's chairs, a panoramic sunroof "
         "and onboard Wi-Fi — the room of an SUV with the composure of a town car."),
    ],
    "related": ["/airport-transfers/jfk", "/airport-transfers/laguardia", "/airport-transfers/teterboro",
                "/nj-limo-service", "/nyc-chauffeur-service"],
}

JFK = {
    "path": "/airport-transfers/jfk",
    "parent": "/airport-transfers",
    "crumb": "JFK",
    "link": "JFK Airport car service",
    "title": "JFK Airport Car Service — Manhattan and New Jersey",
    "description": "JFK Airport car service in a Cadillac Escalade to and from Manhattan, Brooklyn, Long Island and "
                   "New Jersey. Met in arrivals, flight followed, tolls and gratuity included.",
    "primary": "jfk airport car service",
    "serves": ["jfk"],
    "searches": [("car service at jfk airport", 880), ("jfk airport car service", 720),
                 ("car service from jfk to manhattan", 720), ("car service nyc to jfk", 720),
                 ("jfk airport limousine service", 590)],
    "eyebrow": "John F. Kennedy International · JFK",
    "h1": "JFK Airport Car Service, From Manhattan or New Jersey.",
    "lede": "From a Midtown lobby, a Brooklyn brownstone or a house in Bergen County to any JFK terminal, and back. "
            "It can be the longest airport journey in the region, so the cabin matters: captain's chairs, Wi-Fi "
            "and quiet for calls, with every toll and the gratuity in the price.",
    "points": ["Every JFK terminal", "Flight monitoring", "{airport_wait} minutes of waiting included"],
    "preset": ("", "jfk"),
    "routes": [("manhattan", "jfk"), ("jfk", "manhattan"), ("brooklyn", "jfk"), ("nassau", "jfk"),
               ("bergen", "jfk"), ("hudson", "jfk"), ("essex", "jfk"), ("westchester", "jfk")],
    "routes_h2": "All-Inclusive Prices to and From JFK.",
    "sections": [
        ("Planning the Drive to JFK", [
            "From North Jersey, allow 60 to 90 minutes outside rush hour, and more on Friday afternoons or the day "
            "before a holiday. We build that margin into the pickup time we offer — and into the price, which "
            "does not change if the Van Wyck does.",
            "From Midtown it is usually 45 to 75 minutes, depending on the hour and the Van Wyck. Tell us your "
            "flight and we suggest a pickup time with the margin already in it.",
        ]),
    ],
    "steps_h2": "How Your JFK Journey Works.",
    "steps": [
        ("Timed to Your Flight", "Tell us your flight; we suggest a pickup time with the traffic "
                                 "built in, or follow your arrival on the day."),
        ("Met in Arrivals", "Your chauffeur waits in the arrivals hall of your terminal, near baggage claim."),
        ("Work on the Way", "Captain's chairs, Wi-Fi and fast charging for the longest airport run in "
                            "the region."),
        ("One Price", "Bridges, tolls and gratuity included. The quote is the receipt."),
    ],
    "faqs": [
        ("How much is a car service from Manhattan to JFK?",
         "From {manhattan>jfk} one way, all-inclusive: tolls, airport parking and gratuity. JFK to Manhattan is "
         "from {jfk>manhattan}. Use the reservation form to check the fare and availability for your journey."),
        ("How much is a car service from New Jersey to JFK?",
         "From {hudson>jfk} from Hudson County and {bergen>jfk} from Bergen County, one way and all-inclusive."),
        ("Which JFK terminals do you serve?",
         "All of them. Add your airline and flight number when you reserve and your chauffeur meets you at the "
         "right terminal."),
        ("How early should I leave for JFK?",
         "Your airline's guidance comes first; many travellers aim to arrive two hours before a domestic flight "
         "and three before an international one. Tell us your flight and we will suggest a pickup time with the "
         "traffic built in."),
    ],
    "related": ["/airport-transfers/newark", "/airport-transfers/laguardia", "/airport-transfers/teterboro",
                "/nj-limo-service"],
}

LAGUARDIA = {
    "path": "/airport-transfers/laguardia",
    "parent": "/airport-transfers",
    "crumb": "LaGuardia",
    "link": "LaGuardia Airport car service",
    "title": "LaGuardia Airport Car Service — Manhattan and NJ",
    "description": "LaGuardia Airport car service in a Cadillac Escalade, to and from Manhattan, Brooklyn and New "
                   "Jersey. Meet-and-greet at Terminals B and C; tolls and gratuity included.",
    "primary": "laguardia airport car service",
    "serves": ["lga"],
    "searches": [("car service nyc laguardia airport", 1900), ("car service from laguardia airport", 1600),
                 ("laguardia airport car service", 1300), ("laguardia airport car service to manhattan", 390)],
    "eyebrow": "LaGuardia · LGA",
    "h1": "LaGuardia Airport Car Service, From the City or New Jersey.",
    "lede": "The closest airport to Midtown, and the most unpredictable to reach. We plan the route and the "
            "timing, follow your flight, and meet you inside — with both crossings and the gratuity in the price.",
    "points": ["Terminals B and C", "Flight monitoring", "{airport_wait} minutes of waiting included"],
    "preset": ("", "lga"),
    "routes": [("manhattan", "lga"), ("lga", "manhattan"), ("brooklyn", "lga"), ("hudson", "lga"),
               ("bergen", "lga"), ("essex", "lga"), ("fairfield", "lga"), ("lga", "bergen")],
    "routes_h2": "All-Inclusive Prices to and From LaGuardia.",
    "sections": [
        ("Timing LaGuardia", [
            "From Midtown, LaGuardia can be twenty-five minutes or well over an hour, depending on the hour and "
            "the bridges. Tell us your flight and we suggest a pickup time with the margin already built in.",
            "From New Jersey or Fairfield County, the price above is the price you pay: both crossings, airport "
            "parking and gratuity included.",
        ]),
    ],
    "steps_h2": "How Your LaGuardia Pickup Works.",
    "steps": [
        ("We Follow Your Flight", "Add your flight number; your pickup is timed to your actual landing."),
        ("Met Inside", "Your chauffeur waits in the arrivals area of Terminal B or C, near baggage "
                       "claim."),
        ("Bags Handled", "Every bag carried to the car."),
        ("Home Across the River", "Both crossings and the gratuity are already in your price."),
    ],
    "faqs": [
        ("How much is a car service from LaGuardia to New Jersey?",
         "From {lga>hudson} to Hudson County and {lga>bergen} to Bergen County, one way and all-inclusive. New "
         "Jersey to LaGuardia is from {hudson>lga}. Use the reservation form to check your fare."),
        ("Where do you meet me at LaGuardia?",
         "In the arrivals area of your terminal, near baggage claim. Your trip page shows your chauffeur's name, "
         "the vehicle and its plate, and when they are in position."),
        ("How much is a car from Manhattan to LaGuardia?",
         "From {manhattan>lga} one way, all-inclusive. LaGuardia to Manhattan is from {lga>manhattan}."),
    ],
    "related": ["/airport-transfers/newark", "/airport-transfers/jfk", "/airport-transfers/teterboro",
                "/nj-limo-service"],
}

TETERBORO = {
    "path": "/airport-transfers/teterboro",
    "parent": "/airport-transfers",
    "crumb": "Teterboro (TEB)",
    "link": "Teterboro car service",
    "title": "Teterboro Car Service — Private Aviation Chauffeur",
    "description": "Teterboro car service for private flights: a Cadillac Escalade at your FBO, timed to your tail "
                   "number, to Manhattan and the rest of New York City. All-inclusive.",
    "primary": "teterboro car service",
    "serves": ["teb"],
    "searches": [("teterboro airport car service", None), ("car service teterboro airport", None),
                 ("teterboro car service", None)],          # autocomplete-confirmed; volume not available
    "eyebrow": "Teterboro · TEB",
    "h1": "Teterboro Car Service, Timed to Your Tail Number.",
    "lede": "Private flights keep their own schedule. Give us your tail number and FBO; your chauffeur follows "
            "the flight and is waiting when the door opens. Midtown is about twelve miles away, and your price "
            "already includes the tunnel and the congestion charge.",
    "points": ["Any Teterboro FBO", "Tail number followed", "Manhattan and all of New York City"],
    "preset": ("teb", "manhattan"),
    "routes": [("teb", "manhattan"), ("manhattan", "teb"), ("teb", "brooklyn"), ("brooklyn", "teb"),
               ("teb", "queens"), ("mmu", "manhattan"), ("manhattan", "mmu"), ("manhattan", "hpn")],
    "routes_h2": "All-Inclusive Prices, to and From Teterboro.",
    "sections": [
        ("Also Morristown and Westchester", [
            "The same service runs between Manhattan and Morristown (MMU) or Westchester County (HPN). Choose "
            "either airport in the form above and add your tail number when you reserve.",
        ]),
    ],
    "steps_h2": "How Your Teterboro Pickup Works.",
    "steps": [
        ("Send the Tail Number", "Add your tail number and FBO when you reserve."),
        ("We Follow the Flight", "Your chauffeur watches the flight and adjusts to your actual arrival."),
        ("Waiting at the FBO", "At the FBO's door — or planeside, where the FBO permits it."),
        ("Straight to Manhattan", "Tunnel, tolls and congestion charge already in your price."),
    ],
    "faqs": [
        ("How much is a car service from Teterboro to Manhattan?",
         "From {teb>manhattan} one way, all-inclusive: tunnel toll, Manhattan's congestion charge and gratuity. "
         "Manhattan to Teterboro is from {manhattan>teb}."),
        ("Do you meet the aircraft planeside?",
         "Where the FBO permits it, yes. Otherwise your chauffeur waits at the FBO's front door."),
        ("What if our departure time changes?",
         "Private schedules move. Tell us as soon as it changes; we adjust whenever the calendar allows, and your "
         "trip page always shows the current plan."),
        ("Can you collect us from Morristown or Westchester instead?",
         "Yes, for the city: Morristown to Manhattan is from {mmu>manhattan}. Both airports are in the booking "
         "form, with the same service and all-inclusive pricing."),
    ],
    "related": ["/airport-transfers/newark", "/nyc-chauffeur-service", "/nj-limo-service",
                "/airport-transfers"],
}

NYC = {
    "path": "/nyc-chauffeur-service",
    "parent": None,
    "crumb": "New York City",
    "link": "Chauffeur service in New York City",
    "title": "Chauffeur Service NYC — Private Black Car",
    "description": "Reserve a Cadillac Escalade chauffeur service in NYC for hourly travel, executive meetings "
                   "and fixed-price JFK, LaGuardia, Newark or Teterboro transfers.",
    "primary": "chauffeur service",
    "serves": ["city:New York City", "state:New Jersey"],
    "searches": [("chauffeur service new york city", 8100), ("chauffeur service nyc", 6600),
                 ("car service nyc", 6600), ("limo service new york city", 5400), ("limo service nyc", 4400),
                 ("black car service nyc", 1300), ("luxury chauffeur service nyc", 720),
                 ("private chauffeur service nyc", 390), ("nyc executive limo service", 480)],
    "eyebrow": "New York City",
    "h1": "New York City Chauffeur Service",
    "lede": "Travel through New York in a Cadillac Escalade with a professional chauffeur. Reserve a fixed-price "
            "journey to the airport or keep your chauffeur for a day of meetings, appointments and evenings out.",
    "points": ["{hourly_today}", "JFK, LaGuardia, Newark and Teterboro", "Gratuity always included"],
    "preset": ("manhattan", "ewr"),
    "routes": [("manhattan", "jfk"), ("manhattan", "lga"), ("manhattan", "ewr"), ("manhattan", "teb"),
               ("manhattan", "brooklyn"), ("brooklyn", "jfk"), ("hudson", "manhattan"), ("manhattan", "philadelphia")],
    "routes_h2": "All-Inclusive NYC Chauffeur Rates.",
    "sections": [
        ("Private Car Service in NYC", [
            "From Midtown and the Financial District to Brooklyn and the other boroughs, Celeste offers a "
            "pre-booked black car and limo service throughout the city. Every reservation includes a Cadillac Escalade "
            "with seating for up to six guests.",
        ]),
    ],
    "service_choices": [
        ("Airport Transfers", "Travel to JFK, LaGuardia, Newark or Teterboro. Your flight is monitored, your bags are "
            "handled, and pickups are coordinated with your arrival.", "airport", "/airport-transfers", "Explore airport transfers"),
        ("Hourly Chauffeur Service", "For roadshows, back-to-back meetings, client dinners and Broadway evenings. "
            "Keep the same chauffeur and vehicle throughout your itinerary.", "hourly", "#reserve", "Reserve by the hour"),
        ("Point-to-Point Travel", "From Manhattan to Brooklyn, across the Hudson or onward to Philadelphia. "
            "Book a single journey with the fare confirmed before you travel.", "transfer", "#reserve", "Check your fare"),
    ],
    "steps_h2": "A Chauffeur by the Hour.",
    "steps": [
        ("Reserve the Hours", "{hourly_today}. {hourly_min}-hour minimum, gratuity included."),
        ("Your Chauffeur Stays Close", "Between meetings the car waits nearby, ready when you are."),
        ("Change Plans Freely", "Add a stop or move a meeting within your reserved hours without changing the fare."),
        ("Work in Between", "Individual captain's chairs, onboard Wi-Fi and a quiet cabin for calls."),
    ],
    "faqs": [
        ("How much is a chauffeur service in NYC by the hour?",
         "{hourly_today}, with a {hourly_min}-hour minimum and gratuity included."),
        ("Is this a black car service?",
         "Yes. Celeste provides pre-arranged, professionally chauffeured black car service in a Cadillac Escalade, "
         "not an on-demand ride-hail or a stretch limo."),
        ("Can you drive me around Manhattan all day?",
         "Yes. Reserve hourly service for a multi-stop itinerary. Your chauffeur remains available between "
         "appointments, so there is no need to book each trip separately."),
        ("How much is a car service from Manhattan to the airport?",
         "Regular one-way fares start at {manhattan>jfk} to JFK, {manhattan>lga} to LaGuardia, "
         "{manhattan>ewr} to Newark and {manhattan>teb} to Teterboro, all-inclusive. {offer_line}"),
    ],
    "related": ["/airport-transfers/jfk", "/airport-transfers/laguardia", "/airport-transfers/newark",
                "/airport-transfers/teterboro", "/nj-limo-service", "/airport-transfers"],
}

NEW_JERSEY = {
    "path": "/nj-limo-service",
    "parent": None,
    "crumb": "New Jersey",
    "link": "New Jersey limo service",
    "title": "Limo Service NJ — Cadillac Escalade Chauffeur",
    "description": "New Jersey limo service in a Cadillac Escalade, not a stretch: from every county to Newark, "
                   "Manhattan, JFK and LaGuardia. Tolls, congestion charge and gratuity included.",
    "primary": "limo service",
    "serves": ["state:New Jersey"],
    "searches": [("limo service in nj", 1600), ("limo service nj", 1300), ("limo service new jersey", 1300),
                 ("car service nj", 1000), ("car service new jersey", 720), ("car service jersey city nj", 170),
                 ("car service hoboken nj", 110), ("limo service in princeton nj", 110)],
    "eyebrow": "New Jersey",
    "h1": "New Jersey Limo Service, in a Cadillac Escalade.",
    "lede": "Not a stretch limousine — a Cadillac Escalade with captain's chairs, Wi-Fi and a panoramic sunroof, "
            "driven by a professional chauffeur. From every county to Newark Airport, or into Manhattan, Brooklyn, "
            "JFK or LaGuardia, with tolls, the congestion charge and gratuity in the price.",
    "points": ["Every New Jersey county", "Newark, Manhattan, JFK and LaGuardia", "Up to 6 guests"],
    "preset": ("", "ewr"),
    "routes": [("hudson", "manhattan"), ("bergen", "manhattan"), ("essex", "manhattan"), ("morris", "manhattan"),
               ("essex", "jfk"), ("bergen", "lga"), ("monmouth", "manhattan"), ("mercer", "manhattan")],
    "routes_h2": "All-Inclusive Prices, New Jersey to the City.",
    "sections": [
        ("Car Service Across New Jersey", [
            "Whether you start in Jersey City or Hoboken, Montclair, Morristown, Summit or Princeton, each journey is "
            "priced by its own road miles — so a short run into Midtown costs what it should, and a long "
            "one to JFK is quoted before you go. Journeys within New Jersey, such as home to Newark Airport, are "
            "priced the same way.",
            "In New Jersey, limo, car service and chauffeur are used interchangeably. What matters is what "
            "arrives: a Cadillac Escalade, a professional chauffeur and a price that already includes tolls and "
            "gratuity.",
        ]),
    ],
    "steps": [],
    "faqs": [
        ("Do you serve all of New Jersey?",
         "Yes, from Bergen to Cape May, to Newark Airport and into New York City — Manhattan, Brooklyn, JFK and "
         "LaGuardia — priced instantly. Morris County to Newark Airport, for example, is from {morris>ewr}, "
         "all-inclusive."),
        ("How much is a limo from North Jersey to Manhattan?",
         "From {hudson>manhattan} from Hudson County and {bergen>manhattan} from Bergen County, one way and "
         "all-inclusive. Use the reservation form to check your fare."),
        ("Do you offer stretch limousines or party buses?",
         "No. Every journey is in a Cadillac Escalade for up to six guests. For a larger party, ask — we will tell "
         "you honestly whether we can help."),
        ("Can I reserve for a wedding?",
         "Yes, for the couple or the family — reserve by the hour. We do not run guest shuttles."),
    ],
    "related": ["/airport-transfers/newark", "/airport-transfers/jfk", "/airport-transfers/laguardia",
                "/nyc-chauffeur-service"],
}

PAGES = [AIRPORTS, NEWARK, JFK, LAGUARDIA, TETERBORO, NYC, NEW_JERSEY]
BY_PATH = {p["path"]: p for p in PAGES}


# Pricing and the FAQ are pages of their own, opened from the menu and the footer on every page; the home page
# links to them rather than repeating them. What they show is the site's own (the fares and data.FAQS, laid out
# in marketing/landing.py); only the words that frame it live here. Same search rules as above.
PRICING = {
    "path": "/pricing",
    "parent": None,
    "crumb": "Pricing",
    "link": "Pricing",
    "title": "Pricing — All-Inclusive Chauffeur Fares",
    "description": "Know your fare before you book: a Cadillac Escalade by the hour or by the journey across the "
                   "tri-state area, with tolls, congestion charges and gratuity included.",
    "primary": "fare",
    "eyebrow": "Pricing",
    "h1": "Know Your Fare Before You Book.",
}

FAQ = {
    "path": "/faq",
    "parent": None,
    "crumb": "FAQ",
    "link": "Frequently asked questions",
    "title": "Questions Before You Reserve — Chauffeur Service FAQ",
    "description": "Before you reserve: where we operate, what the price includes, the car and its luggage space, "
                   "child seats, flight delays, paying online and cancellation.",
    "primary": "before you reserve",
    "eyebrow": "Questions",
    "h1": "Before You Reserve.",
}

MENU_PAGES = [PRICING, FAQ]
