-- ============================================================================
-- 662_calendar_entries_sender_auth.sql — the sender check of a mailed invite
-- (WS-CAL CE-16i item 1).
--
-- What: one nullable column on `calendar_entries`, `sender_auth`, with a CHECK
--       on its three words.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.4 rule 8, task
--       5782. A sender can forge a From line. The receiving mail service
--       writes its SPF, DKIM and DMARC result in `Authentication-Results`.
--       The invite writer stores the word for the From domain: `pass`,
--       `fail` or `none`. An invite with `fail` is a stranger's, and the match
--       with a synced copy does not trust it. NULL is a row from before this
--       file, or a row that is not a mailed invite.
-- Depends on: the calendar_entries migrations of WS-CAL (CE-16a).
--
-- Expand only (R6): a nullable column with no default, so the ADD COLUMN
-- rewrites no row, and old code never writes it. The CHECK is added NOT VALID
-- and then validated. Each value is NULL, so the scan is short.
-- Tenancy (R5): no new table. `calendar_entries` keeps its FORCE row level
-- security and its policy.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, and the
-- CHECK only while `pg_constraint` lacks its name. One transaction.
-- The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_invite_sender_auth.py, which finds this
-- file by CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS sender_auth TEXT NULL;

DO $sender_auth$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'calendar_entries_sender_auth'
                     AND conrelid = 'calendar_entries'::regclass) THEN
        ALTER TABLE calendar_entries ADD CONSTRAINT calendar_entries_sender_auth
            CHECK (sender_auth IS NULL OR sender_auth IN ('pass', 'fail', 'none'))
            NOT VALID;
    END IF;
END
$sender_auth$;

ALTER TABLE calendar_entries VALIDATE CONSTRAINT calendar_entries_sender_auth;

COMMENT ON COLUMN calendar_entries.sender_auth IS
    'CE-16i: the sender check of a mailed invite for its From domain: '
    'pass, fail or none. fail makes the invite a stranger''s (rule 8).';

COMMIT;
