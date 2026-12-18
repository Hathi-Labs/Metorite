-- ============================================================================
-- 786_email_messages_thread_refs.sql - the references of an IMAP mail, so a
-- reply joins its conversation (WS-17, Metorite task 5648, Rung 0)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §25, D-EM-76 · R1 · R5 ·
--   R6.
--
-- R1: main held 669 on 2026-12-10, and the box ledger booked 683 (was 677), renumbered to 786 on 2026-12-17 (main held 784, PR 4597 holds 785) (task 5648
--   moved from 657 on the merge with main). Check
--   the number again at merge (scripts/premerge.sh).
--
-- Why: the IMAP parse gave each mail its own Message-ID as `thread_id`, so a
--   reply never joined its parent. The ids of `References` and
--   `In-Reply-To` were never stored, so a repair of stored mail must read
--   them from the server once, and new mail must keep them.
--
-- What: one column on `email_messages`, `thread_refs text[]`, nullable, with
--   no default, no CHECK and no backfill. NULL means "not read yet". An
--   empty array means "read, and no reference". Only the IMAP parse sets it.
--
-- Who writes it: `email_ingestion.persist.upsert_message` (each IMAP mail,
--   with the flag on or off), and `scripts/rethread_imap_mail.py` for stored
--   mail. Who reads it: the re-thread job.
--
-- R6, expand only: old code names no new column, so it runs on the new
--   schema unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`.
--
-- Tenancy (R5): no new table. `email_messages` is tenant-scoped with FORCE
--   RLS, and the new column falls under its policies.
--
-- Never wait for the lock: `ADD COLUMN` takes ACCESS EXCLUSIVE for a moment,
--   and each sync writes this table. So the file sets `lock_timeout` first.
--   On a lock timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_imap_threading_r8.py, which finds this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS thread_refs TEXT[];
