-- ============================================================================
-- 632_email_accounts_window_chosen_at.sql - the time a member chose the sync
-- window of a mailbox (WS-17 HIST-1, Metorite task 5262)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §14.4.5 item 1, §14.4.5b
--   and §14.6.6 · D-EM-54 · D-EM-56 · R1 · R5 · R6.
--
-- R1: the lane booked 632 on 2026-12-05. origin/main held 629 as its
--   highest file, and open PRs held 630 and 631. Check the number again at
--   merge (scripts/premerge.sh).
--
-- Why: `email_ingestion.window_policy.window_max_days(row)` gives the
--   `max_days` of the sync floor of a mailbox. A mailbox with a chosen window
--   may sync back to that window, at most 730 days. A mailbox with no choice
--   keeps the rolling floor of 180 days (D-EM-54). The column tells the two
--   apart. The chosen days are `window_chosen_at - import_since`.
--
-- What: one column on `email_accounts`, `window_chosen_at timestamptz`,
--   nullable, with no default, no CHECK and no backfill. NULL is a state: the
--   member chose no window. Each row of today keeps NULL, so each floor stays
--   at 180 days. A default would make each row claim a choice that nobody
--   made.
--
-- Who writes it: nothing in HIST-1, except the tests. The confirm of EM-S6
--   and the extend act of HIST-2 (task 5263) write it later. HIST-2 reuses
--   this column and adds `history_before` and `history_set_at` in its own
--   file. (Agent decision 2026-12-05, task 5262: the column moved from HIST-2
--   to HIST-1, because HIST-1 builds first.)
-- Who reads it: `scheduler._ACCOUNT_ROW`, for `window_policy.window_max_days`.
--
-- R6, expand only: old code names no new column, so it runs on the new
--   schema unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`, so a second run changes nothing.
--
-- Tenancy (R5): no new table, so no `gen_tenant_migration.EXEMPT` row.
--   `email_accounts` is tenant-scoped with FORCE RLS, and the new column
--   falls under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each sync reads this table. So the file sets `lock_timeout` first, as
--   629 does. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_import_floor.py, which finds this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_accounts
    ADD COLUMN IF NOT EXISTS window_chosen_at TIMESTAMPTZ;
