"""Transactional email via a transactional outbox.

Messages are written to `outbox` inside the same database transaction as the
state change that caused them, keyed by a dedupe key — so a retried webhook or
a double-clicked button can never send a second receipt. A background loop
delivers pending rows through Postmark. With no Postmark token configured,
rows wait in the admin panel to be sent by hand ("manual" mode), so nothing is
silently lost before email is set up.

Staging can never email real riders: outside production only addresses in
EMAIL_ALLOWLIST receive mail; everything else is marked "suppressed".
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx
import psycopg

import data
from ..config import LOCAL_TZ, Settings, get_settings
from ..domain import meeting
from ..domain.cancellation import CancellationPolicy
from ..domain.rewards import dollars
from ..security import make_stars_token, trip_token
from . import email_html
from . import policy as policies

log = logging.getLogger("celeste.email")
POSTMARK_URL = "https://api.postmarkapp.com/email"


# ----------------------------------------------------------------- helpers
def money(cents: int | None) -> str:
    return "—" if cents is None else f"${cents / 100:,.2f}"


def local_time(at: datetime) -> str:
    return at.astimezone(LOCAL_TZ).strftime("%a %b %-d, %Y at %-I:%M %p ET")


def trip_url(booking_id) -> str:
    return f"{get_settings().public_base_url}/trip/{trip_token(booking_id)}"


def _signature() -> str:
    b = data.BRAND
    return f"\n\n— The {b['name']} team\n{b['phone_display']} · {b['email']}\n"


def my_stars_url(customer_id, email: str) -> str:
    """The rider's own "My Stars" page, from a link that proves they own the email (it works for a while)."""
    token = make_stars_token("link", customer_id, email, data.STARS["link_days"] * 86400)
    return f"{get_settings().public_base_url}/stars/me?t={token}"


def _price_lines(b: dict) -> str:
    """The price, and what Celeste Stars and a friend's referral took off it."""
    if not (b.get("stars_cents") or b.get("referral_cents")):
        return f"Price:     {money(b['amount_cents'])} all-in"
    lines = [f"Fare:      {money(b.get('fare_cents') or b['amount_cents'])} all-in"]
    if b.get("referral_cents"):
        lines.append(f"Referral:  −{money(b['referral_cents'])} (a friend's welcome on your first ride)")
    if b.get("stars_cents"):
        lines.append(f"Stars:     −{money(b['stars_cents'])} ({b['stars_spent']:,} {data.STARS['name']})")
    lines.append(f"You pay:   {money(b['amount_cents'])}")
    return "\n".join(lines)


def party(b: dict) -> str:
    """Riders and luggage as one line, leaving out what is not there: "2 · 2 large bags · 1 carry-on"."""
    parts = [str(b["passengers"])]
    for n, word in ((b.get("large_bags") or 0, "large bag"), (b.get("carry_ons") or 0, "carry-on")):
        if n:
            parts.append(f"{n} {word}{'' if n == 1 else 's'}")
    return " · ".join(parts)


def stop_lines(b: dict) -> list[str]:
    """The stops on the way, in order, as the rider gave them."""
    return [s["address"] for s in b.get("stops") or []]


def meeting_line(b: dict) -> str:
    """Where the chauffeur meets the rider at an airport pickup ("Inside, at baggage claim · Terminal 4"), or ""."""
    return meeting.label(b.get("pickup_style"), b.get("terminal")) if b.get("pickup_style") else ""


def _summary(b: dict) -> str:
    stops = "".join(f"Stop:      {s}\n" for s in stop_lines(b))
    meet = f"Meeting:   {meeting_line(b)}\n" if meeting_line(b) else ""
    hours = f"Booked:    {float(b['hours']):g} hours\n" if b.get("service") == "hourly" and b.get("hours") else ""
    return (f"Reference: {b['ref']}\n"
            f"Pickup:    {local_time(b['pickup_at'])}\n"
            f"From:      {b['pickup_address']}\n"
            + meet + stops +
            f"To:        {b['dropoff_address']}\n"
            + hours +
            f"Guests:    {party(b)}\n"
            + _price_lines(b))


