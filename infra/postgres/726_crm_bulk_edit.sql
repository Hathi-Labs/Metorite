-- ============================================================================
-- 726_crm_bulk_edit.sql — the bulk edit of CRM records on the runs of the import
-- (CRX rung 6c, task 6130, epic 2732).
--
-- What:
--   1. `crm_import_runs.kind`: `file` for an import, `bulk` for one change of
--      many records. Each row of today reads as `file`.
--   2. The CHECK of `entity` also takes `deals`, because a bulk edit changes
--      deals too. An import still refuses them in the code.
-- Why:  one mechanism for both. The bulk edit uses the rows, the batches, the job
--       and the Undo of the import. Spec project-docs/specs/crm_complete.md §12 6c.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The new column has a default, so old code writes a row as before. The new
--     CHECK takes each value that the old one takes. No data changes.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, and each CHECK only when it is missing
--   or old. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 716_crm_imports.sql.
-- The number was free on 2026-12-11 (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_bulk_edit_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_import_runs ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'file';

DO $kind$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_import_runs') AND conname = 'crm_import_runs_kind'
    ) THEN
        ALTER TABLE crm_import_runs
            ADD CONSTRAINT crm_import_runs_kind CHECK (kind IN ('file', 'bulk'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_import_runs') AND conname = 'crm_import_runs_entity'
           AND pg_get_constraintdef(oid) LIKE '%deals%'
    ) THEN
        ALTER TABLE crm_import_runs DROP CONSTRAINT IF EXISTS crm_import_runs_entity;
        ALTER TABLE crm_import_runs
            ADD CONSTRAINT crm_import_runs_entity
            CHECK (entity IN ('leads', 'contacts', 'organizations', 'deals'));
    END IF;
END
$kind$;

COMMENT ON TABLE crm_import_runs IS
    'CRX 6a and 6c (tasks 2735 and 6130): one import of a CSV or an Excel file into the '
    'CRM, or one bulk edit of its records (`kind`). Only gateway/routes/crm/imports.py and '
    'bulk_edit.py write it. crm_complete.md 12.';

COMMIT;
