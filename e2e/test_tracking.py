"""Sharing the trip and following the car, end to end.

How a position reaches the site — the chauffeur's phone (the Traccar Client app, in every way it can send) and
the car's own tracker (forwarded by a Traccar server) — which reports are kept and which refused, the live map on
the rider's trip page, the link a rider shares with someone meeting the car from the day it is made to the end of
the trip, and what is kept or deleted afterwards. test_trip_day.py tells the trip day itself.

Jordan's trip: Bergen County to JFK, Wed Nov 25 2026 at 6:30 AM ET, paid. Sam is meeting the car.
"""
from __future__ import annotations

from datetime import timedelta

from playwright.sync_api import expect

from app.config import LOCAL_TZ, get_settings
from app.web import deps
from e2e.stage import JORDAN, OWNER_EMAIL, PRIYA, SAM, Person
from e2e.test_trip_day import HACKENSACK, ON_THE_WAY, VAN_WYCK, _paid_trip, _token

NEARBY = (HACKENSACK[0] + 0.002, HACKENSACK[1])         # some 200 m on: still in the map's view
# What a shared link's map may be told: the trip's progress and the car's position, nothing about the people.
SHARED_FIELDS = {"status", "status_label", "available", "lat", "lon", "accuracy_m", "heading", "reported_at",
                 "age_seconds", "stale", "message"}
# A phone's share sheet, as iPhones have it (the test browser has none): it records what the page offered.
SHARE_SHEET = """window.__shareSheet = [];
Object.defineProperty(navigator, 'share', {configurable: true,
  value: d => { window.__shareSheet.push({title: d.title, url: d.url}); return Promise.resolve(); }});"""


# ====================================================================== the two sources of positions
def _phone_id() -> str:
    return get_settings().tracker_phone_id


def _unix(stage, seconds: float = 0) -> int:
    return int((stage.clock.now() + timedelta(seconds=seconds)).timestamp())


def _iso(stage, seconds: float = 0) -> str:
    return (stage.clock.now() + timedelta(seconds=seconds)).isoformat()


def phone(stage, via: str = "form", raw: str | None = None, **fields) -> tuple[int, str]:
    """A report from the chauffeur's phone, as the Traccar Client app sends it: form fields (as it ships), the
    fields in the web address, or JSON (older versions)."""
    deps.limiter.reset()
    if raw is not None:
        r = stage.http.post("/api/tracking/osmand", content=raw, headers={"Content-Type": "application/json"})
    elif via == "form":
        r = stage.http.post("/api/tracking/osmand", data=fields)
    elif via == "url":
        r = stage.http.get("/api/tracking/osmand", params=fields)
    else:
        r = stage.http.post("/api/tracking/osmand", json=fields)
    return r.status_code, r.text


def car(stage, lat: float | None = None, lon: float | None = None, *, at=None, valid: bool = True,
        password: str | None = "right", device: str | None = None, body=None) -> tuple[int, dict | str]:
    """A report from the car's own tracker, forwarded by a Traccar server as production receives it."""
    deps.limiter.reset()
    s = get_settings()
    headers = {} if password is None else {
        "Authorization": f"Bearer {s.traccar_forward_token if password == 'right' else password}"}
    if body is None:
        body = {"device": {"uniqueId": device or s.tracker_vehicle_id},
                "position": {"latitude": lat, "longitude": lon, "valid": valid, "accuracy": 6, "speed": 20,
                             "course": 90, "fixTime": (at or stage.clock.now()).isoformat()}}
    if isinstance(body, str):
        r = stage.http.post("/api/tracking/traccar", content=body,
                            headers={**headers, "Content-Type": "application/json"})
    else:
        r = stage.http.post("/api/tracking/traccar", json=body, headers=headers)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def kept(stage, b: dict) -> list[dict]:
    """The positions the site holds for a trip, oldest received first."""
    return stage.all("SELECT lat, lon, speed_mps, heading, accuracy_m, reported_at FROM positions "
                     "WHERE booking_id = %s ORDER BY received_at, reported_at", b["id"])


def rider_view(stage, token: str) -> dict:
    deps.limiter.reset()
    return stage.http.get(f"/api/trips/{token}/position").json()


