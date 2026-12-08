# Celeste Stars homepage section concept
Use after The Celeste Standard, before the booking explainer. The section itself is the `.stars` block in `dist/index.html`. The private preview shell and draft note are not part of the production design.
- Production visibility: show only when the program is enabled. Keep the public overview destination at /stars once it resolves.
- Use the active StarsTerms for the welcome Stars, value, rates, tiers and expiry; do not hardcode prototype values in the live homepage. Hide use-at-reservation language and redemption detail while online redemption is disabled, or use the owner-assisted wording only if confirmed. No referral teaser unless referrals are on.
- The current source branch defaults used for this preview are 500 welcome Stars ($25) after the first completed ride, 5%/6%/7% back by tier, and a 50% cap on a fare. Public /stars returned 404 on the live Render site at review.
- No changes to production or SKYLIM.

The launch invitation photo is campaign imagery. It does not imply that Celeste issues a physical card or requires an invitation.

The separate referral band is the `.referral` block. Gate it on the active referrals switch, replace preview amounts with the effective terms, and point the eventual My Stars action to /stars/me once the program is live.

## Files and launch checks

Open [index.html](./index.html) for the combined design. [Celeste Stars](./index.html#stars-heading) is the white editorial section; [Referral](./index.html#referral-heading) is the separate dark band. The invitation artwork and the original font licenses are bundled in `assets/`.

- Do not import the private preview header, disclaimer, or mock links as site navigation. Preserve the program and referral sections as separately gated blocks backed by active production settings. Recheck `/stars` and `/stars/me` before sending visitors there.
- Preview referral terms: 15% off a new rider's first ride up to $50; referrer receives 1 Star per paid $1 from that rider in the first 12 months, capped at 5,000 Stars per friend and 20,000 referral Stars per year. These are draft display examples, not an approval to make live offers. Verify accrual, caps, eligibility, refund handling and compatibility with the protected pricing floor before showing a referral promise.
- No loyalty or referral settings were enabled by this archive. Production changes require separate integration and testing.
