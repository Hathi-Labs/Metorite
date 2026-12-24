-- ============================================================================
-- 661_email_accounts_invite_backfill.sql — the one-time read of the invites
-- that arrived while the flag was off (WS-CAL CE-16h).
--
-- What: one nullable column on `email_accounts`, `invite_backfill_at`.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.4, task 5781.
--       CALENDAR_INVITES_ORGS went on for every org on 2026-12-09. The sync
--       marks only NEW mail (609, `invite_tries`), so an invite that came
--       before the flip never reached a calendar. The post-sync step
--       (`email_ingestion/mail_invites.py`) marks the old invite mail of a
--       mailbox one time, and then writes the time here. NULL means that the
--       step did not run for this mailbox. A time means that it ran, so a
--       second run marks nothing.
-- Depends on: 17_email_accounts.sql, 609_email_invite_pending.sql.
--
-- Expand only (R6): a nullable column with no default, so old code never
-- writes it, and the ADD COLUMN rewrites no row. No rename and no data change.
-- Tenancy (R5): no new table. `email_accounts` has FORCE row level security.
-- The file waits 5 seconds for the lock and then fails, so the runner tries
-- again (as 609 does).
-- Idempotent per infra/postgres/README.md, one transaction.
-- The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_invite_backfill.py, which finds this file
-- by CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS invite_backfill_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN email_accounts.invite_backfill_at IS
    'CE-16h: when the one-time read marked the old invite mail of this mailbox. '
    'NULL until it ran.';

COMMIT;