def shows(view: dict, lat: float, lon: float) -> bool:
    return bool(view.get("available")) and (view["lat"], view["lon"]) == (round(lat, 5), round(lon, 5))


def set_off(story, b: dict, at: str = "2026-11-25T05:40"):
    owner = story.owner()
    story.stage.at(at)
    assert owner.advance(b, "I’m setting off — En route") == f"{b['ref']}: en route."
    return owner


# ====================================================================== the map
def car_on_map(rider) -> dict | None:
    """Where the car sits on the map: its offset from the map's middle in screen pixels, and whether it is in
    view (None: no car on the map)."""
    return rider.page.evaluate("""() => {
      const m = document.querySelector('#map .leaflet-marker-icon'), map = document.querySelector('#map');
      if (!m) return null;
      const a = m.getBoundingClientRect(), b = map.getBoundingClientRect();
      const x = a.x + a.width / 2, y = a.y + a.height / 2;
      return {dx: x - (b.x + b.width / 2), dy: y - (b.y + b.height / 2),
              inView: x >= b.x && x <= b.right && y >= b.y && y <= b.bottom,
              stale: !!m.querySelector('.car-mk.stale')};
    }""")


def settled(rider) -> dict | None:
    """The car's place once the map has stopped gliding (it animates when it zooms or moves)."""
    last = None
    for _ in range(50):
        now = car_on_map(rider)
        if now and last and abs(now["dx"] - last["dx"]) < 0.5 and abs(now["dy"] - last["dy"]) < 0.5:
            return now
        last = now
        rider.page.wait_for_timeout(100)
    return last


def age_line(rider, words: str) -> str:
    """Wait for the 'Updated … ago' line to read `words` (it counts every second, by the page's clock)."""
    el = rider.page.locator("#pos-age")
    expect(el).to_have_text(words)
    return el.inner_text()


def check_nothing_private(story, viewer, share_token: str, b: dict) -> None:
    """Neither the shared page (what it shows, and its source) nor the data its map reads carries anything
    about the people or the trip beyond its progress and the car's position; nothing of it may be kept by a
    browser or indexed."""
    stage = story.stage
    private = [JORDAN.name, JORDAN.phone, JORDAN.email, b["ref"], _token(story, b), "Prospect Ave", "Hackensack",
               "Terminal 4", "JFK", "$"]
    shown, source = viewer.text("body"), viewer.page.content()
    for word in private:
        assert word not in shown, f"the shared page shows {word!r}"
        assert word not in source, f"the shared page's source carries {word!r}"
    page = stage.http.get(f"/s/{share_token}")
    deps.limiter.reset()
    data = stage.http.get(f"/api/share/{share_token}/position")
    for r in (page, data):
        assert r.headers.get("cache-control") == "no-store", f"{r.url} may be kept by a browser"
        assert "noindex" in r.headers.get("x-robots-tag", ""), f"{r.url} may be indexed"
    assert set(data.json()) <= SHARED_FIELDS, f"the shared map is told more than it needs: {set(data.json()) - SHARED_FIELDS}"
    for word in private:
        assert word not in data.text, f"the shared map's data carries {word!r}"


