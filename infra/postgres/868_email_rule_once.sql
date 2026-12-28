-- 868_email_rule_once.sql
--
-- WS-EM ONCE-1, task 7002 (`email_app_master_plan.md` section 27).
--
-- A one-time email rule acts on one mail, then turns itself off.
--   one_time         the rule acts on one mail
--   expires_at       after this time the rule does not run (any member rule)
--   armed_at         when a one-time rule was made or turned on again
--   used_message_id  the mail that holds the claim. NO foreign key on purpose:
--                    a deleted mail must not free a rule that it used
--   used_at          when the mail claimed the rule
--   claimed_by       the run that holds the claim: 'job:<uuid>' or 'hand:<uuid>'
--
-- `reach_outbox.not_before`: a planned push waits until this time. The push of
-- a one-time rule waits for the end of the quiet hours.
--
-- Expand only (R6): each column is nullable or has a constant default, so old
-- code reads and writes both tables as before. Both tables hold FORCE RLS
-- already, and a new column needs no policy (R5). Safe to run again.
-- Check the number again at merge (R1).
-- Fence: tests/unit/test_email_rule_once_r8.py (R8).

BEGIN;

ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS one_time BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS armed_at TIMESTAMPTZ;
ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS used_message_id UUID;
ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS used_at TIMESTAMPTZ;
ALTER TABLE email_rules ADD COLUMN IF NOT EXISTS claimed_by TEXT;

ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS not_before TIMESTAMPTZ;

COMMIT;
