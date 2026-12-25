-- ============================================================================
-- 846_email_thread_status_label_tries.sql - the tries to send a refused label
-- again (WS-17, Metorite task 6501, part 2b)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §6.6 · R1 · R5 · R6.
--
-- R1: main held 837 on 2026-12-25, and open branches hold 838 to 845.
--   Check the number again at merge (scripts/premerge.sh).
--
-- Why: a mail server can refuse the label of an act of the member. A sweep
--   sends it again. It must wait longer after each refusal, it must stop at
--   some point, and a restart must not start the count again.
--
-- What: two columns on `email_thread_status`, both nullable, with no default,
--   no CHECK, no index and no backfill.
--   `labels_tried_at`: the time of the last claim of the sweep.
--   `labels_tries`: how many of its tries the mail server refused.
--   Both count only while `labels_tried_at` is not older than `classified_at`,
--   so a newer act starts at zero, and no other writer names them.
--
-- Who writes them: only `gateway/routes/email/automation/label_sweep.py`, and
--   only with `EMAIL_STALE_LABEL_ORGS` on.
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
-- Pinned by: tests/unit/test_email_mark_done_r8.py, section 11.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_thread_status
    ADD COLUMN IF NOT EXISTS labels_tried_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS labels_tries SMALLINT;