# ====================================================================== stories
def test_the_chauffeurs_phone_feeds_the_map(story):
    """The chauffeur's phone runs the Traccar Client app. Every way the app can send a position is understood:
    form fields (speed in knots, Unix time), the fields in a web address, the JSON of older versions (speed in
    metres a second), a batch sent after the phone was out of signal (the newest wins) and a single 'location'
    field. Jordan's map shows the newest each time. A phone that isn't the chauffeur's is turned away, and the
    owner's dashboard shows when each source last reported."""
    stage = story.stage
    jordan, b = _paid_trip(story)
    token = _token(story, b)
    owner = set_off(story, b)
    jordan.open(stage.trip_url(b))
    assert jordan.wait_for_map("Waiting for location")

    # the app as it ships: form fields, speed in knots, Unix time
    assert phone(stage, id=_phone_id(), lat=40.8700, lon=-74.0300, timestamp=_unix(stage), speed=20, bearing=90,
                 accuracy=8, batt=81) == (200, "ok")
    first = kept(stage, b)[-1]
    assert (first["lat"], first["lon"], first["heading"], first["accuracy_m"]) == (40.87, -74.03, 90, 8)
    assert abs(first["speed_mps"] - 20 * 0.514444) < 0.001, f"20 knots kept as {first['speed_mps']} m/s"
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    assert shows(rider_view(stage, token), 40.87, -74.03)

    # older versions: JSON, speed already in metres a second
    stage.clock.advance(seconds=20)
    assert phone(stage, "json", device_id=_phone_id(), location={"timestamp": _iso(stage), "coords": {
        "latitude": 40.8600, "longitude": -74.0200, "speed": 12.5, "heading": 180, "accuracy": 5}}) == (200, "ok")
    assert kept(stage, b)[-1]["speed_mps"] == 12.5
    # back in signal, the phone sends what it held: the newest of the batch is where the car is
    stage.clock.advance(seconds=20)
    assert phone(stage, "json", device_id=_phone_id(), location=[
        {"timestamp": _iso(stage, -15), "coords": {"latitude": 40.8500, "longitude": -74.0100}},
        {"timestamp": _iso(stage), "coords": {"latitude": 40.8400, "longitude": -74.0000}}]) == (200, "ok")
    assert shows(rider_view(stage, token), 40.84, -74.0)
    # the app set to send by web address
    stage.clock.advance(seconds=20)
    assert phone(stage, "url", id=_phone_id(), lat=40.8300, lon=-73.9900, timestamp=_unix(stage)) == (200, "ok")
    assert shows(rider_view(stage, token), 40.83, -73.99)
    # a single 'location' field
    stage.clock.advance(seconds=20)
    assert phone(stage, id=_phone_id(), location="40.8200,-73.9800", timestamp=_unix(stage)) == (200, "ok")
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    assert shows(rider_view(stage, token), 40.82, -73.98)
    assert len(kept(stage, b)) == 5

    # a phone that isn't the chauffeur's
    assert phone(stage, id="a-strangers-phone", lat=40.81, lon=-73.97, timestamp=_unix(stage)) == (403, "unknown device")
    assert len(kept(stage, b)) == 5
    owner.home()
    sources = owner.page.inner_text("section.card:has(p.label:text-is('Location sources'))")
    assert "Chauffeur phone (Traccar Client)\nseen" in sources, sources
    assert "In-car tracker\nnever reported" in sources, sources
    assert "Tracking on" in sources


