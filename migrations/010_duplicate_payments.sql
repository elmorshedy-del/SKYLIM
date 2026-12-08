-- A rider can pay on two of Stripe's payment pages for the same trip (an old one still open in another tab). The
-- second payment can't be 'paid' (one paid payment per booking), so it is recorded as 'duplicate' and refunded in
-- full at once. It keeps that status after the refund; refunded_cents shows what went back.
ALTER TABLE payments DROP CONSTRAINT IF EXISTS payments_status_check;
ALTER TABLE payments ADD CONSTRAINT payments_status_check CHECK (status IN (
    'open', 'paid', 'failed', 'expired', 'refunded', 'partially_refunded', 'duplicate'));