def _park(extra: dict) -> str:
    """For the owner: where to park for an airport pickup met inside (data.AIRPORT_PICKUP), as a line, or ""."""
    return f"Park:      {extra['lot']}\n" if extra.get("lot") else ""


def _change_money(extra: dict) -> str:
    """What a ride change did to the price, in one line for the rider."""
    old, new = money(extra["old_fare_cents"]), money(extra["new_fare_cents"])
    if extra.get("paid_cents"):
        return f"The fare is now {new} (was {old}). You paid the difference of {money(extra['paid_cents'])}."
    if extra.get("refund_cents"):
        return (f"The fare is now {new} (was {old}). The difference of {money(extra['refund_cents'])} is on its way "
                f"back to your original payment method; it usually appears within 5–10 business days.")
    if extra.get("courtesy"):
        return f"This stop is on us: the fare stays {new}."
    return f"There is no charge: the fare stays {new}."


def refund_share(percent: int, b: dict) -> str:
    """How a refund is described: "your full fare", "50% of your fare" — or, when Stars or a friend's welcome
    paid part of the trip, "everything you paid", "50% of what you paid"."""
    part = bool(b.get("stars_cents") or b.get("referral_cents"))
    if percent == 100:
        return "everything you paid" if part else "your full fare"
    return f"{percent}% of {'what you paid' if part else 'your fare'}"


def _stars_back(extra: dict) -> str:
    """A line for the Stars a cancelled, declined or lapsed trip gave back, if any."""
    back = extra.get("stars_returned")
    if not back:
        return ""
    return (f"\n\n{back:,} {data.STARS['name']} ({dollars(back * data.STARS['star_value_cents'])}) used on this "
            f"trip are back in your balance.")


def _stars_section(stars: dict | None) -> str:
    """The confirmation's Celeste Stars lines (services/rewards.confirmation)."""
    if not stars:
        return ""
    lines = [f"\n\n{data.STARS['name']}"]
    if stars.get("earn_label"):
        lines.append(f"This trip earns about {stars['earn_label']} once it is complete.")
    if stars.get("balance_label"):
        lines.append(f"Your balance: {stars['balance_label']}.")
    if stars.get("url"):
        lines.append(f"See your Stars: {stars['url']}")
    return "\n".join(lines)