def test_tracker_reports_that_are_refused(story):
    """Broken reports are refused with a reason and change nothing: no device, no or impossible coordinates, an
    unreadable time, a GPS without a fix, a body that isn't JSON, and the car's feed with no or the wrong
    password. Two kinds are answered 'ok' (so the phone doesn't send them again) but not kept, for privacy: a
    position timed in the future, and one taken before the chauffeur set off (a phone sending what it queued
    earlier). Jordan's map keeps showing the last good position."""
    stage = story.stage
    jordan, b = _paid_trip(story)
    token = _token(story, b)
    set_off(story, b)
    assert car(stage, *ON_THE_WAY) == (200, {"ok": True, "outcome": "stored"})
    pid, now = _phone_id(), _unix(stage)
    refused = {
        "phone with no device id": (phone(stage, lat=40.8, lon=-74.0, timestamp=now), 400, "missing device id"),
        "phone with no position": (phone(stage, id=pid, timestamp=now), 400, "missing or invalid coordinates"),
        "phone at 0,0": (phone(stage, id=pid, lat=0, lon=0, timestamp=now), 400, "missing or invalid coordinates"),
        "phone at latitude 91": (phone(stage, id=pid, lat=91, lon=-74.0, timestamp=now), 400,
                                 "missing or invalid coordinates"),
        "phone with a latitude that isn't a number": (phone(stage, id=pid, lat="NaN", lon=-74.0, timestamp=now), 400,
                                                      "missing or invalid coordinates"),
        "phone with an unreadable time": (phone(stage, id=pid, lat=40.8, lon=-74.0, timestamp="yesterday"), 400,
                                          "unreadable timestamp"),
        "phone sending broken JSON": (phone(stage, raw="{not json"), 400, "bad json"),
        "car feed with no password": (car(stage, *VAN_WYCK, password=None), 403, "Bad forwarding token."),
        "car feed with the wrong password": (car(stage, *VAN_WYCK, password="guess"), 403, "Bad forwarding token."),
        "car feed with no device": (car(stage, body={"position": {"latitude": 40.8, "longitude": -74.0}}), 400,
                                    "missing device uniqueId"),
        "car tracker without a GPS fix": (car(stage, *VAN_WYCK, valid=False), 400, "no valid GPS fix"),
        "car at an impossible position": (car(stage, 95.0, -74.0), 400, "missing or invalid coordinates"),
        "car feed that isn't JSON": (car(stage, body="position please"), 400, ""),
    }
    for what, ((status, answer), want_status, want_words) in refused.items():
        assert status == want_status, f"{what}: answered {status} {answer}"
        assert want_words in str(answer), f"{what}: answered {answer!r}"
    # answered, not kept
    future = stage.clock.now() + timedelta(minutes=10)
    assert car(stage, *VAN_WYCK, at=future) == (200, {"ok": True, "outcome": "rejected_future"})
    queued = stage.clock.now() - timedelta(minutes=30)
    assert car(stage, *HACKENSACK, at=queued) == (200, {"ok": True, "outcome": "rejected_before_trip"})
    assert phone(stage, id=pid, lat=VAN_WYCK[0], lon=VAN_WYCK[1], timestamp=_unix(stage, 600)) == (200, "ok")
    assert phone(stage, id=pid, lat=HACKENSACK[0], lon=HACKENSACK[1], timestamp=_unix(stage, -1800)) == (200, "ok")
    assert len(kept(stage, b)) == 1, kept(stage, b)
    assert shows(rider_view(stage, token), *ON_THE_WAY)
    jordan.open(stage.trip_url(b))
    assert jordan.wait_for_map("Live")


def test_a_late_report_does_not_move_the_car_back(story):
    """Reports can arrive out of order — a phone out of signal sends late. The map shows the newest position
    taken, not the last one received, and the same report sent twice changes nothing."""
    stage = story.stage
    jordan, b = _paid_trip(story)
    token = _token(story, b)
    set_off(story, b)
    stage.clock.advance(minutes=1)
    car(stage, *HACKENSACK)                                            # taken 5:41
    stage.clock.advance(minutes=2)
    newest = stage.clock.now()
    car(stage, *NEARBY)                                                # taken 5:43
    stage.clock.advance(minutes=1)
    assert car(stage, 40.9500, -74.0500, at=newest - timedelta(minutes=1))[1]["outcome"] == "stored"  # 5:42, late
    assert car(stage, *NEARBY, at=newest)[1]["outcome"] == "stored"   # 5:43 again
    view = rider_view(stage, token)
    assert shows(view, *NEARBY) and view["age_seconds"] == 60 and not view["stale"], view
    jordan.open(stage.trip_url(b))
    assert jordan.wait_for_map("Live")
    age_line(jordan, "Updated 1m 0s ago")


def test_the_map_follows_the_car(story):
    """On Jordan's phone: the map centres on the car's first position; the car moves on the map with each report,
    and when it drives out of view the map moves to keep it in sight. 'Updated … ago' counts up. After a minute
    without a report the car turns grey and the page says this is the last known position; the next report makes
    it live again."""
    stage = story.stage
    jordan, b = _paid_trip(story, story.rider(device="phone"))
    set_off(story, b)
    jordan.open(stage.trip_url(b))
    assert jordan.wait_for_map("Waiting for location")
    assert car_on_map(jordan) is None, "no car on the map before the first report"
    car(stage, *HACKENSACK)
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    first = settled(jordan)
    assert first and abs(first["dx"]) <= 2 and abs(first["dy"]) <= 2, f"the map centres on the car: {first}"
    age_line(jordan, "Updated 0s ago")
    stage.clock.advance(seconds=45)
    age_line(jordan, "Updated 45s ago")

    car(stage, *NEARBY)                                               # some 200 m north
    jordan.refresh_map()
    moved = settled(jordan)
    assert moved["inView"] and moved["dy"] < first["dy"] - 10, f"the car moves up the map: {first} → {moved}"
    jordan.win.snap("map-car-moved")
    car(stage, *VAN_WYCK)                                             # 30 km away: out of view
    jordan.refresh_map()
    far = settled(jordan)
    assert far["inView"], f"the map keeps the car in sight: {far}"

    stage.clock.advance(seconds=61)
    jordan.refresh_map()
    assert jordan.wait_for_map("Last known position")
    assert car_on_map(jordan)["stale"], "the car turns grey"
    expect(jordan.page.locator("#pos-note")).to_contain_text("No new location for a little while")
    jordan.win.snap("map-last-known")
    car(stage, *VAN_WYCK)
    jordan.refresh_map()
    assert jordan.wait_for_map("Live")
    assert not car_on_map(jordan)["stale"]
    expect(jordan.page.locator("#pos-note")).to_be_hidden()


