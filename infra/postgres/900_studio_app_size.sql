-- ============================================================================
-- 900_studio_app_size.sql: a Studio app may hold 5 MiB of files, and its
-- manifest 1 MiB (WS-STU STU-CAP-1, task 7349).
--
-- What: five wider CHECKs. Each one keeps its name and its other conditions.
--       Only the number of bytes grows:
--       * `apps_manifest_package` on `apps` (322): 262144 to 1048576.
--       * `apps_draft_files` on `apps` (592): 262144 to 5242880.
--       * `app_versions_files` on `app_versions` (534): 262144 to 5242880.
--       * `studio_draft_revisions_manifest_size` (596): 262144 to 1048576.
--       * `studio_draft_revisions_files` (600): 262144 to 5242880.
--       `studio_draft_revisions_diff_size` stays at 262144. The store writes a
--       short note in place of a larger diff.
-- Why:  owner request of 2026-12-30. The old cap refused a real app.
--       `acb_common/studio_paths.py` holds the same two numbers.
-- Depends on: 322, 534, 592, 596 and 600.
--
-- Expand only (R6): each CHECK allows MORE, so each stored row passes, and old
-- code writes less than the new cap. No column, no row and no trigger changes.
-- Idempotent per infra/postgres/README.md: each CHECK is replaced only while
-- its definition still names 262144. A second run changes nothing. A replay of
-- an old file leaves the wider CHECK alone, because it adds a CHECK only when
-- none has that name.
--
-- ALTER TABLE takes ACCESS EXCLUSIVE. So each CHECK is added NOT VALID, which
-- reads no row under that lock. The old CHECK proved each stored row, and the
-- new one allows more. After the COMMIT, VALIDATE reads the rows under a lock
-- that lets reads and writes go on, as in 148. Each VALIDATE is its own
-- transaction, and does nothing on a CHECK that is valid. The file sets
-- lock_timeout first, as 592 does, and the runner sets it for the session. The
-- runner tries the whole file again on a lock timeout.
--
-- Tenancy (R5): no new table. FORCE RLS and the policies stay as they are.
--
-- The number is taken at build time (R1). On 2026-12-30 main held 888, and
-- open pull requests held 889 to 899. Check it again at merge. Pinned by
-- tests/unit/test_studio_app_size_r8.py, which finds this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $studio_app_size$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'apps'::regclass AND conname = 'apps_manifest_package'
           AND pg_get_constraintdef(oid) LIKE '%262144%'
    ) THEN
        ALTER TABLE apps DROP CONSTRAINT apps_manifest_package;
        ALTER TABLE apps ADD CONSTRAINT apps_manifest_package CHECK (
            format IS DISTINCT FROM 'manifest'
            OR (jsonb_typeof(manifest) = 'object'
                AND jsonb_typeof(manifest -> 'studio') IS NOT DISTINCT FROM 'number'
                AND octet_length(manifest::text) <= 1048576)) NOT VALID;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'apps'::regclass AND conname = 'apps_draft_files'
           AND pg_get_constraintdef(oid) LIKE '%262144%'
    ) THEN
        ALTER TABLE apps DROP CONSTRAINT apps_draft_files;
        ALTER TABLE apps ADD CONSTRAINT apps_draft_files CHECK (
            (draft_files IS NULL
             OR (jsonb_typeof(draft_files) = 'object'
                 AND octet_length(draft_files::text) <= 5242880
                 AND draft_files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (draft_files IS NULL) = (draft_files_sha256 IS NULL)) NOT VALID;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'app_versions'::regclass AND conname = 'app_versions_files'
           AND pg_get_constraintdef(oid) LIKE '%262144%'
    ) THEN
        ALTER TABLE app_versions DROP CONSTRAINT app_versions_files;
        ALTER TABLE app_versions ADD CONSTRAINT app_versions_files CHECK (
            (files IS NULL
             OR (jsonb_typeof(files) = 'object'
                 AND octet_length(files::text) <= 5242880
                 AND files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (files IS NULL) = (files_sha256 IS NULL)) NOT VALID;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'studio_draft_revisions'::regclass
           AND conname = 'studio_draft_revisions_manifest_size'
           AND pg_get_constraintdef(oid) LIKE '%262144%'
    ) THEN
        ALTER TABLE studio_draft_revisions DROP CONSTRAINT studio_draft_revisions_manifest_size;
        ALTER TABLE studio_draft_revisions ADD CONSTRAINT studio_draft_revisions_manifest_size
            CHECK (octet_length(manifest::text) <= 1048576) NOT VALID;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'studio_draft_revisions'::regclass
           AND conname = 'studio_draft_revisions_files'
           AND pg_get_constraintdef(oid) LIKE '%262144%'
    ) THEN
        ALTER TABLE studio_draft_revisions DROP CONSTRAINT studio_draft_revisions_files;
        ALTER TABLE studio_draft_revisions ADD CONSTRAINT studio_draft_revisions_files CHECK (
            (files IS NULL
             OR (jsonb_typeof(files) = 'object'
                 AND octet_length(files::text) <= 5242880
                 AND files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (files IS NULL) = (files_sha256 IS NULL)) NOT VALID;
    END IF;
END
$studio_app_size$;

COMMIT;

ALTER TABLE apps VALIDATE CONSTRAINT apps_manifest_package;
ALTER TABLE apps VALIDATE CONSTRAINT apps_draft_files;
ALTER TABLE app_versions VALIDATE CONSTRAINT app_versions_files;
ALTER TABLE studio_draft_revisions VALIDATE CONSTRAINT studio_draft_revisions_manifest_size;
ALTER TABLE studio_draft_revisions VALIDATE CONSTRAINT studio_draft_revisions_files;