def refund_windows(terms: CancellationPolicy, b: dict, now: datetime) -> list[tuple[datetime | None, int, int]]:
    """This trip's refund deadlines still ahead of `now`: (cancel by, percent, refund in cents); the last
    window's deadline is None ("after that")."""
    return [(w.until, w.percent, (b["amount_cents"] * w.percent + 50) // 100)
            for w in terms.windows(b["pickup_at"], now)]


def refund_lines(terms: CancellationPolicy, b: dict, now: datetime) -> list[str]:
    """This trip's refund deadlines, still ahead of `now`, with the amounts."""
    lines = []
    for until, percent, amount in refund_windows(terms, b, now):
        what = ("no refund" if not percent else
                f"{'full' if percent == 100 else f'{percent}%'} refund ({money(amount)})")
        when = "after that" if until is None else f"by {local_time(until)}"
        lines.append(f"  {when}: {what}")
    return lines


def _cancellation(b: dict, url: str, now: datetime) -> str:
    """The confirmation's cancellation section: the terms booked, the dated refunds, the way to cancel."""
    terms = policies.for_booking(b)
    lines = refund_lines(terms, b, now)
    refundable = any(w.percent for w in terms.windows(b["pickup_at"], now))
    schedule = ("\nIf you cancel:\n" + "\n".join(lines)) if refundable else ""
    return (f"Cancelling\n{terms.summary()}{schedule}\n\nTo cancel, open your trip page and press "
            f"\"Cancel this trip\". You can do it any time before pickup, and any refund is sent straight "
            f"back to your original payment method:\n{url}#cancel")


def receipt_facts(b: dict, extra: dict) -> dict:
    """What the designed receipt shows (app/templates/email/confirmed.html), from the same booking, policy and
    Stars figures as the plain-text receipt above it."""
    now = extra.get("now") or datetime.now(timezone.utc)
    url = trip_url(b["id"])
    terms = policies.for_booking(b)
    details = [("Pickup", local_time(b["pickup_at"])), ("From", b["pickup_address"])]
    if meeting_line(b):                                       # the same rows, in the same order, as _summary
        details.append(("Meeting", meeting_line(b)))
    details += [("Stop", s) for s in stop_lines(b)]
    details.append(("To", b["dropoff_address"]))
    if b.get("service") == "hourly" and b.get("hours"):
        details.append(("Booked", f"{float(b['hours']):g} hours"))
    details.append(("Guests", party(b)))
    if b.get("stars_cents") or b.get("referral_cents"):
        prices = [("Fare, all-inclusive", money(b.get("fare_cents") or b["amount_cents"]), False)]
        if b.get("referral_cents"):
            prices.append(("A friend’s welcome", f"−{money(b['referral_cents'])}", True))
        if b.get("stars_cents"):
            prices.append((f"{data.STARS['name']} · {b['stars_spent']:,} Stars", f"−{money(b['stars_cents'])}", True))
    else:
        prices = [("Fare, all-inclusive", money(b["amount_cents"]), False)]
    windows = refund_windows(terms, b, now)
    refund_rows = [("After that" if until is None else f"Cancel by {local_time(until)}",
                    "No refund" if not percent else
                    f"{'Full' if percent == 100 else f'{percent}%'} refund · {money(amount)}")
                   for until, percent, amount in windows] if any(p for _, p, _ in windows) else []
    stars = extra.get("stars")
    return {"first_name": b["contact_name"].split()[0], "ref": b["ref"], "details": details, "prices": prices,
            "paid": money(extra["paid_cents"]), "trip_url": url, "cancel_url": f"{url}#cancel",
            "policy_summary": terms.summary(), "refund_rows": refund_rows,
            "stars": {"name": data.STARS["name"], **stars} if stars else None}


def _html(kind: str, b: dict, extra: dict, subject: str) -> str | None:
    """The designed version of a booking email, for kinds that have one (services/email_html)."""
    if kind == "confirmed":
        return email_html.render(kind, subject, **receipt_facts(b, extra))
    return None


# ---------------------------------------------------------------- messages
def _compose(kind: str, b: dict, extra: dict) -> tuple[str, str, str]:
    """Return (to, subject, body) for a booking message."""
    url = trip_url(b["id"])
    policy = policies.for_booking(b).summary()
    now = extra.get("now") or datetime.now(timezone.utc)
    rider = b["contact_email"]
    first = b["contact_name"].split()[0]
    if kind == "request_received":
        return rider, f"We received your request — {b['ref']}", (
            f"Hi {first},\n\nThank you. Your trip request is in, and no payment has been taken.\n\n"
            f"{_summary(b)}\n\nNext: we check the calendar for your trip — including the drive to you "
            f"and back — and reply with a secure payment link, usually within a few hours. The time is "
            f"reserved for you once you are approved and is confirmed when payment clears.\n\n"
            f"Your private trip page: {url}\n\n{policy}" + _signature())
    if kind == "owner_new_request":
        return get_settings().owner_email, f"New request {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\n\nRider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Flight: {b.get('flight_number') or '—'}\nNotes: {b.get('notes') or '—'}\n"
            f"Review flag: {b.get('review_flag') or '—'}\n{_park(extra)}\nApprove or decline: "
            f"{get_settings().public_base_url}/admin\n")
    if kind == "payment_link":
        note = b.get("price_adjust_reason")         # the owner's reason for the price, as on the trip page
        if extra.get("was_cents") is not None:
            note = (f"The price is now {money(extra['fare_cents'])}, changed from the {money(extra['was_cents'])} "
                    f"first quoted: {note}")
        elif note:
            note = f"A note about the price: {note}"
        return rider, f"Your trip is approved — complete payment ({b['ref']})", (
            f"Hi {first},\n\nGood news: the car is available and held for you until "
            f"{local_time(extra['hold_until'])}.\n\n" + (f"{note}\n\n" if note else "") + f"{_summary(b)}\n\n"
            f"Pay securely with Stripe here: {url}\n\nYour trip is confirmed the moment payment clears. "
            f"If the hold lapses first, the time is released.\n\n{policy}" + _signature())
    if kind == "finish_payment":
        return rider, f"Finish reserving your trip — {b['ref']}", (
            f"Hi {first},\n\nYour trip is held for you until {local_time(extra['hold_until'])}, but payment "
            f"hasn't gone through yet.\n\n{_summary(b)}\n\nFinish securely with Stripe from your trip page: "
            f"{url}\n\nYour confirmation arrives by email the moment payment clears. If you've changed your "
            f"mind, there's nothing to do: the time is released when the hold ends, and nothing is charged."
            + _signature())
    if kind == "confirmed":
        return rider, f"Confirmed: {local_time(b['pickup_at'])} — receipt {b['ref']}", (
            f"Hi {first},\n\nYou're confirmed. This email is your receipt.\n\n{_summary(b)}\n"
            f"Paid:      {money(extra['paid_cents'])} (card via Stripe)\n\n"
            f"Your trip page shows your chauffeur, the car and plate, and — once your chauffeur sets off — "
            f"the car's live position: {url}\n\n{_cancellation(b, url, now)}{_stars_section(extra.get('stars'))}"
            + _signature())
    if kind == "owner_confirmed":
        return get_settings().owner_email, f"Confirmed and paid: {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\nPaid:      {money(extra['paid_cents'])}\n{_park(extra)}\n"
            f"Rider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Flight: {b.get('flight_number') or '—'}\nNotes: {b.get('notes') or '—'}\n"
            f"Check: {(b.get('review_flag') or '—').replace('_', ' ')}\n\n"
            f"Nothing to approve: it is on your calendar. {get_settings().public_base_url}/admin\n")
    if kind == "en_route":
        return rider, f"Your chauffeur is on the way — {b['ref']}", (
            f"Hi {first},\n\n{extra.get('driver_name') or 'Your chauffeur'} has set off for your {local_time(b['pickup_at'])} "
            f"pickup. Follow the car on your trip page: {url}\n\n"
            f"{extra.get('vehicle_line', '')}" + _signature())
    if kind == "en_route_undone":                   # the owner pressed 'En route' by mistake and took it back
        return rider, f"Correction: your chauffeur hasn't set off yet — {b['ref']}", (
            f"Hi {first},\n\nWe emailed you that your chauffeur was on the way. That was a mistake, and we're "
            f"sorry for the confusion: your chauffeur hasn't set off yet. Your trip is confirmed as before, and we "
            f"will email you again when your chauffeur is on the way.\n\n{_summary(b)}\n\nTrip page: {url}"
            + _signature())
    if kind == "arrived":
        return rider, f"Your car is outside — {b['ref']}", (
            f"Hi {first},\n\n{extra.get('driver_name') or 'Your chauffeur'} has arrived at {b['pickup_address']}.\n"
            f"{extra.get('vehicle_line', '')}\nYour price includes {data.POLICY['wait_included_min']} minutes "
            f"of waiting.\n\nTrip page: {url}" + _signature())
    if kind == "review_request":
        stars = extra.get("stars") or {}
        parts = [f"Hi {first},\n\nThank you for travelling with us — trip {b['ref']}, {local_time(b['pickup_at'])}."]
        if stars.get("lines"):
            parts.append("\n".join(stars["lines"]))
        if stars.get("referral_url"):
            parts.append(f"Know someone who would enjoy the ride? {stars['referral_line']}\n{stars['referral_url']}")
        if data.BRAND.get("review_url"):
            parts.append(f"If everything was as it should be, a short Google review helps others find us — it takes "
                         f"a minute:\n{data.BRAND['review_url']}")
        parts.append("If anything fell short, simply reply to this email. It comes straight to us.")
        subject = (f"Thank you — {stars['earned_label']} earned" if stars.get("earned_label")
                   else "How was your journey?")
        return rider, subject, "\n\n".join(parts) + _signature()
    if kind == "declined":
        return rider, f"About your request {b['ref']}", (
            f"Hi {first},\n\nWe're sorry — we can't take this trip"
            f"{': ' + extra['reason'] if extra.get('reason') else ''}. No payment was taken.\n\n"
            f"{_summary(b)}{_stars_back(extra)}\n\nIf another time works, reply to this email and we'll check it for "
            f"you." + _signature())
    if kind == "expired":
        return rider, f"Your hold has lapsed — {b['ref']}", (
            f"Hi {first},\n\nThe time held for your trip has been released because payment wasn't completed. "
            f"No payment was taken. If you still need the ride, book it again on our website: "
            f"{get_settings().public_base_url}\n\n{_summary(b)}{_stars_back(extra)}" + _signature())
    if kind == "cancelled":
        refund, percent = extra.get("refund_cents"), extra.get("percent")
        share = refund_share(percent, b) if percent is not None else ""
        if refund and extra.get("refund_failed"):          # Stripe didn't take it: the owner sends it by hand
            refund_line = (f"Your refund of {money(refund)} ({share}) is being arranged. We will email you as soon "
                           f"as it has been sent; it then usually appears within 5–10 business days.")
        elif refund:
            refund_line = (f"A refund of {money(refund)} ({share}) is on its way to your original payment method. "
                           f"It usually appears within 5–10 business days.")
        elif not extra.get("was_paid"):
            refund_line = "Nothing was charged."
        elif extra.get("actor") == "customer":
            refund_line = ("Under the cancellation terms you booked with, no refund is due this close to pickup.\n"
                           f"{policy}")
        else:
            refund_line = "No refund is due for this cancellation. Reply to this email with any questions."
        why = b.get("cancel_reason") if extra.get("actor") != "customer" else None   # the owner's reason, if given
        return rider, f"Cancelled: {b['ref']}", (
            f"Hi {first},\n\n" + (f"We're sorry — we've had to cancel your trip: {why}" if why else
                                   "Your trip has been cancelled.")
            + f"\n\n{_summary(b)}\n\n{refund_line}{_stars_back(extra)}" + _signature())
    if kind == "owner_cancelled":
        refund = extra.get("refund_cents")
        due = f"{money(refund)} ({extra.get('percent')}% of what they paid, per the terms booked)" if refund else ""
        line = (f"The automatic refund of {due} FAILED. Please send it from the Stripe dashboard: the trip is under "
                f"'Needs Your Attention' until you clear its flag." if refund and extra.get("refund_failed") else
                f"Refund sent automatically: {due}." if refund else
                "Nothing was charged." if not extra.get("was_paid") else "No refund was due under the terms booked.")
        return get_settings().owner_email, f"Rider cancelled {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{_summary(b)}\n\nRider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Reason: {b.get('cancel_reason') or '—'}\n\n{line}\nThe time is free again on your calendar.\n")
    if kind == "late_payment_refunded":                # money the trip wasn't waiting for, sent straight back
        amount, failed = money(extra["refund_cents"]), extra.get("refund_failed")
        doing = "are refunding" if failed else "have refunded"
        when = ("We will email you as soon as the refund has been sent; it then usually appears within 5–10 "
                "business days." if failed else "It usually appears within 5–10 business days.")
        if b["status"] not in ("expired", "cancelled", "declined"):      # paid twice: the trip itself stands
            return rider, f"Your second payment has been refunded — {b['ref']}", (
                f"Hi {first},\n\nThis trip had already been paid for when a second payment of {amount} reached "
                f"us, so we {doing} that second payment in full. {when} Your trip is confirmed as before.\n\n"
                f"{_summary(b)}" + _signature())
        why = {"cancelled": "after this trip was cancelled", "declined": "after this request was declined"}.get(
            b["status"], "after the time held for this trip had been released")
        return rider, f"Your payment has been refunded — {b['ref']}", (
            f"Hi {first},\n\nYour payment of {amount} reached us {why}, so we {doing} it in full. {when}\n\n"
            f"{_summary(b)}\n\nIf you still need the ride, you can reserve it again on our website: "
            f"{get_settings().public_base_url}" + _signature())
    if kind == "refunded":
        return rider, f"Refund issued — {b['ref']}", (
            f"Hi {first},\n\nA refund of {money(extra['refund_cents'])} has been issued to your card. It usually "
            f"appears within 5–10 business days.\n\n{_summary(b)}{_stars_back(extra)}" + _signature())
    if kind == "ride_changed":
        return rider, f"Your ride has been changed — {b['ref']}", (
            f"Hi {first},\n\nYour ride has been changed as asked. {extra['summary']}\n\n{_change_money(extra)}\n\n"
            f"{_summary(b)}\n\nYour trip page always shows the ride as it stands now: {url}" + _signature())
    if kind == "owner_ride_changed":
        moved = (f"Paid {money(extra['paid_cents'])} more" if extra.get("paid_cents") else
                 f"Refund of {money(extra['refund_cents'])} sent automatically" if extra.get("refund_cents") else
                 "Courtesy stop, no charge" if extra.get("courtesy") else "No change to the fare")
        return get_settings().owner_email, f"Ride changed: {b['ref']} — {local_time(b['pickup_at'])}", (
            f"{extra['summary']}\nFare: {money(extra['old_fare_cents'])} → {money(extra['new_fare_cents'])}. "
            f"{moved}.\n\n{_summary(b)}\n{_park(extra)}\n"
            f"Rider: {b['contact_name']} · {b['contact_phone']} · {b['contact_email']}\n"
            f"Your calendar now holds this trip until about {local_time(b['service_end'])} (a cautious estimate of "
            f"when the drop-off is done). {get_settings().public_base_url}/admin\n")
    if kind == "change_not_applied":
        amount = money(extra["refund_cents"])
        when = ("We will email you as soon as the refund has been sent; it then usually appears within 5–10 business "
                "days." if extra.get("refund_failed") else "The refund usually appears within 5–10 business days.")
        return rider, f"Your change couldn't be made — refunded — {b['ref']}", (
            f"Hi {first},\n\nYour payment of {amount} for a change to your ride reached us after the change could no "
            f"longer be made ({extra['summary'].rstrip('.')}), so we have refunded it in full. {when}\n\n"
            f"Your ride as it stands now:\n\n{_summary(b)}\n\nTo change it, open your trip page and look at the "
            f"change again, or call us: {url}" + _signature())
    if kind == "change_proposed":
        ch = extra["change"]
        d = ch["delta_cents"]
        price = (f"It costs {money(d)} more (the fare becomes {money(ch['new_fare_cents'])})." if d > 0 else
                 f"It saves {money(-d)}, refunded to your original payment method." if d < 0 else
                 "There is no charge.")
        return rider, f"A change to your ride to confirm — {b['ref']}", (
            f"Hi {first},\n\nAs we discussed, here is the change to your ride for you to confirm: "
            f"{extra['summary']}\n\n{price}\n\nNothing changes until you confirm it on your trip page, by "
            f"{local_time(datetime.fromisoformat(ch['expires_at']))}:\n"
            f"{url}#change\n\n{_summary(b)}" + _signature())
    raise ValueError(f"unknown email kind {kind}")