def test_the_shared_link_follows_the_whole_trip(story):
    """Jordan shares the car's location from a phone: the phone's share sheet opens with the link. Sam opens it on
    a phone days before and it says Confirmed; on the day it shows each stage — the chauffeur on the way with the
    car live on the map, arrived, on the journey — and when the trip is completed it says the link has ended.
    Nothing on Sam's page, in its source or in the data behind its map names anyone or gives the trip's number,
    its private link, addresses or price, and none of it is kept by browsers or search engines."""
    stage = story.stage
    jordan, b = _paid_trip(story, story.rider(device="phone"))
    jordan.win.ctx.add_init_script(SHARE_SHEET)
    jordan.open(stage.trip_url(b))
    link = jordan.share()
    assert link.startswith(stage.base + "/s/")
    assert jordan.page.evaluate("window.__shareSheet") == [{"title": "Follow my car", "url": link}]
    jordan.win.snap("share-sheet")
    share_token = link.rsplit("/s/", 1)[1]
    sam = story.rider(SAM, device="phone")
    sam.open(link)
    assert sam.wait_for_map("Confirmed")
    assert sam.page.inner_text("#share-status") == "Confirmed"
    check_nothing_private(story, sam, share_token, b)
    sam.win.snap("shared-before-the-day", full=True)

    owner = set_off(story, b)
    car(stage, *ON_THE_WAY)
    sam.refresh_map()
    assert sam.wait_for_map("Live")
    assert sam.page.inner_text("#share-status") == "Chauffeur on the Way"
    check_nothing_private(story, sam, share_token, b)
    sam.win.snap("shared-on-the-way", full=True)
    for button, label in (("I’ve arrived", "Chauffeur Has Arrived"), ("Rider is on board", "On Your Journey")):
        owner.advance(b, button)
        car(stage, *HACKENSACK)
        sam.refresh_map()
        expect(sam.page.locator("#share-status")).to_have_text(label)
        assert sam.wait_for_map("Live")
    owner.advance(b, "Trip completed")
    with sam.win.expecting(404):                        # the link has ended: Sam's page is refused from now on
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended.")
        expect(sam.page.locator("#share-status")).to_have_text("Link Ended")
        assert not car_on_map(sam), "the car leaves the page when the link ends"
        expect(sam.page.locator("#map")).to_be_hidden()
        expect(sam.page.locator("#pos-age")).to_have_text("")
        sam.win.snap("shared-ended")
        asked = []
        record = lambda r: asked.append(r.url) if "/api/share/" in r.url else None
        sam.page.on("request", record)
        sam.page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")   # Sam comes back to the tab
        sam.page.wait_for_timeout(8300)                 # a live link's page asks every 8 seconds
        sam.page.remove_listener("request", record)
        assert not asked, f"an ended link's page stops asking for the car's position: {asked}"
        later = story.rider(PRIYA, device="phone")      # someone given the link, opening it afterwards
        with later.win.expecting(404):
            later.open(link)
            assert later.map_status() == "This shared link has ended."
            assert later.page.inner_text("#share-status") == "Link Ended"
            assert not later.page.locator("#map").count(), "no map on an ended link"
            later.win.snap("shared-ended-opened-afresh")
            later.win.close()
        page = stage.http.get(f"/s/{share_token}")
        assert page.status_code == 404 and page.headers.get("cache-control") == "no-store", page.status_code
        jordan.open(stage.trip_url(b))
        assert not jordan.page.locator("#share-btn").count(), "nothing to share once the trip is over"
        sam.win.close()


