-- ============================================================================
-- 887_email_notify_answer.sql - the notice answer of a mail
-- (WN-5 PR 1, Metorite task 7156)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §28 · R1 · R5 · R6.
--
-- R1: 887 is booked in the ledger of the box for task 7156. Check the number
--   again at merge (scripts/premerge.sh).
--
-- Why: the owner must hear about the few mails that cannot wait, and about no
--   other mail. The rules job asks one question about each new mail. This file
--   gives the answer a place. PR 1 tells nobody.
--
-- What: three nullable columns on `email_messages`, with no default, no CHECK,
--   no index and no backfill.
--     notify_answer    'now', 'brief' or 'none'. NULL means "no answer": the
--                      mail was not asked, or the answer was not readable.
--     notify_reason    one key of `notify_flag.REASONS`. NULL with 'none'.
--     notify_asked_at  when the answer was stored.
--
-- Who writes it: only `runner._stamp_processed_watermark`, in the UPDATE that
--   stamps the mail, while the `decide` feature `email.notify` is not off.
--
-- R6, expand only: old code names no new column, so it runs on the new schema
--   unchanged. `ADD COLUMN` with no default rewrites no row. Safe to run again.
--
-- Tenancy (R5): no new table. `email_messages` is tenant-scoped with FORCE RLS,
--   and the new columns fall under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each sync writes this table. So the file sets `lock_timeout` first. On
--   a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_notify_flag_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS notify_answer TEXT,
    ADD COLUMN IF NOT EXISTS notify_reason TEXT,
    ADD COLUMN IF NOT EXISTS notify_asked_at TIMESTAMPTZ;
