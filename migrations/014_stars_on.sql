-- The owner turned on Celeste Stars, using Stars when reserving, and referrals (13 December 2026). These are the
-- same switches as /admin → Celeste Stars, where any of them can be turned off again; this runs once.
INSERT INTO flags (key, enabled, updated_at)
VALUES ('stars', true, now()), ('stars_spend', true, now()), ('referrals', true, now())
ON CONFLICT (key) DO UPDATE SET enabled = true, updated_at = now();
