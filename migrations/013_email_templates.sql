-- The wording of each email as the owner saves it in /admin → Emails (app/services/email_templates.py).
-- Each save is a new version; rows are never changed or removed, so the history is complete. The newest row for an
-- email wins. With no rows — or when the newest is empty, saved by "Back to the original wording" — the wording in
-- data.EMAILS applies.
CREATE TABLE IF NOT EXISTS email_templates (
    id          bigserial PRIMARY KEY,
    key         text NOT NULL,                  -- which email (email_templates.EMAILS)
    fields      jsonb NOT NULL,                 -- {"subject": …, "heading": …, "body": …}; {} = the original
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS email_templates_key ON email_templates (key, id DESC);
