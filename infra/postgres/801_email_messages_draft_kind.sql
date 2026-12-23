-- ============================================================================
-- 801_email_messages_draft_kind.sql - what a draft is: new mail, a reply or a
-- forward (WS-17 SG-5b part 1, Metorite task 2513)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §23.3.6 decisions 4 and 5
--   · R1 · R5 · R6.
--
-- R1: open PRs hold 793 and 798 to 800 on 2026-12-23. Check the number again
--   at merge (scripts/premerge.sh).
--
-- Why: a mailbox can have a short signature for a reply, or none. The send of
--   a stored draft must know what the draft is. No stored header says it, and
--   two rules that read the subject already disagree.
--
-- What: one column on `email_messages`, `draft_kind text`, nullable, with no
--   default and no backfill. NULL means "not recorded". A CHECK holds the
--   three values.
--
-- Who writes it: `drafting._upsert_local_draft`, for each draft that Metorite
--   writes. A save that names no kind keeps the stored one. The sync writes it
--   only to clear it, when a new mail takes the row of an old one
--   (`persist._EMPTY_OTHER_MAIL`). No code reads it in this release.
--
-- R6, expand only: old code names no new column, so it runs on the new schema
--   unchanged. `ADD COLUMN` with no default rewrites no row.
--   Idempotent: `ADD COLUMN IF NOT EXISTS`, and a guard on the constraint. A
--   second VALIDATE changes nothing.
--
-- Tenancy (R5): no new table. `email_messages` is tenant-scoped with FORCE
--   RLS, and the new column falls under its policies.
--
-- The locks: `ADD COLUMN` and `ADD CONSTRAINT` take ACCESS EXCLUSIVE for a
--   moment. NOT VALID keeps the table scan out of that lock. VALIDATE then
--   scans under a lock that lets each read and write go on. So each step is a
--   statement of its own, and this file opens no transaction. On a lock
--   timeout the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_draft_kind_r8.py, which finds this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_messages
    ADD COLUMN IF NOT EXISTS draft_kind TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'email_messages'::regclass
           AND conname = 'email_messages_draft_kind_check'
    ) THEN
        ALTER TABLE email_messages
          ADD CONSTRAINT email_messages_draft_kind_check
          CHECK (draft_kind IN ('new', 'reply', 'forward')) NOT VALID;
    END IF;
END $$;

ALTER TABLE email_messages VALIDATE CONSTRAINT email_messages_draft_kind_check;
