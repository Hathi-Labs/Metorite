-- ============================================================================
-- 789_email_thread_status_approval_ask.sql - the approval mark of a Needs
-- Reply thread (AROH-APR, APR-2, Metorite task 6425)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §26.3 · R1 · R5 · R6.
--
-- R1: main held 787 on 2026-12-21, and open PR 4713 holds 788. Check the
--   number again at merge (scripts/premerge.sh).
--
-- Why: a senior executive gets 200 to 300 mails a day, mostly on Cc. An ask
--   to approve a thing sinks among the other Needs Reply threads. The mark
--   lets My Day and Email put those threads first (§26.0).
--
-- What: one column on `email_thread_status`, `approval_ask boolean`,
--   nullable, with no default, no CHECK, no index and no backfill. NULL means
--   "not asked". TRUE means the newest status ask found an approval ask.
--   A reader shows the mark only when `status = 'NEEDS_REPLY'` (§26.3 item 5).
--
-- Who writes it: only `replyzero._upsert_thread_status`, for a decided status
--   write while `EMAIL_APPROVAL_ASK_ORGS` lists the org. The other writers of
--   the table (Mark done, Dismiss, Reopen, Fix, the filed FYI write, the
--   follow-up job, the task link) do not name it (§26.3 item 4).
--
-- R6, expand only: old code names no new column, so it runs on the new
--   schema unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`.
--
-- Tenancy (R5): no new table. `email_thread_status` is tenant-scoped with
--   FORCE RLS, and the new column falls under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each status write takes this table. So the file sets `lock_timeout`
--   first. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_approval_ask_r8.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_thread_status
    ADD COLUMN IF NOT EXISTS approval_ask BOOLEAN;
