-- ============================================================================
-- 814_email_thread_status_label_push.sql - the labels that an act of the
-- member replaced, and the end of its label push (WS-17, Metorite task 6501)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §6.6 · R1 · R5 · R6.
--
-- R1: main held 809 on 2026-12-23, and open branches hold 810 to 813.
--   Check the number again at merge (scripts/premerge.sh).
--
-- Why: a member sets the status of a thread, and the label at the mail server
--   changes a moment later. A sync that read the mail before that moment brings
--   the old label back, and the label learner then undid the act.
--
-- What: two columns on `email_thread_status`, both nullable, with no default,
--   no CHECK, no index and no backfill.
--   `labels_before`: the conversation labels that the last act of the member
--   replaced.
--   `labels_pushed_at`: the act stores its own `classified_at` here. Equal
--   means that the label push did not finish. A later time is the end of the
--   push. The two columns count only while it is not older than
--   `classified_at`, so each later status write ends them.
--
-- Who writes them: only the statement of an act of the member and the mark of
--   its push (`gateway/routes/email/automation/stale_labels.py`), and only with
--   `EMAIL_STALE_LABEL_ORGS` on.
--
-- R6, expand only: old code names no new column, so it runs on the new schema
--   unchanged. `ADD COLUMN` with no default rewrites no row. Idempotent:
--   `ADD COLUMN IF NOT EXISTS`.
--
-- Tenancy (R5): no new table. `email_thread_status` is tenant-scoped with
--   FORCE RLS, and the new columns fall under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each status write takes this table. So the file sets `lock_timeout`
--   first. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_mark_done_r8.py, section 9.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_thread_status
    ADD COLUMN IF NOT EXISTS labels_before TEXT[],
    ADD COLUMN IF NOT EXISTS labels_pushed_at TIMESTAMPTZ;
