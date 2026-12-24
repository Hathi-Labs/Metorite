-- ============================================================================
-- 609_email_invite_pending.sql — a mail that holds an invite, not yet read
-- (WS-CAL CE-16b).
--
-- What: one nullable column on `email_messages`, `invite_tries`, and one partial
--       index over the rows that wait.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.4, task 4991.
--       The sync moves the provider cursor before it reads the invite. So the
--       row itself keeps the work, and a failed write is read again.
--       NULL means that nothing waits. A number is the count of failed reads.
-- Depends on: 17_email_accounts.sql (email_messages).
--
-- Expand only (R6): a nullable column with no default, so old code never
-- writes it. No rename and no data change.
-- Tenancy (R5): no new table. `email_messages` has FORCE row level security.
-- ⚠️ The lock on `email_messages`: ADD COLUMN takes it until COMMIT, and the
-- index build scans the table. The file waits 5 seconds for the lock and then
-- fails, so the runner tries again (as 600 does).
-- Idempotent per infra/postgres/README.md, one transaction.
-- The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_mail_invites_gmail.py, which finds this
-- file by CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS invite_tries SMALLINT NULL;

CREATE INDEX IF NOT EXISTS idx_email_messages_invite_pending
    ON email_messages (account_id, received_at)
    WHERE invite_tries IS NOT NULL;

COMMENT ON COLUMN email_messages.invite_tries IS
    'CE-16b: not NULL while the invite of this mail waits for the calendar. '
    'The number counts the failed reads.';

COMMIT;
