-- ============================================================================
-- 825_email_signature_earlier_renders.sql - the last three signatures of a
-- mailbox from before an edit (WS-17 SG-3d, Metorite task 2498)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §23.3.10 (SG-3d), SG-Q4
--   · R1 · R5 · R6.
--
-- R1: on 2026-12-24 main holds 822, the open PRs hold 820 and 823, and the
--   branch of another lane holds 824. Check the number again at merge
--   (scripts/premerge.sh).
--
-- Why: the signature stands in the text of a draft. After an edit of the
--   signature, no code knows the old text, so the send adds the new signature
--   under the old one.
--
-- What: one column on `email_signature_settings`, `earlier_renders jsonb`,
--   nullable, with no default and no backfill. NULL means "none known". The
--   value is a list, newest first, of at most three `{layout, fields}` objects.
--   A CHECK holds the type, the count and the size. The size is three times the
--   CHECK of `fields` (16384), and room for the keys. So a push never fails.
--
-- Who writes it: `signature.save_settings` in the gateway, when the text of the
--   signature changes. Who reads it: `signature.signature_forms`.
--
-- R6, expand only: old code names its columns in the upsert, so it keeps the
--   list and pushes nothing. New code reads the column, and the deploy runs
--   this file before it restarts a service. `ADD COLUMN` with no default
--   rewrites no row. Idempotent: `ADD COLUMN IF NOT EXISTS`, and a guard on the
--   constraint. A second VALIDATE changes nothing.
--
-- Tenancy (R5): no new table. `email_signature_settings` is tenant-scoped with
--   FORCE RLS (393), and the new column falls under its policy. The row goes
--   with its mailbox.
--
-- The locks: `ADD COLUMN` and `ADD CONSTRAINT` take ACCESS EXCLUSIVE for a
--   moment. The table has one row for each mailbox at most. On a lock timeout
--   the runner tries the whole file again.
--
-- Pinned by: tests/unit/test_email_signature_settings_r8.py, which finds this
--   file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE email_signature_settings
    ADD COLUMN IF NOT EXISTS earlier_renders JSONB;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'email_signature_settings'::regclass
           AND conname = 'email_signature_settings_earlier_renders'
    ) THEN
        -- CASE, because `jsonb_array_length` raises on a value that is no list.
        ALTER TABLE email_signature_settings
          ADD CONSTRAINT email_signature_settings_earlier_renders CHECK (
              CASE WHEN jsonb_typeof(earlier_renders) = 'array'
                   THEN jsonb_array_length(earlier_renders) <= 3
                        AND octet_length(earlier_renders::text) <= 51200
                   ELSE earlier_renders IS NULL END) NOT VALID;
    END IF;
END $$;

ALTER TABLE email_signature_settings
    VALIDATE CONSTRAINT email_signature_settings_earlier_renders;
