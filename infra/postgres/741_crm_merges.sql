-- ============================================================================
-- 741 — CRX rung 6b (task 6131): a merge of two CRM records remembers what it moved.
--
-- Spec: project-docs/specs/crm_complete.md §12 6b. Code: routes/crm/merge.py.
--
-- `crm_deleted_records` (727) holds the record that a merge took away. The new column
-- of that row says which record stayed, the rows that moved to it, and the values that
-- it took. The Undo of the merge reads it. NULL: a plain delete.
--
-- Expand only (R6): one nullable column with no default, so no row is rewritten.
--   Old code names its columns, so it reads and writes the table as before.
-- Idempotent: ADD COLUMN IF NOT EXISTS. Never wait for the lock: `lock_timeout`.
-- No policy and no grant: the row level security of 727 covers the column.
-- Depends on: 727_crm_deleted_records.sql.
-- The number was free on 2026-12-11 (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_merge_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_deleted_records ADD COLUMN IF NOT EXISTS merged JSONB NULL;

COMMIT;

RESET lock_timeout;