def _compose_customer(kind: str, c: dict, extra: dict) -> tuple[str, str, str]:
    """Return (to, subject, body) for a Celeste Stars message about a rider rather than a trip."""
    name = data.STARS["name"]
    first = (c.get("full_name") or "").split()[0] if (c.get("full_name") or "").split() else "there"
    to = c["email"]
    if kind == "stars_code":
        return to, f"Your code for {name}: {extra['code']}", (
            f"Hi {first},\n\nYour code is {extra['code']}. Enter it where you are reserving to use your Stars. "
            f"It works once, for the next {data.STARS['code_minutes']} minutes.\n\nIf you didn't ask for it, you can "
            f"ignore this email: nothing changes without the code." + _signature())
    if kind == "stars_link":
        return to, f"Your {name}", (
            f"Hi {first},\n\nHere is the link to your {name}: your balance, your status and your referral link."
            f"\n{extra['url']}\n\nIt works for {data.STARS['link_days']} days. If you didn't ask for it, you can "
            f"ignore this email." + _signature())
    if kind == "stars_expiry_reminder":
        return to, f"Your {name} expire on {extra['expires_at'].astimezone(LOCAL_TZ):%B %-d}", (
            f"Hi {first},\n\nA reminder that your {extra['balance_label']} expire on "
            f"{extra['expires_at'].astimezone(LOCAL_TZ):%A, %B %-d, %Y}, as it will soon be a year since your last ride "
            f"with us. Your next completed ride keeps them, and every Star you hold can go towards it.\n\n"
            f"Reserve: {get_settings().public_base_url}\nYour Stars: {my_stars_url(c['id'], to)}" + _signature())
    if kind == "stars_referral":
        return to, f"A friend rode with us — {extra['earned_label']} for you", (
            f"Hi {first},\n\nA friend you referred has ridden with {data.BRAND['short']}. Thank you: you earned "
            f"{extra['earned_label']}.\nYour balance: {extra['balance_label']}.\n\n"
            f"Your Stars: {my_stars_url(c['id'], to)}" + _signature())
    raise ValueError(f"unknown email kind {kind}")


