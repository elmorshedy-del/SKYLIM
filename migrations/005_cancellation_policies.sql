-- Cancellation terms the owner sets in /admin (app/services/policy.py). Each save is a new version; rows are
-- never changed or removed, so the history is complete. With no rows, data.POLICY's default applies.
CREATE TABLE IF NOT EXISTS cancellation_policies (
    version     text PRIMARY KEY,
    tiers       jsonb NOT NULL,                 -- [[hours before pickup, percent refunded], ...], earliest first
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cancellation_policies_created ON cancellation_policies (created_at DESC);

-- Every booking keeps the refund windows it was sold with, so a later change never alters its terms.
-- Bookings made before this column existed had free cancellation up to 24 hours before pickup.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refund_tiers jsonb;
UPDATE bookings SET refund_tiers = '[[24, 100]]'::jsonb WHERE refund_tiers IS NULL;
ALTER TABLE bookings ALTER COLUMN refund_tiers SET NOT NULL;
