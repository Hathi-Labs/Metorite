-- ============================================================================
-- 852_email_thread_status_label_act_at.sql - the time of the act whose labels
-- the mail server does not have yet (WS-17, Metorite task 6797)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §6.6 · R1 · R5 · R6.
--
-- R1: main holds 850 on 2026-12-26, and open branches hold 849, 851, 860
--   and 861. Check the number again at merge (scripts/premerge.sh).
--
-- Why: an act of the member stays open while the mail server refuses its
--   labels. A rules run can write the status after that and keep the Done.
--   That write moves `classified_at`, the time of the last write. The app must
--   still know which mail came after the act, because the act replaced no label
--   on that mail. One column cannot hold the two times.
--
-- What: one column on `email_thread_status`, nullable, with no default, no
--   CHECK, no index and no backfill.
--   `labels_act_at`: the `now()` of the act that `labels_before` belongs to.
--   It counts only on a DONE, and only while `labels_pushed_at` is not older
--   than `classified_at`. Else, and for NULL, `classified_at` stands for it.
--
-- Rollback: turn `EMAIL_STALE_LABEL_ORGS` off before a rollback to code from
--   before this file. That code can write a new Done and leave this column, and
--   the old time then stands for the new act.
--
-- Who writes it: only `gateway/routes/email/automation/stale_labels.py`, and
--   only with `EMAIL_STALE_LABEL_ORGS` on.
--
-- R6, expand only: old code names no new column, so it runs on the new schema
--   unchanged. `ADD COLUMN` with no default rewrites no row. Idempotent:
--   `ADD COLUMN IF NOT EXISTS`.
--
-- Tenancy (R5): no new table. `email_thread_status` is tenant-scoped with
--   FORCE RLS, and the new column falls under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each status write takes this table. So the file sets `lock_timeout`
--   first. On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_mark_done_r8.py, section 13.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_thread_status
    ADD COLUMN IF NOT EXISTS labels_act_at TIMESTAMPTZ;