def enqueue(conn: psycopg.Connection, kind: str, booking: dict, *, dedupe: str | None = None,
            send_after: datetime | None = None, **extra) -> None:
    """Queue a message, to go at once or, with send_after, not before then (see withdraw)."""
    if booking.get("terminal") and booking.get("pickup_style") == "meet" and "lot" not in extra:
        q = conn.execute("SELECT origin FROM quotes WHERE id = %s", (booking["quote_id"],)).fetchone()
        extra["lot"] = meeting.lot(q["origin"], booking["terminal"]) if q else ""
    to, subject, body = _compose(kind, booking, extra)
    if not to:
        log.warning("no recipient for %s on %s", kind, booking.get("ref"))
        return
    html = _html(kind, booking, extra, subject)
    s = get_settings()
    if s.app_env != "production":
        subject = f"[{s.app_env.upper()}] {subject}"
    conn.execute(
        """INSERT INTO outbox (dedupe_key, booking_id, kind, to_email, subject, body_text, body_html, send_after)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe or f"{kind}:{booking['id']}", booking["id"], kind, to, subject, body, html, send_after),
    )


def enqueue_customer(conn: psycopg.Connection, kind: str, customer: dict, *, dedupe: str,
                     send_after: datetime | None = None, now: datetime | None = None, **extra) -> None:
    """Queue a Celeste Stars message to a rider, not tied to one trip. `now` stamps it with the caller's clock
    (the expiry job and the link limit read that stamp back)."""
    to, subject, body = _compose_customer(kind, customer, extra)
    s = get_settings()
    if s.app_env != "production":
        subject = f"[{s.app_env.upper()}] {subject}"
    conn.execute(
        """INSERT INTO outbox (dedupe_key, booking_id, kind, to_email, subject, body_text, send_after, created_at)
           VALUES (%s, NULL, %s, %s, %s, %s, %s, COALESCE(%s, now())) ON CONFLICT (dedupe_key) DO NOTHING""",
        (dedupe, kind, to, subject, body, send_after, now))


def deliver_now(conn_factory, dedupe_key: str, settings: Settings | None = None) -> str | None:
    """Send one queued message straight away (a sign-in code shouldn't wait for the minute sweep). Returns its
    status, or None if it isn't pending (already sent, or never queued). Call after the queuing commits."""
    s = settings or get_settings()
    with conn_factory() as conn:
        row = conn.execute("SELECT * FROM outbox WHERE dedupe_key = %s AND status = 'pending' "
                           "FOR UPDATE SKIP LOCKED", (dedupe_key,)).fetchone()
        if not row:
            return None
        status, error = _send(row, s)
        conn.execute("""UPDATE outbox SET status = %s, attempts = attempts + 1, last_error = %s,
                            sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END WHERE id = %s""",
                     (status, error, status, row["id"]))
        return status


# What a trip that has ended (cancelled, declined, or its hold lapsed) no longer needs to say, if it hasn't been
# sent yet: an email held up by an email outage must not arrive afterwards with links that no longer work.
STALE_ONCE_ENDED = ("request_received", "payment_link", "finish_payment", "confirmed", "en_route", "arrived")


def withdraw(conn: psycopg.Connection, booking_id, *kinds: str) -> None:
    """Take back messages not sent yet — waiting, or held up and listed for the owner to send by hand — once they no
    longer fit: a reminder to pay once the rider has paid, a receipt or 'on the way' once the trip has ended."""
    conn.execute("""UPDATE outbox SET status = 'withdrawn', last_error = 'no longer needed'
                    WHERE booking_id = %s AND kind = ANY(%s) AND status IN ('pending', 'manual', 'failed')""",
                 (booking_id, list(kinds)))


# ---------------------------------------------------------------- delivery
# When the email service doesn't take an email (it is down or overloaded), it is tried again after these waits:
# soon at first, then further apart, over about eight and a half hours in all. An email still not sent then goes
# to the owner's page, under 'Emails to Send by Hand'.
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2),
               timedelta(hours=6))
