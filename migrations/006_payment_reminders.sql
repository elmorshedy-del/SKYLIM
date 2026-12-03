-- An email can wait for a set time: the reminder to finish paying reaches only riders who still haven't paid a
-- few minutes after reserving (notifications.enqueue(send_after=...)), and is withdrawn once they pay or cancel.
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS send_after timestamptz;
ALTER TABLE outbox DROP CONSTRAINT IF EXISTS outbox_status_check;
ALTER TABLE outbox ADD CONSTRAINT outbox_status_check
    CHECK (status IN ('pending', 'sent', 'failed', 'manual', 'suppressed', 'withdrawn'));
