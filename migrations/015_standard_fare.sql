-- The Solo & Couples Rate (data.PRICING["small_party"], docs/PRICE-CHANGES.md): a ride booked at it keeps the
-- standard fare of the same ride beside its own, so the emails, the trip page, the dashboard and a later change know
-- which rate it is and what a larger party would pay. NULL: booked at the standard fare (every ride until now).

ALTER TABLE bookings ADD COLUMN IF NOT EXISTS standard_cents integer CHECK (standard_cents > 0);