def test_a_shared_link_ends_by_itself_after_the_trip(story):
    """A link made days ahead still works on the day. Should nobody mark the trip completed, it ends by itself two
    hours after the trip's planned end (and never sooner than four hours after pickup). Pressing 'Copy a new link'
    ends the old link at once; the new one works."""
    stage = story.stage
    jordan, b = _paid_trip(story)
    jordan.open(stage.trip_url(b))
    first = jordan.share()
    row = stage.one("SELECT pickup_at, service_end, share_expires_at FROM bookings WHERE id = %s", b["id"])
    ends = row["share_expires_at"]
    assert ends == max(row["pickup_at"] + timedelta(hours=4), row["service_end"] + timedelta(hours=2)), ends
    assert ends >= stage.et("2026-11-25T10:30"), f"at least four hours after the 6:30 pickup, not {ends}"
    sam = story.rider(SAM, device="phone")
    sam.open(first)
    assert sam.wait_for_map("Confirmed")

    jordan.open(stage.trip_url(b))
    expect(jordan.page.locator("#share-btn")).to_have_text("Copy a new link")
    expect(jordan.page.locator("#unshare-btn")).to_be_visible()
    second = jordan.share()
    assert second != first
    with sam.win.expecting(404):
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended."), "a new link ends the old one"
    sam.open(second)
    assert sam.wait_for_map("Confirmed")

    stage.at(f"{(ends - timedelta(minutes=1)).astimezone(LOCAL_TZ):%Y-%m-%dT%H:%M}")
    sam.refresh_map()
    assert sam.wait_for_map("Confirmed")
    stage.at(f"{(ends + timedelta(minutes=1)).astimezone(LOCAL_TZ):%Y-%m-%dT%H:%M}")
    with sam.win.expecting(404):
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended.")
    jordan.open(stage.trip_url(b))
    expect(jordan.page.locator("#share-btn")).to_have_text("Create a share link")
    assert not jordan.page.locator("#unshare-btn").count()


def test_a_shared_link_on_a_long_hourly_trip(story):
    """Jordan hires the car for 6 hours from noon and shares the link the day before. The trip page says the link
    'stops working when your trip ends', and it does: it still works four hours after pickup with the trip under
    way, and ends when the trip is completed — or by itself two hours after the trip's planned end, should nobody
    mark it completed."""
    stage = story.stage
    jordan = story.rider()
    jordan.reserve(origin="manhattan", destination=None, hourly=6, date="2026-11-25", local="2026-11-25T12:00")
    jordan.on_stripe()
    jordan.pay()
    story.tick()
    b = story.booking()
    jordan.open(stage.trip_url(b))
    link = jordan.share()
    ends = stage.one("SELECT share_expires_at FROM bookings WHERE id = %s", b["id"])["share_expires_at"]
    assert ends == stage.et("2026-11-25T20:00"), f"two hours after the 6 pm planned end, not {ends}"
    owner = set_off(story, b, at="2026-11-25T11:30")
    car(stage, 40.7580, -73.9855)
    owner.advance(b, "I’ve arrived")
    stage.at("2026-11-25T12:05")
    owner.advance(b, "Rider is on board")
    sam = story.rider(SAM, device="phone")
    stage.at("2026-11-25T15:00")
    car(stage, 40.7060, -74.0090)
    sam.open(link)
    assert sam.wait_for_map("Live")
    stage.at("2026-11-25T16:01")
    car(stage, 40.7128, -74.0060)
    assert story.booking()["status"] == "in_vehicle"
    sam.refresh_map()
    assert sam.wait_for_map("Live"), "four hours after pickup, with the trip under way, the link still works"
    expect(sam.page.locator("#share-status")).to_have_text("On Your Journey")
    jordan.open(stage.trip_url(b))
    assert jordan.wait_for_map("Live"), "Jordan's own map keeps working"
    stage.at("2026-11-25T17:55")
    owner.advance(b, "Trip completed")
    with sam.win.expecting(404):
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended."), "the link ends with the trip"
    expect(sam.page.locator("#share-status")).to_have_text("Link Ended")


