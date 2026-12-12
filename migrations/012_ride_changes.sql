-- Ride changes (docs/RIDE-CHANGES.md) and how a rider meets the chauffeur at the airport.
--
-- From the private trip page a rider changes the stops, the drop-off or the hours of a confirmed ride: one revised
-- total, and only the difference moves — paid on a Stripe Checkout page of its own, or refunded to the payments the
-- ride was paid with. The booking itself is untouched until a change is applied; until then the ride stands as it was.

ALTER TABLE bookings
    ADD COLUMN IF NOT EXISTS stops         jsonb   NOT NULL DEFAULT '[]'::jsonb,  -- [{place, address, courtesy}]
    ADD COLUMN IF NOT EXISTS dropoff_place text,                                   -- once a change moves the drop-off
    ADD COLUMN IF NOT EXISTS revision      integer NOT NULL DEFAULT 0,             -- +1 for every change applied
    ADD COLUMN IF NOT EXISTS courtesy_used boolean NOT NULL DEFAULT false,         -- the one nearby stop on us
    ADD COLUMN IF NOT EXISTS pickup_style  text CHECK (pickup_style IN ('meet', 'curbside')),  -- airport pickups
    ADD COLUMN IF NOT EXISTS terminal      text;

CREATE TABLE IF NOT EXISTS ride_changes (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id     uuid NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    revision       integer NOT NULL,        -- the booking revision it was priced on: it can't apply once that moved
    actor          text NOT NULL,           -- customer | admin
    status         text NOT NULL CHECK (status IN ('quoted', 'awaiting_payment', 'applied', 'expired', 'superseded',
                                                   'not_applied')),
    before         jsonb NOT NULL,          -- the ride as it was: stops, drop-off, hours, meeting point
    after          jsonb NOT NULL,          -- the ride as changed
    summary        text NOT NULL,           -- what changed, in words
    old_fare_cents integer NOT NULL,
    new_fare_cents integer NOT NULL CHECK (new_fare_cents > 0),
    delta_cents    integer NOT NULL,        -- above 0: paid on its own Checkout page; below 0: refunded
    courtesy       boolean NOT NULL DEFAULT false,
    pricing        jsonb NOT NULL,          -- how the total was worked out, for the owner
    service_end    timestamptz NOT NULL,    -- where the trip's own time ends once changed
    refund_status  text CHECK (refund_status IN ('requested', 'failed')),
    expires_at     timestamptz NOT NULL,    -- the quote holds until then; once at Checkout, until the page closes
    created_at     timestamptz NOT NULL DEFAULT now(),
    applied_at     timestamptz,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (delta_cents = new_fare_cents - old_fare_cents)
);
CREATE INDEX IF NOT EXISTS ride_changes_booking_idx ON ride_changes (booking_id, created_at DESC);

-- A change that costs more is a second payment on the booking, tied to the change. A change that costs less is
-- refunded from the ride's payments, newest first: change_refund_cents is the part of a payment given back for
-- changes, so a later cancellation refund and Celeste Stars count only the money that is still the fare.
ALTER TABLE payments
    ADD COLUMN IF NOT EXISTS change_id           uuid REFERENCES ride_changes(id),
    ADD COLUMN IF NOT EXISTS change_refund_cents integer NOT NULL DEFAULT 0 CHECK (change_refund_cents >= 0);
DROP INDEX IF EXISTS payments_one_paid_per_booking;
CREATE UNIQUE INDEX payments_one_paid_per_booking
    ON payments (booking_id) WHERE status IN ('paid', 'partially_refunded') AND change_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS payments_one_paid_per_change
    ON payments (change_id) WHERE status IN ('paid', 'partially_refunded') AND change_id IS NOT NULL;
