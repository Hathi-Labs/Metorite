-- ============================================================================
-- 637_email_accounts_history_before.sql - the history mark of a mailbox
-- (WS-17 HIST-2, Metorite task 5263)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §14.4.5b · D-EM-74 · R1 ·
--   R5 · R6.
--
-- R1: the lane booked 634 on 2026-12-05. Main then took 634 (task 5248),
--   and other lanes booked 633, 635 and 636, so the merge of main moved this
--   file to 637. Check the number again at merge (scripts/premerge.sh).
--
-- Why: a member can extend the window of a mailbox after the connect. The
--   older mail that the extend brings in is history. No automatic path acts
--   on history (D-EM-74). A message is history when its `received_at` is
--   before `history_before` and its `created_at` is at or after
--   `history_set_at`. So a row that Metorite held before the first extend
--   never changes its treatment. `import_window.history_sql` is the one
--   owner of that predicate.
--
-- What: two columns on `email_accounts`, `history_before timestamptz` and
--   `history_set_at timestamptz`, each nullable, with no default, no CHECK
--   and no backfill. NULL is a state: the mailbox has no history. Each row of
--   today keeps NULL, so no message becomes history.
--
-- Who writes them: the extend act (`transport/import_history.extend_window`),
--   behind `EMAIL_HISTORY_EXTEND`. HIST-2 reuses `window_chosen_at` of 632,
--   and adds no second copy of it.
-- Who reads them: `scheduler._ACCOUNT_ROW` (the sweep floor) and
--   `import_window.history_sql` (the rules and Reply Zero).
--
-- R6, expand only: old code names no new column, so it runs on the new
--   schema unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`, so a second run changes nothing.
--
-- Tenancy (R5): no new table, so no `gen_tenant_migration.EXEMPT` row.
--   `email_accounts` is tenant-scoped with FORCE RLS, and the new columns
--   fall under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each sync reads this table. So the file sets `lock_timeout` first, as
--   632 does. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_history_extend.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS history_before TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS history_set_at TIMESTAMPTZ;
