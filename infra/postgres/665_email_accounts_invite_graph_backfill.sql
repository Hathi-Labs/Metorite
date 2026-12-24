-- ============================================================================
-- 665_email_accounts_invite_graph_backfill.sql — the one-time Outlook read of
-- the invites that arrived while the flag was off (WS-CAL CE-16h2).
--
-- What: one nullable column on `email_accounts`, `invite_graph_backfill_at`.
-- Why:  task 5807. The read of 661 (CE-16h, task 5781) finds old invite mail
--       by its `.ics` row in `email_attachments`. Graph keeps the calendar
--       data of an Outlook meeting mail out of the attachments, so that read
--       marks no Outlook mail, and it still stamps the mailbox done. The
--       post-sync step (`email_ingestion/mail_invites.py`) now lists the
--       meeting mail of an Outlook mailbox through Graph one time, marks the
--       stored rows, and then writes the time here. NULL means that the
--       Outlook read did not run for this mailbox. A Gmail mailbox has no
--       list, so the step never reads or writes this column for it.
--       A separate column, and no UPDATE of 661: the Gmail stamp stays, so no
--       Gmail mail is marked twice.
-- Depends on: 17_email_accounts.sql, 661_email_accounts_invite_backfill.sql.
--
-- Expand only (R6): a nullable column with no default, so old code never
-- writes it, and the ADD COLUMN rewrites no row. No rename and no data change.
-- Tenancy (R5): no new table. `email_accounts` has FORCE row level security.
-- The file waits 5 seconds for the lock and then fails, so the runner tries
-- again (as 661 does).
-- Idempotent per infra/postgres/README.md, one transaction.
-- The number is taken at build time (R1). 663 and 664 are on open branches.
-- Check it again at merge.
-- Pinned by tests/unit/test_calendar_invite_backfill_outlook.py, which finds
-- this file by CONTENT, never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS invite_graph_backfill_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN email_accounts.invite_graph_backfill_at IS
    'CE-16h2: when the one-time Graph read marked the old Outlook invite mail '
    'of this mailbox. NULL until it ran.';

COMMIT;