MAX_TRIES = len(RETRY_AFTER) + 1


def deliver_pending(conn_factory, settings: Settings | None = None, limit: int = 20,
                    now: datetime | None = None) -> int:
    """Send pending outbox rows that are due. Returns how many were sent."""
    s = settings or get_settings()
    now = now or datetime.now(timezone.utc)
    sent = 0
    with conn_factory() as conn:
        rows = conn.execute(
            """SELECT * FROM outbox WHERE status = 'pending' AND attempts < %s
                   AND (send_after IS NULL OR send_after <= %s)
               ORDER BY created_at, id LIMIT %s FOR UPDATE SKIP LOCKED""",
            (MAX_TRIES, now, limit)).fetchall()
        for row in rows:
            status, error = _send(row, s)
            tries, retry_at = row["attempts"] + 1, None
            if status == "pending":            # not taken this time: try again later, or hand it to the owner
                if tries < MAX_TRIES:
                    retry_at = now + RETRY_AFTER[tries - 1]
                else:
                    status, error = "failed", f"Not sent after {tries} tries over 8 hours — {error}"[:300]
            conn.execute(
                """UPDATE outbox SET status = %s, attempts = %s, last_error = %s,
                       send_after = COALESCE(%s, send_after),
                       sent_at = CASE WHEN %s = 'sent' THEN now() ELSE sent_at END
                   WHERE id = %s""", (status, tries, error, retry_at, status, row["id"]))
            sent += status == "sent"
    return sent


def _send(row: dict, s: Settings) -> tuple[str, str | None]:
    if s.app_env != "production" and row["to_email"].lower() not in s.email_allowlist:
        return "suppressed", "not in EMAIL_ALLOWLIST outside production"
    if not (s.postmark_token and s.email_from):
        return "manual", "email provider not configured — send by hand from admin"
    try:
        r = httpx.post(POSTMARK_URL, timeout=10, headers={
            "X-Postmark-Server-Token": s.postmark_token, "Accept": "application/json"},
            json={"From": s.email_from, "To": row["to_email"], "Subject": row["subject"],
                  "TextBody": row["body_text"], **({"HtmlBody": row["body_html"]} if row.get("body_html") else {}),
                  "MessageStream": "outbound", "ReplyTo": row.get("reply_to") or data.BRAND["email"]})
        if r.status_code == 200:
            return "sent", None
        return ("pending" if r.status_code >= 500 else "failed"), f"postmark {r.status_code}: {r.text[:200]}"
    except httpx.HTTPError as e:
        return "pending", f"network: {e}"[:300]
