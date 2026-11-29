-- ============================================================================
-- 529_app_versions_files.sql — the stored files of a tool version (SBX-5a).
--
-- What: two columns, one CHECK and one trigger on `app_versions`.
--       `files` holds the files of a stored user tool, as one JSON object.
--       `files_sha256` holds the SHA-256 of the canonical JSON of `files`.
--       gateway/studio/packages_store.py is the one writer: `publish_version`
--       writes both columns, and `rollback` copies both from the old version.
-- Why:  project-docs/specs/agent_sandbox.md §12.6, decision 1 (task 3804),
--       and §7.2. A user tool is an AI Studio package (D187), so a stored
--       tool is a row of `app_versions`. A new version is a new row.
-- Depends on: 114_custom_apps.sql (app_versions).
--
-- Expand only (R6): two nullable columns with no default, one CHECK that
-- each old row passes, one trigger function and one trigger. No rename, no
-- drop and no change to a row.
-- * A nullable column with no default changes only the catalog. The ALTER
--   rewrites no row. An old row reads NULL in both columns.
-- * The old code names neither column. The INSERT of the App Workshop
--   (`routes/apps/publish.py`) writes NULL in both, and the CHECK takes that.
--
-- The CHECK `app_versions_files`:
-- * Both columns are NULL, or both are set. The spec text names only
--   `files IS NULL OR (...)`. A regex test on a NULL hash gives NULL, and a
--   CHECK passes on NULL. So the CHECK adds a second part, from the delta
--   audit of 2026-11-28: `(files IS NULL) = (files_sha256 IS NULL)`. It
--   refuses a hash with no files, and files with no hash.
-- * `files` is a JSON object, and its jsonb text holds at most 262144 bytes
--   (256 KiB). The store holds the same number (`MAX_FILES_BYTES`).
-- * `files_sha256` is 64 lowercase hex digits. The store computes it and
--   never takes it from a caller.
--
-- The trigger `app_versions_files_fixed` refuses a change of `files` or
-- `files_sha256` after the INSERT, for each role, the table owner too. A
-- stored version never changes. The review move of J2 (`review_status`) and
-- the approval of the App Workshop still pass, because they set neither
-- column. It is BEFORE UPDATE for each row, with no column list, so a change
-- that another trigger makes is refused too.
--
-- Tenancy (R5): `app_versions` already has the tenant `organization_id` and
-- FORCE RLS with its policy (`generated/01_add_columns.sql`,
-- `generated/03_constraints.sql` and `generated/04_policies.sql`). This file
-- changes neither. So it adds no table, no policy and no
-- `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE on
-- `app_versions`. So the file sets lock_timeout first, as 322 does. On a lock
-- timeout the runner tries the whole file again, and the file is idempotent.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, a DO
-- block on pg_constraint for the CHECK (ADD CONSTRAINT has no IF NOT EXISTS),
-- CREATE OR REPLACE FUNCTION, and DROP TRIGGER IF EXISTS before CREATE.
--
-- The number is taken at build time (R1): 529 is the number for task 3804 on
-- 2026-11-28 (520 at build, renumbered above main's 527 by the merge gate). Check it again at merge. Pinned by
-- tests/unit/test_app_versions_files_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The columns ─────────────────────────────────────────────────────────
ALTER TABLE app_versions ADD COLUMN IF NOT EXISTS files JSONB NULL;
ALTER TABLE app_versions ADD COLUMN IF NOT EXISTS files_sha256 TEXT NULL;

-- ── 2. The CHECK ───────────────────────────────────────────────────────────
DO $app_versions_files$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'app_versions'::regclass
           AND conname = 'app_versions_files'
    ) THEN
        -- 262144 bytes (256 KiB) of jsonb text. The store holds the same number.
        ALTER TABLE app_versions ADD CONSTRAINT app_versions_files CHECK (
            (files IS NULL
             OR (jsonb_typeof(files) = 'object'
                 AND octet_length(files::text) <= 262144
                 AND files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (files IS NULL) = (files_sha256 IS NULL));
    END IF;
END
$app_versions_files$;

-- ── 3. The files of a version never change ─────────────────────────────────
CREATE OR REPLACE FUNCTION app_versions_refuse_files_change() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    IF NEW.files IS DISTINCT FROM OLD.files
       OR NEW.files_sha256 IS DISTINCT FROM OLD.files_sha256 THEN
        RAISE EXCEPTION 'app_versions: the files of a stored version cannot change'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS app_versions_files_fixed ON app_versions;
CREATE TRIGGER app_versions_files_fixed
    BEFORE UPDATE ON app_versions
    FOR EACH ROW EXECUTE FUNCTION app_versions_refuse_files_change();

COMMENT ON COLUMN app_versions.files IS
    'The files of a stored user tool, as one JSON object of path to text (SBX-5a). '
    'NULL for an App Workshop version and for a manifest-only package. A trigger '
    'refuses a change. Only gateway/studio/packages_store.py writes it. '
    'project-docs/specs/agent_sandbox.md §12.6.';
COMMENT ON COLUMN app_versions.files_sha256 IS
    'The SHA-256 of the canonical JSON of files (sorted keys, no whitespace). '
    'NULL when files is NULL. The store computes it. A trigger refuses a change.';

COMMIT;
