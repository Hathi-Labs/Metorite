-- ============================================================================
-- 595_studio_record_files_app_version.sql — the app version of a file of a
-- Studio record (WS-STU STU-D13c-3, slice 4771b, task 4771).
--
-- What: one expand-only column on the file store of 523. No new table.
--   1. `studio_record_files.app_version` is a nullable INTEGER with no
--      default. It holds the live version of the app that a render read
--      when it made the file. NULL means that no version is known.
--   2. The CHECK `studio_record_files_app_version` holds NULL or a number
--      of 1 or more, as `apps.live_version` holds.
-- Why:  ai_studio_rows/D13c-3.md, slice 4771b. The serve route
--       (routes/studio/files.py) gave a viewer a file only when the file was
--       made at or after the publish of the live version. A render that read
--       version N and committed after the publish of N+1 passed that compare
--       with a PDF of version N. The route now compares the version on the
--       file with the live version, and a NULL version is closed to each
--       viewer. The owner reads each file, as before.
--       gateway/studio/files_store.py stays the one module that runs SQL on
--       the table. Only the render (`invoke._render_store`) writes a number.
--
-- Depends on: 523_studio_record_files.sql (the table).
--
-- Expand only (R6): one nullable column with no default, and a CHECK that
-- each existing row passes (NULL). No rename, no drop, no NOT NULL, and no
-- backfill. Old code never names the column, so its INSERT writes NULL, and
-- old code still runs on the new schema. A row with NULL stays closed to a
-- viewer. STUDIO_DOCUMENTS_ORGS ships empty, so production holds no render
-- row to fill.
-- Idempotent per infra/postgres/README.md: `ADD COLUMN IF NOT EXISTS`, and the
-- CHECK goes in only while `pg_constraint` lacks its name.
-- The ALTER TABLE takes the ACCESS EXCLUSIVE lock of the table, so the file
-- sets lock_timeout first, as 568 does, and the runner tries the whole file
-- again on a lock timeout.
--
-- Tenant-scoped (R5): no new table. RLS and the policy of 523 and of the
-- generated phases cover the column, and the column holds no tenant id.
--
-- The number is taken at build time (R1): 595 was booked in
-- ~/lanes/migration-book.txt on 2026-12-02, when main held up to 591 (it was 585 at first). Check it
-- again at merge (scripts/premerge.sh). Pinned by
-- tests/unit/test_studio_record_files.py and
-- tests/unit/test_studio_record_files_r8.py, which find this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_record_files ADD COLUMN IF NOT EXISTS app_version INTEGER;

DO $app_version$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('studio_record_files')
           AND conname = 'studio_record_files_app_version'
    ) THEN
        ALTER TABLE studio_record_files
            ADD CONSTRAINT studio_record_files_app_version CHECK (
                app_version IS NULL OR app_version >= 1);
    END IF;
END
$app_version$;

COMMENT ON COLUMN studio_record_files.app_version IS
    'The live app version that the render read (D13c-3). NULL: closed to each viewer.';

COMMIT;
