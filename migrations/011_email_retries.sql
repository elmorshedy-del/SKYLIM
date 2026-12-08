-- Emails are now tried again further apart (notifications.RETRY_AFTER), and one that runs out of tries is listed on
-- the owner's page for sending by hand. Before, an email was tried five times a minute apart and then left waiting
-- for ever, unseen: list the recent ones now so the owner can send them.
UPDATE outbox SET status = 'failed', last_error = 'Not sent after 5 tries — ' || COALESCE(last_error, 'no answer')
WHERE status = 'pending' AND attempts >= 5 AND created_at > now() - interval '7 days';