def test_sharing_waits_until_the_trip_is_confirmed(story):
    """A link can be shared once the trip is confirmed: not while a payment is due, nor for a request waiting for
    the owner. The trip page doesn't offer it then, and the site refuses it if asked anyway."""
    stage = story.stage
    jordan = story.rider()
    jordan.reserve()
    jordan.on_stripe()
    jordan.back_from_stripe()                                          # straight to payment, not paid yet
    unpaid = story.booking()
    assert unpaid["status"] == "payment_pending"
    owner = story.owner()
    assert owner.instant().startswith("Instant booking paused")
    sam = story.rider(SAM)
    sam.reserve(origin="manhattan", destination="lga", date="2026-11-26", local="2026-11-26T15:00",
                dropoff="LaGuardia Terminal B")
    assert sam.done()["heading"]
    asked = story.booking()
    assert asked["status"] == "requested"
    for who, b in ((jordan, unpaid), (sam, asked)):
        who.open(stage.trip_url(b))
        assert not who.page.locator("#share-btn").count(), f"sharing offered while {b['status']}"
        r = stage.http.post(f"/api/trips/{_token(story, b)}/share", json={"hours": 4})
        assert r.status_code == 409, r.text
        assert r.json()["message"] == "A location link can be shared once the trip is confirmed."
    story.tick()


def test_cancelling_ends_the_link_and_deletes_the_location(story):
    """Jordan's link ends when Jordan cancels. On Priya's trip the owner cancels after setting off: the car's
    positions are deleted at once, Priya's map goes, and the link she shared ends with it."""
    stage = story.stage
    jordan, jb = _paid_trip(story)
    jordan.open(stage.trip_url(jb))
    link = jordan.share()
    sam = story.rider(SAM)
    sam.open(link)
    assert sam.wait_for_map("Confirmed")
    jordan.open(stage.trip_url(jb))
    jordan.cancel()
    assert story.booking(jb["ref"])["status"] == "cancelled"
    with sam.win.expecting(404):
        sam.refresh_map()
        assert sam.wait_for_map("This shared link has ended.")

    priya, pb = _paid_trip(story, story.rider(PRIYA), origin="manhattan", destination="jfk",
                           local="2026-11-25T09:00", dropoff="JFK Terminal 8")
    priya.open(stage.trip_url(pb))
    priya_link = priya.share()
    owner = set_off(story, pb, at="2026-11-25T08:15")
    car(stage, 40.7580, -73.9855)
    assert len(kept(stage, pb)) == 1
    friend = story.rider(SAM, device="phone")
    friend.open(priya_link)
    assert friend.wait_for_map("Live")
    assert owner.cancel(pb, refund="full").startswith(f"{pb['ref']} cancelled.")
    assert kept(stage, pb) == [], "the car's positions go with the trip"
    priya.open(stage.trip_url(pb))
    assert not priya.page.locator("#map").count()
    with friend.win.expecting(404):
        friend.refresh_map()
        assert friend.wait_for_map("This shared link has ended.")
    story.tick()


