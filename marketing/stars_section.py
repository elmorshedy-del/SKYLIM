"""Celeste Stars on the home page: the program and, apart from it, referrals (the owner's design draft,
docs/design-drafts/celeste-stars-and-referrals).

Built pages carry a placeholder (page.STARS_SLOT) after The Celeste Standard; the server puts this section in its
place on every request (app/web/site.py), from the Stars settings in force, so the home page follows the owner's
switches in /admin: nothing while the program is off, no word about using Stars at reservation while spending is
off, and no referral band while referrals are off. Every figure comes from the settings, none is written here.
"""
from __future__ import annotations

from html import escape as e
from typing import TYPE_CHECKING

from app.domain.rewards import StarsTerms, count, dollars

from . import images

if TYPE_CHECKING:
    from app.services.rewards import Switches

STAR = ('<svg viewBox="0 0 24 24" aria-hidden="true" class="ic"><path fill="currentColor" d="M12 1.5c.9 6.1 4.4 '
        '9.6 10.5 10.5-6.1.9-9.6 4.4-10.5 10.5C11.1 16.4 7.6 12.9 1.5 12 7.6 11.1 11.1 7.6 12 1.5Z"/></svg>')
PLUS = '<span class="plus" aria-hidden="true"></span>'


def render(terms: StarsTerms, sw: Switches) -> str:
    """The section(s) as HTML, or '' while the program is off."""
    if not sw.on:
        return ""
    return program(terms, sw) + (referrals(terms) if sw.referrals else "")


def _rates(terms: StarsTerms) -> str:
    low, high = terms.percent_back(terms.tiers[0]), terms.percent_back(terms.tiers[-1])
    return e(low) if low == high else f"{e(low)} <small>to</small> {e(high)}"


def _earn(terms: StarsTerms) -> str:
    levels = [f"{terms.percent_back(t)} at {t.name}" for t in terms.tiers]
    by_level = levels[0] if len(levels) == 1 else ", ".join(levels[:-1]) + " and " + levels[-1]
    months = (f" Your level follows what you paid in the last {terms.status_window_months} months."
              if len(levels) > 1 else "")
    return f"Every completed ride earns Stars back: {by_level}.{months} Stars are added once the ride is complete."


def program(terms: StarsTerms, sw: Switches) -> str:
    use = " and use them toward a future fare" if sw.spend else ""
    metrics = []
    if terms.welcome_stars:
        if sw.spend:     # Stars are worth money only where they can be used
            metrics.append((e(terms.money(terms.welcome_stars)), "Welcome Credit",
                            f"{count(terms.welcome_stars)} after your first completed ride"))
        else:
            metrics.append((e(f"{terms.welcome_stars:,}"), "Welcome Stars", "Added after your first completed ride"))
    metrics.append((_rates(terms), "Back in Stars", "Based on your level and what you paid"))
    items = "".join(f'<li><strong class="num">{big}</strong><span><b>{e(title)}</b><br>{e(text)}</span></li>'
                    for big, title, text in metrics)
    how = [("Earn", _earn(terms))]
    if sw.spend:
        cap = f", up to {terms.spend_max_percent}% of a fare" if terms.spend_max_percent else ""
        how.append(("Use", f"When you reserve, from {terms.label(terms.spend_min_stars)}, in steps of "
                           f"{terms.label(terms.spend_step_stars)}{cap}."))
    how.append(("Keep", f"Stars expire after {terms.expiry_months} months without a completed ride. Stars are ride "
                        "credit, not cash."))
    body = "".join(f"<p><b>{e(k)}:</b> {e(v)}</p>" for k, v in how)
    return f"""
<section class="sec stars-home" id="stars" aria-labelledby="stars-h">
  <div class="stars-tx">
    <div class="stars-intro">
      <p class="kicker stars-kicker">{STAR}New Rewards Program</p>
      <h2 id="stars-h" class="h2"><span>Introducing</span> <em>{e(terms.name)}.</em></h2>
      <p class="lede">Your first ride is only the beginning. Earn Stars on completed rides{use}. No separate
        sign-up: just book with your email.</p>
    </div>
    <div class="stars-benefits">
      <ul class="stars-metrics{' one' if len(metrics) == 1 else ''}" aria-label="Rewards at a glance">{items}</ul>
      <details class="stars-more"><summary data-track="stars_home_how">How Stars work {PLUS}</summary>
        <div class="stars-body">{body}<p><a class="link" href="/stars">The full program and its terms</a></p></div>
      </details>
    </div>
  </div>
  <figure class="stars-art">{images.img("stars")}</figure>
</section>"""


def referrals(terms: StarsTerms) -> str:
    brand = terms.name.split()[0]
    rate = terms._rate(terms.referrer_stars_per_dollar)
    return f"""
<section class="stars-ref" id="referrals" aria-labelledby="referral-h">
  <div>
    <p class="kicker">{e(brand)} Referrals</p>
    <h2 id="referral-h">Good Rides Are Worth Sharing.</h2>
    <p class="stars-ref-intro">Send a friend your personal link from My Stars. They get a welcome offer, and you earn
      Stars when they ride.</p>
    <a class="btn btn-line" href="/stars/me" data-track="stars_home_my_stars">Open My Stars</a>
  </div>
  <dl class="stars-ref-offer">
    <div><dt>For Your Friend</dt><dd><strong>Up to {terms.friend_percent}% off</strong>Their first {e(brand)} ride, at
      most {e(dollars(terms.friend_max_cents))}.</dd></div>
    <div><dt>For You</dt><dd><strong>{e(rate)} per $1</strong>They pay on completed rides in their first
      {terms.referrer_months} months.</dd></div>
  </dl>
  <details class="stars-ref-terms"><summary data-track="stars_home_referral_limits">Referral limits {PLUS}</summary>
    <p>The offer is for friends who are new to {e(brand)}. It doesn't add to other offers and never takes a fare below
      what the journey costs us, so on some journeys it is smaller, or nothing. You earn up to
      {e(count(terms.referrer_cap_per_friend))} per friend and {e(count(terms.referrer_cap_per_year))} from referrals a
      year. Stars are ride credit, not cash.</p>
  </details>
</section>"""
