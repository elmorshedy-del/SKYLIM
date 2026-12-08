-- Designed emails: the HTML version of a message, sent alongside its plain-text copy (services/email_html.py).
-- NULL for kinds that go as plain text only.
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS body_html text;