def test_tracking_switched_off(story):
    """With live tracking switched off (TRACKING_ENABLED=false) the trip day still works — the owner's buttons and
    the emails — but no map is shown and sharing isn't offered; the trackers' feeds and the map's data say
    tracking is off."""
    stage = story.stage
    jordan, b = _paid_trip(story)
    token = _token(story, b)
    jordan.open(stage.trip_url(b))
    link = jordan.share()                                              # shared while tracking was on
    owner = set_off(story, b)
    car(stage, *ON_THE_WAY)
    with stage.settings(TRACKING_ENABLED="false"):
        jordan.open(stage.trip_url(b))
        assert jordan.status() == "Chauffeur on the Way"
        assert not jordan.page.locator("#map").count(), "no map while tracking is off"
        assert not jordan.page.locator("#share-btn").count(), "no sharing while tracking is off"
        deps.limiter.reset()
        r = stage.http.get(f"/api/trips/{token}/position")
        assert r.status_code == 503 and r.json()["message"] == "Live tracking is not switched on.", r.text
        r = stage.http.post(f"/api/trips/{token}/share", json={"hours": 4})
        assert r.status_code == 503, r.text
        status, answer = car(stage, *HACKENSACK)
        assert status == 503 and answer["message"] == "Tracking is switched off.", answer
        assert phone(stage, id=_phone_id(), lat=40.88, lon=-74.04, timestamp=_unix(stage))[0] == 503
        sam = story.rider(SAM, device="phone")
        sam.open(link)                                                 # shared before: the trip's stage, no car
        assert sam.map_status() == "The car's location isn't available right now."
        assert sam.page.inner_text("#share-status") == "Chauffeur on the Way"
        assert not sam.page.locator("#map").count(), "no map on a shared link either"
        share_token = link.rsplit("/s/", 1)[1]
        deps.limiter.reset()
        assert stage.http.get(f"/api/share/{share_token}/position").json() == {
            "status": "en_route", "status_label": "Chauffeur on the Way", "available": False,
            "message": "The car's location isn't available right now."}, "no position in the shared link's data"
        assert owner.advance(b, "I’ve arrived") == f"{b['ref']}: arrived."
        sam.refresh_map()                                              # the page keeps the stage current
        expect(sam.page.locator("#share-status")).to_have_text("Chauffeur Has Arrived")
        story.tick()
        assert story.mail.of("arrived"), "the trip-day emails still go"
        owner.home()
        assert "Tracking off" in owner.page.inner_text("section.card:has(p.label:text-is('Location sources'))")


def test_location_kept_for_the_chosen_hours_after_the_trip(story):
    """With TRACKING_RETENTION_HOURS=2 the car's positions are kept for two hours after the trip ends — for the
    owner's records; they are never shown to the rider or on a shared link — and then the minute loop deletes
    them."""
    stage = story.stage
    with stage.settings(TRACKING_RETENTION_HOURS="2"):
        jordan, b = _paid_trip(story)
        token = _token(story, b)
        jordan.open(stage.trip_url(b))
        link = jordan.share()
        owner = set_off(story, b)
        car(stage, *ON_THE_WAY)
        for button in ("I’ve arrived", "Rider is on board"):
            owner.advance(b, button)
        stage.at("2026-11-25T07:20")
        car(stage, *VAN_WYCK)
        owner.advance(b, "Trip completed")
        assert len(kept(stage, b)) == 2, "kept for the retention window"
        assert rider_view(stage, token) == {"status": "completed", "status_label": "Completed", "available": False}
        deps.limiter.reset()
        assert stage.http.get(f"/api/share/{link.rsplit('/s/', 1)[1]}/position").status_code == 404
        story.wait(minutes=119)
        assert len(kept(stage, b)) == 2
        story.wait(minutes=2)
        assert kept(stage, b) == [], "deleted when the window passes"


def test_the_owners_test_trip_and_the_map(story):
    """The owner's $1 test trip goes through the trip day like a client's, and the car's tracker shows on its map:
    the test trip runs on hidden stand-ins, so it borrows the real trackers while no client's trip is under way."""
    from e2e.actors import Rider

    stage = story.stage
    owner = story.owner()
    owner.test_trip()
    payer = Rider(owner.win, Person("Owner (test trip)", OWNER_EMAIL, ""))
    payer.on_stripe()
    payer.pay()
    b = story.booking()
    assert b["is_test"] and b["status"] == "confirmed"
    story.tick()
    stage.at(stage.one("SELECT to_char((pickup_at - interval '30 minutes') AT TIME ZONE 'America/New_York', "
                       "'YYYY-MM-DD\"T\"HH24:MI') AS t FROM bookings WHERE id = %s", b["id"])["t"])
    assert owner.advance(b, "I’m setting off — En route") == f"{b['ref']}: en route."
    assert car(stage, *ON_THE_WAY)[1]["outcome"] == "stored", "the car's report goes to the test trip"
    payer.open(stage.trip_url(b))
    assert payer.wait_for_map("Live"), "the owner sees the car on the test trip's map"
    payer.win.snap("test-trip-map")
    for button in ("I’ve arrived", "Rider is on board", "Trip completed"):
        owner.advance(b, button)
    story.tick()
