-- 007_celeste_stars.sql — Celeste Stars, the rewards and referral programme (app/services/rewards.py).
--
-- Guarantees enforced HERE, in the database:
--   * the Stars ledger is append-only: a row is never changed or removed; a mistake is put right with a new row
--   * one row per business event: every row carries a unique event key (earn:<booking>, spend:<booking>, ...),
--     so a replayed webhook or a double tap can never post the same Stars twice
--   * a balance never goes negative: customers.stars_balance follows the ledger and is checked >= 0
--   * a booking's charge is its fare less its credits (Stars and a friend's referral discount), and stays > 0

-- ------------------------------------------------------------------ customers
ALTER TABLE customers
    ADD COLUMN IF NOT EXISTS stars_balance   integer NOT NULL DEFAULT 0 CHECK (stars_balance >= 0),
    ADD COLUMN IF NOT EXISTS referral_code   text UNIQUE,          -- their shareable code, made on first need
    ADD COLUMN IF NOT EXISTS referral_active boolean NOT NULL DEFAULT true,   -- the owner can switch a code off
    ADD COLUMN IF NOT EXISTS referred_by     uuid REFERENCES customers(id),   -- set when a referred first ride is paid
    ADD COLUMN IF NOT EXISTS referred_at     timestamptz,
    ADD COLUMN IF NOT EXISTS merged_into     uuid REFERENCES customers(id);   -- the owner merged this email into another
CREATE INDEX IF NOT EXISTS customers_referred_by ON customers (referred_by) WHERE referred_by IS NOT NULL;

-- ------------------------------------------------------------------- the ledger
CREATE TABLE IF NOT EXISTS stars_ledger (
    id          bigserial PRIMARY KEY,
    customer_id uuid NOT NULL REFERENCES customers(id),
    booking_id  uuid REFERENCES bookings(id),
    kind        text NOT NULL CHECK (kind IN ('earned', 'welcome', 'referral', 'spent', 'returned', 'reversed',
                                              'expired', 'adjusted', 'merged')),
    stars       integer NOT NULL CHECK (stars <> 0),            -- + credits the balance, - takes from it
    event_key   text NOT NULL UNIQUE,
    note        text,
    actor       text NOT NULL DEFAULT 'system',                 -- 'system' | 'customer' | 'admin' | 'stripe'
    meta        jsonb NOT NULL DEFAULT '{}'::jsonb,             -- e.g. the rate and amount Stars were earned on
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS stars_ledger_customer ON stars_ledger (customer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS stars_ledger_booking ON stars_ledger (booking_id) WHERE booking_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS stars_ledger_created ON stars_ledger (created_at DESC);

CREATE OR REPLACE FUNCTION stars_ledger_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'stars_ledger is append-only: add a correcting row instead';
END $$;
DROP TRIGGER IF EXISTS stars_ledger_append_only ON stars_ledger;
CREATE TRIGGER stars_ledger_append_only BEFORE UPDATE OR DELETE ON stars_ledger
    FOR EACH ROW EXECUTE FUNCTION stars_ledger_append_only();

-- The balance is the sum of the rows, kept on the customer so it can be locked, read and checked cheaply.
CREATE OR REPLACE FUNCTION stars_ledger_balance() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE customers SET stars_balance = stars_balance + NEW.stars WHERE id = NEW.customer_id;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS stars_ledger_balance ON stars_ledger;
CREATE TRIGGER stars_ledger_balance AFTER INSERT ON stars_ledger
    FOR EACH ROW EXECUTE FUNCTION stars_ledger_balance();

-- ------------------------------------------------------------------- bookings
-- amount_cents stays the amount actually charged, so Stripe Checkout and the webhook's amount check are unchanged.
ALTER TABLE bookings
    ADD COLUMN IF NOT EXISTS fare_cents     integer,                 -- the price before Stars and referral
    ADD COLUMN IF NOT EXISTS stars_spent    integer NOT NULL DEFAULT 0 CHECK (stars_spent >= 0),
    ADD COLUMN IF NOT EXISTS stars_cents    integer NOT NULL DEFAULT 0 CHECK (stars_cents >= 0),
    ADD COLUMN IF NOT EXISTS referral_code  text,                    -- the friend's code this booking used
    ADD COLUMN IF NOT EXISTS referral_cents integer NOT NULL DEFAULT 0 CHECK (referral_cents >= 0);
UPDATE bookings SET fare_cents = amount_cents WHERE fare_cents IS NULL;
ALTER TABLE bookings ALTER COLUMN fare_cents SET NOT NULL;
ALTER TABLE bookings DROP CONSTRAINT IF EXISTS bookings_charge_is_fare_less_credits;
ALTER TABLE bookings ADD CONSTRAINT bookings_charge_is_fare_less_credits
    CHECK (amount_cents = fare_cents - stars_cents - referral_cents);
CREATE INDEX IF NOT EXISTS bookings_customer_idx ON bookings (customer_id, status);

-- ------------------------------------------------------------ email codes
-- A six-digit code proves a rider owns an email before Stars can be used on a new device. Only a keyed hash of
-- the code is stored; it lasts minutes, allows a few attempts and works once.
CREATE TABLE IF NOT EXISTS stars_codes (
    id          bigserial PRIMARY KEY,
    email       text NOT NULL,
    code_hash   text NOT NULL,
    attempts    smallint NOT NULL DEFAULT 0,
    created_at  timestamptz NOT NULL DEFAULT now(),
    expires_at  timestamptz NOT NULL,
    used_at     timestamptz
);
CREATE INDEX IF NOT EXISTS stars_codes_email ON stars_codes (email, created_at DESC);

-- ------------------------------------------------------------- settings
-- The programme's settings as the owner saves them in /admin → Celeste Stars. Each save is a new version; rows
-- are never changed, so the history is complete. With no rows, data.STARS["settings"] applies.
CREATE TABLE IF NOT EXISTS stars_settings (
    version     text PRIMARY KEY,
    settings    jsonb NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS stars_settings_created ON stars_settings (created_at DESC);

-- ------------------------------------------------------------- daily jobs
-- The background sweep runs every minute; a job that must run once a day claims its date here first.
CREATE TABLE IF NOT EXISTS job_runs (
    name    text NOT NULL,
    run_on  date NOT NULL,
    ran_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (name, run_on)
);
