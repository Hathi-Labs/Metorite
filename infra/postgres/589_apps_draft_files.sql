-- ============================================================================
-- 589_apps_draft_files.sql — the draft files of a Studio package (STU-G8a).
--
-- What: two columns and one CHECK on `apps`. `draft_files` holds the TS and
--       TSX files of the draft of a package, as one JSON object of path to
--       text. `draft_files_sha256` holds the SHA-256 of the canonical JSON of
--       `draft_files`. gateway/studio/packages_store.py is the one writer:
--       `save_draft_files` writes both columns under the row lock.
-- Why:  project-docs/specs/ai_studio_rows/G8.md, section G8a (task 4857), the
--       audit decision of 2026-12-01. One row has one lock, so the save, the
--       hash check, the gate call and a later publish (G8b) share one
--       transaction. Not `app_files` (115): it mirrors the App Workshop disk.
-- Depends on: 114_custom_apps.sql (apps), 322 (apps.format).
--
-- Expand only (R6): two nullable columns with no default, and one CHECK that
-- each old row passes. No rename, no drop and no change to a row.
-- * A nullable column with no default changes only the catalog. The ALTER
--   rewrites no row. An old row reads NULL in both columns.
-- * The old code names neither column. Each INSERT of `apps` writes NULL in
--   both, and the CHECK takes that.
--
-- The CHECK `apps_draft_files` has the shape of `app_versions_files` (534):
-- * Both columns are NULL, or both are set.
-- * `draft_files` is a JSON object, and its jsonb text holds at most 262144
--   bytes (256 KiB). The store holds the same number (`MAX_FILES_BYTES`).
-- * `draft_files_sha256` is 64 lowercase hex digits. The store computes it
--   and never takes it from a caller.
-- A draft changes, so this file adds no trigger that fixes the files.
--
-- Tenancy (R5): `apps` already has the tenant `organization_id` and FORCE RLS
-- with its policy (`generated/01_add_columns.sql`, `generated/03_constraints.sql`
-- and `generated/04_policies.sql`). This file changes neither. So it adds no
-- table, no policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE on `apps`. So
-- the file sets lock_timeout first, as 534 does. On a lock timeout the runner
-- tries the whole file again, and the file is idempotent: ADD COLUMN IF NOT
-- EXISTS, and a DO block on pg_constraint for the CHECK.
--
-- The number is taken at build time (R1): 589 for task 4857 on 2026-12-02,
-- the lowest number free on main (587) and on each open branch: 588 went to
-- PR 3366 first. Check it again at merge. Pinned by
-- tests/unit/test_studio_draft_files_r8.py, which finds this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The columns ─────────────────────────────────────────────────────────
ALTER TABLE apps ADD COLUMN IF NOT EXISTS draft_files JSONB NULL;
ALTER TABLE apps ADD COLUMN IF NOT EXISTS draft_files_sha256 TEXT NULL;

-- ── 2. The CHECK ───────────────────────────────────────────────────────────
DO $apps_draft_files$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'apps'::regclass
           AND conname = 'apps_draft_files'
    ) THEN
        -- 262144 bytes (256 KiB) of jsonb text. The store holds the same number.
        ALTER TABLE apps ADD CONSTRAINT apps_draft_files CHECK (
            (draft_files IS NULL
             OR (jsonb_typeof(draft_files) = 'object'
                 AND octet_length(draft_files::text) <= 262144
                 AND draft_files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (draft_files IS NULL) = (draft_files_sha256 IS NULL));
    END IF;
END
$apps_draft_files$;

COMMENT ON COLUMN apps.draft_files IS
    'The TS and TSX files of the draft of a Studio package, as one JSON object of '
    'path to text (STU-G8a). NULL when the draft has no files. Only '
    'gateway/studio/packages_store.py writes it. project-docs/specs/ai_studio_rows/G8.md.';
COMMENT ON COLUMN apps.draft_files_sha256 IS
    'The SHA-256 of the canonical JSON of draft_files (sorted keys, no whitespace). '
    'NULL when draft_files is NULL. The store computes it.';

COMMIT;
