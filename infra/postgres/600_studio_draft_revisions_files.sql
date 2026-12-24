-- ============================================================================
-- 600_studio_draft_revisions_files.sql — a draft revision holds the files too
-- (WS-STU G17b, Metorite task 4866).
--
-- What: two columns and one CHECK on `studio_draft_revisions`. `files` holds
--       the TS and TSX files of the draft at that revision, as one JSON
--       object of path to text. `files_sha256` holds the SHA-256 of the
--       canonical JSON of `files`, the hash of `apps.draft_files_sha256`.
--       gateway/studio/packages_store.py is the one writer.
-- Why:  project-docs/specs/ai_studio_rows/G17b.md. G17 (596) keeps the
--       manifest only, so a revert or a rollback of a draft with files lost
--       the files. Each revision now holds the full snapshot.
-- Depends on: 596_studio_draft_revisions.sql (the table),
--             592_apps_draft_files.sql (the hash rule of the draft files).
--
-- Expand only (R6): two nullable columns with no default, and one CHECK that
-- each old row passes. No rename, no drop and no change to a row.
-- * A nullable column with no default changes only the catalog. The ALTER
--   rewrites no row. An old row reads NULL in both columns.
-- * The old code names neither column. Its INSERT writes NULL in both, and
--   the CHECK takes that.
--
-- A NULL in `files` is a revision from before G17b. A revision of a draft
-- with no files holds the empty object `{}` and the hash of `{}`. So the
-- store can tell "no files" from "not known". A revert to a NULL revision
-- keeps the draft files as they are.
--
-- The CHECK `studio_draft_revisions_files` has the shape of
-- `app_versions_files` (534) and `apps_draft_files` (592):
-- * Both columns are NULL, or both are set.
-- * `files` is a JSON object, and its jsonb text holds at most 262144 bytes
--   (256 KiB). The store holds the same number (`MAX_FILES_BYTES`).
-- * `files_sha256` is 64 lowercase hex digits. The store computes it.
-- The store never updates a revision, so this file adds no trigger.
--
-- Tenancy (R5): the table already has the tenant `organization_id` and FORCE
-- RLS with its policy (596, and the four files in `generated/`). This file
-- changes neither. So it adds no table, no policy and no
-- `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE on the table.
-- So the file sets lock_timeout first, as 592 does. On a lock timeout the
-- runner tries the whole file again, and the file is idempotent: ADD COLUMN
-- IF NOT EXISTS, and a DO block on pg_constraint for the CHECK.
--
-- The number is taken at build time (R1): 598 for task 4866 on 2026-12-02, and 600 at merge because main took 599.
-- Main's highest is 596, and 597 is on an open branch. Check it again at
-- merge. Pinned by tests/unit/test_studio_draft_revisions_files_r8.py, which
-- finds this file by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The columns ─────────────────────────────────────────────────────────
ALTER TABLE studio_draft_revisions ADD COLUMN IF NOT EXISTS files JSONB NULL;
ALTER TABLE studio_draft_revisions ADD COLUMN IF NOT EXISTS files_sha256 TEXT NULL;

-- ── 2. The CHECK ───────────────────────────────────────────────────────────
DO $studio_draft_revisions_files$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'studio_draft_revisions'::regclass
           AND conname = 'studio_draft_revisions_files'
    ) THEN
        -- 262144 bytes (256 KiB) of jsonb text. The store holds the same number.
        ALTER TABLE studio_draft_revisions ADD CONSTRAINT studio_draft_revisions_files CHECK (
            (files IS NULL
             OR (jsonb_typeof(files) = 'object'
                 AND octet_length(files::text) <= 262144
                 AND files_sha256 ~ '^[0-9a-f]{64}$'))
            AND (files IS NULL) = (files_sha256 IS NULL));
    END IF;
END
$studio_draft_revisions_files$;

COMMENT ON COLUMN studio_draft_revisions.files IS
    'The TS and TSX files of the draft at this revision, as one JSON object of path '
    'to text (WS-STU G17b). {} for a draft with no files. NULL for a revision from '
    'before G17b. Only gateway/studio/packages_store.py writes it.';
COMMENT ON COLUMN studio_draft_revisions.files_sha256 IS
    'The SHA-256 of the canonical JSON of files (sorted keys, no whitespace), as '
    'apps.draft_files_sha256. NULL when files is NULL. The store computes it.';

COMMIT;
