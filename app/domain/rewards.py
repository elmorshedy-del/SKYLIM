"""Celeste Stars: the rules of the rewards and referral programme, with no database or clock of their own.

A Star is worth a fixed number of cents (data.STARS["star_value_cents"], 5¢) and is always shown with its dollar
value, so a rider reads it as money back: "1,240 Stars ($62)". Everything else is a setting the owner can change
in /admin → Celeste Stars, where each save is a new version (services/rewards.py). The starting values live in
data.STARS["settings"].

    earning     1 Star per $1 actually paid (after Stars, discounts and refunds), more at Gold and Black, once the
                trip is completed; a welcome bonus after the first completed ride
    spending    from a minimum, in steps, covering at most a share of the fare, never taking the charge to zero
    referrals   the friend's first ride is a share off (up to a limit); the referrer earns Stars for what the
                friend pays in their first months, within caps per friend and per year
    expiry      a balance expires after a stretch with no completed ride, with a reminder first

Everything a rider or the owner reads about the programme is worded here from the settings, so the words and the
arithmetic can never disagree. Arithmetic is in whole cents and whole Stars; rates are Decimals.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from typing import Iterable, Optional

STRIPE_MIN_CHARGE_CENTS = 50      # Stripe refuses smaller charges, so Stars never take a fare below this
MAX_TIERS = 5
MAX_STARS = 1_000_000             # sanity bound on any single setting or adjustment


class RewardsError(ValueError):
    """The settings (or an owner's entry) don't make sense. The message is written for the owner."""


# ------------------------------------------------------------------ formatting
def dollars(cents: int) -> str:
    """6200 → "$62", 825 → "$8.25", 123456 → "$1,234.56": whole dollars drop the cents."""
    sign = "−" if cents < 0 else ""
    cents = abs(int(cents))
    return f"{sign}${cents // 100:,}" if cents % 100 == 0 else f"{sign}${cents / 100:,.2f}"


def count(stars: int) -> str:
    """1 → "1 Star", 1240 → "1,240 Stars"."""
    return f"{stars:,} Star" + ("" if abs(stars) == 1 else "s")


def add_months(at: datetime, months: int) -> datetime:
    """The same day and time `months` calendar months later (the 31st becomes the month's last day)."""
    month0 = at.month - 1 + months
    year, month = at.year + month0 // 12, month0 % 12 + 1
    return at.replace(year=year, month=month, day=min(at.day, calendar.monthrange(year, month)[1]))


def _decimal(value, what: str) -> Decimal:
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        raise RewardsError(f"{what}: use a number such as 1 or 1.2.")
    if not d.is_finite():
        raise RewardsError(f"{what}: use a number such as 1 or 1.2.")
    return d


def _whole(value, what: str, lo: int = 0, hi: int = MAX_STARS) -> int:
    if isinstance(value, bool):
        raise RewardsError(f"{what}: use a whole number.")
    try:
        n = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, AttributeError):
        raise RewardsError(f"{what}: use a whole number.")
    if not n.is_finite() or n != n.to_integral_value():
        raise RewardsError(f"{what}: use a whole number.")
    n = int(n)
    if not lo <= n <= hi:
        raise RewardsError(f"{what}: use a number from {lo:,} to {hi:,}.")
    return n


# ------------------------------------------------------------------ the programme
@dataclass(frozen=True)
class Tier:
    name: str
    min_spend_cents: int          # paid in the status window to reach this level
    stars_per_dollar: Decimal     # Stars earned per $1 paid at this level
    perks: str = ""               # shown to riders beside the level; empty unless the business can keep it

    def percent_back(self, star_value_cents: int) -> Decimal:
        return (self.stars_per_dollar * star_value_cents).normalize()


@dataclass(frozen=True)
class Credits:
    """How a fare is paid: what a referral takes off, what Stars cover, and what is charged."""
    fare_cents: int
    referral_cents: int = 0
    stars: int = 0
    stars_cents: int = 0
    stars_available: int = 0      # the most Stars this fare could take from the balance (0: none usable)

    @property
    def amount_cents(self) -> int:
        return self.fare_cents - self.referral_cents - self.stars_cents


@dataclass(frozen=True)
class StarsTerms:
    version: str
    star_value_cents: int
    tiers: tuple[Tier, ...]               # lowest first; the first starts at $0
    status_window_months: int
    welcome_stars: int
    spend_min_stars: int
    spend_step_stars: int
    spend_max_percent: int
    spend_below_min_fare: bool
    friend_percent: int
    friend_max_cents: int
    referrer_stars_per_dollar: Decimal
    referrer_months: int
    referrer_cap_per_friend: int
    referrer_cap_per_year: int
    expiry_months: int
    reminder_days: int
    min_fare_cents: int = 0               # the minimum fare (rates.minimum_cents): the floor when spend_below_min_fare is off
    name: str = "Celeste Stars"

    # ----------------------------------------------------------- building
    @classmethod
    def build(cls, version: str, settings: dict, *, star_value_cents: int, min_fare_cents: int = 0,
              name: str = "Celeste Stars") -> "StarsTerms":
        """Settings as stored (data.STARS["settings"] or a saved version) → validated terms.
        Raises RewardsError, worded for the owner, if they don't make sense."""
        s = dict(settings)
        try:
            raw_tiers = list(s["tiers"])
        except (KeyError, TypeError):
            raise RewardsError("Add at least one status level.")
        tiers = []
        for i, t in enumerate(raw_tiers, 1):
            nm = " ".join(str(t.get("name") or "").split())
            spend = t.get("min_spend_cents")
            rate = t.get("stars_per_dollar")
            if not nm and spend in (None, "") and rate in (None, ""):
                continue                                      # an empty row in the editor
            if not nm:
                raise RewardsError(f"Give status level {i} a name.")
            if len(nm) > 20:
                raise RewardsError(f"Keep the level name “{nm}” to 20 characters.")
            tiers.append(Tier(nm, _whole(spend, f"{nm}: spend to reach it (cents)", 0, 100_000_000),
                              _decimal(rate, f"{nm}: Stars per $1"),
                              " ".join(str(t.get("perks") or "").split())[:160]))
        try:
            terms = cls(
                version=version, star_value_cents=int(star_value_cents), tiers=tuple(tiers),
                status_window_months=_whole(s["status_window_months"], "Status window (months)", 1, 36),
                welcome_stars=_whole(s["welcome_stars"], "Welcome bonus"),
                spend_min_stars=_whole(s["spend_min_stars"], "Stars needed before they can be used", 1),
                spend_step_stars=_whole(s["spend_step_stars"], "Stars are used in steps of", 1),
                spend_max_percent=_whole(s["spend_max_percent"], "Most of a fare Stars may pay (%)", 0, 90),
                spend_below_min_fare=bool(s["spend_below_min_fare"]),
                friend_percent=_whole(s["friend_percent"], "Friend's first ride: % off", 0, 50),
                friend_max_cents=_whole(s["friend_max_cents"], "Friend's first ride: most off (cents)", 0, 1_000_000),
                referrer_stars_per_dollar=_decimal(s["referrer_stars_per_dollar"], "Referrer: Stars per $1"),
                referrer_months=_whole(s["referrer_months"], "Referrer earns for (months)", 0, 60),
                referrer_cap_per_friend=_whole(s["referrer_cap_per_friend"], "Referrer: most Stars per friend"),
                referrer_cap_per_year=_whole(s["referrer_cap_per_year"], "Referrer: most Stars a year"),
                expiry_months=_whole(s["expiry_months"], "Stars expire after (months without a ride)", 1, 60),
                reminder_days=_whole(s["reminder_days"], "Reminder before expiry (days)", 1, 120),
                min_fare_cents=int(min_fare_cents), name=name)
        except KeyError as e:
            raise RewardsError(f"A setting is missing: {e.args[0]}.")
        terms.validate()
        return terms

    def validate(self) -> None:
        if not self.tiers:
            raise RewardsError("Add at least one status level.")
        if len(self.tiers) > MAX_TIERS:
            raise RewardsError(f"Use at most {MAX_TIERS} status levels.")
        if self.tiers[0].min_spend_cents != 0:
            raise RewardsError(f"The first level ({self.tiers[0].name}) must start at $0, so every rider has one.")
        names = [t.name.lower() for t in self.tiers]
        if len(set(names)) != len(names):
            raise RewardsError("Give each status level a different name.")
        for lower, higher in zip(self.tiers, self.tiers[1:]):
            if higher.min_spend_cents <= lower.min_spend_cents:
                raise RewardsError(f"{higher.name} must need more spend than {lower.name}.")
            if higher.stars_per_dollar < lower.stars_per_dollar:
                raise RewardsError(f"{higher.name} can't earn fewer Stars per $1 than {lower.name}.")
        for t in self.tiers:
            if not Decimal(0) <= t.stars_per_dollar <= Decimal(10):
                raise RewardsError(f"{t.name}: Stars per $1 must be between 0 and 10.")
            if t.stars_per_dollar.as_tuple().exponent < -2:
                raise RewardsError(f"{t.name}: use at most two decimals for Stars per $1, such as 1.25.")
        if not Decimal(0) <= self.referrer_stars_per_dollar <= Decimal(10):
            raise RewardsError("Referrer: Stars per $1 must be between 0 and 10.")
        if self.referrer_stars_per_dollar.as_tuple().exponent < -2:
            raise RewardsError("Referrer: use at most two decimals for Stars per $1.")
        if self.spend_min_stars % self.spend_step_stars:
            raise RewardsError(f"Stars needed before use ({self.spend_min_stars:,}) must be a whole number of "
                               f"steps of {self.spend_step_stars:,}.")
        if self.reminder_days * 2 > self.expiry_months * 30:
            raise RewardsError("The expiry reminder must come well before the expiry itself.")
        if self.referrer_cap_per_year and self.referrer_cap_per_friend > self.referrer_cap_per_year:
            raise RewardsError("The most Stars per friend can't be more than the most Stars a year.")

    def settings(self) -> dict:
        """The editable settings, as stored (the inverse of build)."""
        return {
            "tiers": [{"name": t.name, "min_spend_cents": t.min_spend_cents,
                       "stars_per_dollar": str(t.stars_per_dollar.normalize()), "perks": t.perks}
                      for t in self.tiers],
            "status_window_months": self.status_window_months, "welcome_stars": self.welcome_stars,
            "spend_min_stars": self.spend_min_stars, "spend_step_stars": self.spend_step_stars,
            "spend_max_percent": self.spend_max_percent, "spend_below_min_fare": self.spend_below_min_fare,
            "friend_percent": self.friend_percent, "friend_max_cents": self.friend_max_cents,
            "referrer_stars_per_dollar": str(self.referrer_stars_per_dollar.normalize()),
            "referrer_months": self.referrer_months, "referrer_cap_per_friend": self.referrer_cap_per_friend,
            "referrer_cap_per_year": self.referrer_cap_per_year, "expiry_months": self.expiry_months,
            "reminder_days": self.reminder_days,
        }

    def same_settings(self, other: "StarsTerms") -> bool:
        return self.settings() == other.settings()

    # ----------------------------------------------------------- value
    def value_cents(self, stars: int) -> int:
        return stars * self.star_value_cents

    def money(self, stars: int) -> str:
        """1240 → "$62"."""
        return dollars(self.value_cents(stars))

    def label(self, stars: int) -> str:
        """1240 → "1,240 Stars ($62)"; always the count with its dollar value."""
        return f"{count(stars)} ({self.money(stars)})"

    def percent_back(self, tier: Optional[Tier] = None) -> str:
        """The share of what is paid that comes back at a level: "5%", "6%", "7%"."""
        t = tier or self.tiers[0]
        return f"{t.percent_back(self.star_value_cents):f}".rstrip("0").rstrip(".") + "%"

    # ----------------------------------------------------------- status
    def tier_for(self, spend_cents: int) -> Tier:
        """The level reached with this much paid in the status window."""
        reached = self.tiers[0]
        for t in self.tiers:
            if spend_cents >= t.min_spend_cents:
                reached = t
        return reached

    def next_tier(self, spend_cents: int) -> Optional[tuple[Tier, int]]:
        """(the next level, cents still to pay to reach it), or None at the top."""
        for t in self.tiers:
            if t.min_spend_cents > spend_cents:
                return t, t.min_spend_cents - spend_cents
        return None

    def status_since(self, now: datetime) -> datetime:
        """The start of the rolling status window."""
        return add_months(now, -self.status_window_months)

    # ----------------------------------------------------------- earning
    @staticmethod
    def _per_dollar(cents: int, rate: Decimal) -> int:
        """Whole Stars for `cents` paid at `rate` Stars per $1, rounded down."""
        if cents <= 0:
            return 0
        return int((Decimal(cents) * rate / 100).to_integral_value(rounding=ROUND_FLOOR))

    def earned(self, paid_cents: int, tier: Tier) -> int:
        """Stars a completed trip earns: per $1 actually paid, at the rider's level."""
        return self._per_dollar(paid_cents, tier.stars_per_dollar)

    def referrer_stars(self, friend_paid_cents: int, *, from_friend: int = 0, this_year: int = 0) -> int:
        """Stars the referrer earns when a referred friend completes a paid trip, within both caps.
        from_friend: Stars already earned from this friend; this_year: from all friends in the last 12 months."""
        stars = self._per_dollar(friend_paid_cents, self.referrer_stars_per_dollar)
        return max(0, min(stars, self.referrer_cap_per_friend - from_friend, self.referrer_cap_per_year - this_year))

    # ----------------------------------------------------------- spending
    def referral_discount(self, fare_cents: int, *, list_cents: Optional[int] = None, floor_cents: int = 0) -> int:
        """What a referred friend's first ride takes off the fare: a share of the regular price (list_cents),
        up to a limit. Offers don't stack: where the fare is already discounted (the introductory offer), the
        friend gets only what their discount adds beyond it. Never below Stripe's minimum charge, nor below a
        floor a quote recorded when prices still had one (floor_cents; quotes priced now record none)."""
        regular = max(list_cents or 0, fare_cents)
        off = min((regular * self.friend_percent + 50) // 100, self.friend_max_cents) - (regular - fare_cents)
        return max(0, min(off, fare_cents - max(floor_cents, STRIPE_MIN_CHARGE_CENTS)))

    def usable(self, balance: int, fare_cents: int, referral_cents: int = 0) -> int:
        """The most Stars that can pay towards this fare: within the balance, the share of the fare Stars may
        cover, the minimum fare (if Stars may not go below it) and Stripe's minimum charge; in whole steps.
        0 if that is less than the minimum to use."""
        base = fare_cents - referral_cents
        room = min((base * self.spend_max_percent) // 100, base - STRIPE_MIN_CHARGE_CENTS)
        if not self.spend_below_min_fare:
            room = min(room, base - self.min_fare_cents)
        if room <= 0 or self.star_value_cents <= 0:
            return 0
        stars = min(balance, room // self.star_value_cents)
        stars -= stars % self.spend_step_stars
        return stars if stars >= self.spend_min_stars else 0

    def why_unusable(self, balance: int, fare_cents: int, referral_cents: int = 0) -> str:
        """Why no Stars can pay towards this fare, as the rider reads it ('' when some can)."""
        if self.usable(balance, fare_cents, referral_cents):
            return ""
        if balance < self.spend_min_stars:
            return f"Stars can be used once you have {self.label(self.spend_min_stars)}."
        base, need = fare_cents - referral_cents, self.spend_min_stars * self.star_value_cents
        if not self.spend_below_min_fare and base - self.min_fare_cents < need:
            return (f"Stars can't be used on this trip: they never bring a fare below our "
                    f"{dollars(self.min_fare_cents)} minimum.")
        if self.spend_max_percent and (base * self.spend_max_percent) // 100 < need:
            return (f"Stars can pay up to {self.spend_max_percent}% of a fare: on this trip that is less than the "
                    f"{self.label(self.spend_min_stars)} needed to use them.")
        return "Stars can't be used on this trip."

    def credits(self, fare_cents: int, *, balance: int = 0, use_stars: bool = False, referred: bool = False,
                list_cents: Optional[int] = None, floor_cents: int = 0) -> Credits:
        """How this fare would be paid: the referral discount first (see referral_discount), then as many Stars
        as may be used."""
        referral = self.referral_discount(fare_cents, list_cents=list_cents, floor_cents=floor_cents) if referred else 0
        available = self.usable(balance, fare_cents, referral)
        stars = available if use_stars else 0
        return Credits(fare_cents, referral, stars, self.value_cents(stars), available)

    # ----------------------------------------------------------- refunds ("Stars follow the money")
    @staticmethod
    def share(stars: int, part_cents: int, whole_cents: int) -> int:
        """`stars` scaled by part/whole, rounded half up: the Stars that follow a share of the money."""
        if whole_cents <= 0 or stars <= 0 or part_cents <= 0:
            return 0
        if part_cents >= whole_cents:
            return stars
        return (stars * part_cents + whole_cents // 2) // whole_cents

    # ----------------------------------------------------------- expiry
    def expires_at(self, last_activity: datetime) -> datetime:
        return add_months(last_activity, self.expiry_months)

    def reminder_at(self, last_activity: datetime) -> datetime:
        return self.expires_at(last_activity) - timedelta(days=self.reminder_days)

    # ----------------------------------------------------------- words
    def tier_lines(self) -> list[str]:
        """One line per level, as riders read them."""
        out = []
        for t in self.tiers:
            reach = "starting membership level" if t.min_spend_cents == 0 else (
                f"{dollars(t.min_spend_cents)}+ in eligible spending over {self.status_window_months} months")
            line = (f"{t.name}: {reach}. {self._rate(t.stars_per_dollar)} per $1 "
                    f"({self.percent_back(t)} back).")
            out.append(line + (f" {t.perks}" if t.perks else ""))
        return out

    @staticmethod
    def _rate(rate: Decimal) -> str:
        r = f"{rate.normalize():f}"
        return f"{r} Star" + ("" if rate == 1 else "s")

    def welcome_line(self) -> str:
        return (f"Welcome bonus: {self.label(self.welcome_stars)} after the first completed ride."
                if self.welcome_stars else "No welcome bonus.")

    def spending_line(self) -> str:
        cap = (f" Redeem Stars for up to {self.spend_max_percent}% of the fare." if self.spend_max_percent else "")
        floor = (f" The minimum fare after redemption is {dollars(self.min_fare_cents)}."
                 if not self.spend_below_min_fare and self.min_fare_cents else "")
        return (f"Redeem Stars at booking once your balance reaches {self.label(self.spend_min_stars)}, "
                f"in increments of {self.label(self.spend_step_stars)}.{cap}{floor}")

    def referral_line(self) -> str:
        friend = f"up to {self.friend_percent}% off their first ride (maximum {dollars(self.friend_max_cents)})"
        mine = (f"you earn {self._rate(self.referrer_stars_per_dollar)} for every $1 they pay in their first "
                f"{self.referrer_months} months, up to {self.label(self.referrer_cap_per_friend)} per friend")
        return f"Share your referral link with a new {self.name.split()[0]} customer to give them {friend}; {mine}."

    def referral_limits(self) -> str:
        """What a friend's welcome never does, in the words riders read wherever the offer is explained."""
        return ("Referral discounts are not added to existing promotions. If a promotion already applies, only the "
                "additional value of the referral discount is applied, if any. Your final discount is shown before payment.")

    def expiry_line(self) -> str:
        return (f"Stars expire after {self.expiry_months} months without a completed ride; we email you "
                f"{self.reminder_days} days before.")

    def words(self) -> dict[str, str]:
        """Named phrases from the settings, for text written elsewhere (the FAQs in data.STARS["faqs"])."""
        return {
            "name": self.name, "brand": self.name.split()[0], "star_value": f"{self.star_value_cents}¢",
            "percent_back": self.percent_back(), "earn_rate": self._rate(self.tiers[0].stars_per_dollar),
            "welcome": self.label(self.welcome_stars),
            "tiers": "; ".join(f"{t.name} from {dollars(t.min_spend_cents)} paid ({self.percent_back(t)} back)"
                               for t in self.tiers[1:]) or f"everyone earns {self.percent_back()} back",
            "status_months": str(self.status_window_months),
            "spend_min": self.label(self.spend_min_stars), "spend_step": self.label(self.spend_step_stars),
            "spend_max_percent": f"{self.spend_max_percent}%",
            "friend_percent": f"{self.friend_percent}%", "friend_max": dollars(self.friend_max_cents),
            "referrer_rate": self._rate(self.referrer_stars_per_dollar), "referrer_months": str(self.referrer_months),
            "referrer_cap_friend": self.label(self.referrer_cap_per_friend),
            "referrer_cap_year": self.label(self.referrer_cap_per_year),
            "expiry_months": str(self.expiry_months), "reminder_days": str(self.reminder_days),
        }

    def summary(self) -> str:
        """The programme in a sentence or two, for the website and emails."""
        welcome = (f" Your first completed ride adds a welcome {self.label(self.welcome_stars)}."
                   if self.welcome_stars else "")
        return (f"Earn {self._rate(self.tiers[0].stars_per_dollar)} for every $1 you pay ({self.percent_back()} "
                f"back), once your ride is complete. Each Star is worth {self.star_value_cents}¢.{welcome} "
                f"There is no account to set up: your Stars belong to the email you book with.")

    def example(self, fare_cents: int = 20_000) -> list[str]:
        """A worked example for the owner's preview."""
        t0 = self.tiers[0]
        earned = self.earned(fare_cents, t0)
        lines = [f"A {dollars(fare_cents)} ride at {t0.name} earns {self.label(earned)}."]
        for t in self.tiers[1:]:
            lines.append(f"At {t.name} the same ride earns {self.label(self.earned(fare_cents, t))}.")
        big = self.usable(10 * fare_cents, fare_cents)
        lines.append(f"On a {dollars(fare_cents)} fare a rider with plenty of Stars can use up to "
                     f"{self.label(big)}, paying {dollars(fare_cents - self.value_cents(big))}." if big else
                     f"On a {dollars(fare_cents)} fare, Stars can't be used with these settings.")
        if self.min_fare_cents:
            low = self.usable(10 * fare_cents, self.min_fare_cents)
            lines.append(f"On a {dollars(self.min_fare_cents)} minimum fare: up to {self.label(low)}"
                         f"{', paying ' + dollars(self.min_fare_cents - self.value_cents(low)) if low else ''}.")
        off = self.referral_discount(fare_cents)
        lines.append(f"A referred friend's first {dollars(fare_cents)} ride costs {dollars(fare_cents - off)}; "
                     f"their referrer then earns {self.label(self.referrer_stars(fare_cents - off))}. The friend's "
                     f"discount doesn't add to the introductory offer: where that offer already took more off, "
                     f"it's the one that applies.")
        return lines


def tiers_from_rows(rows: Iterable[tuple[str, str, str, str]]) -> list[dict]:
    """The owner's editor rows (name, spend in dollars, Stars per $1, perks) as stored tier settings."""
    out = []
    for name, spend, rate, perks in rows:
        if not (name or "").strip() and not (spend or "").strip() and not (rate or "").strip():
            continue
        spend = (spend or "").strip().lstrip("$").replace(",", "") or "0"
        try:
            cents = int((Decimal(spend) * 100).to_integral_value())
        except InvalidOperation:
            raise RewardsError(f"{(name or 'A level').strip()}: write the spend in dollars, such as 1500.")
        out.append({"name": (name or "").strip(), "min_spend_cents": cents,
                    "stars_per_dollar": (rate or "").strip(), "perks": (perks or "").strip()})
    return out
