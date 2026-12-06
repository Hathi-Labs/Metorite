-- ============================================================================
-- 625_workflow_runs_record_link.sql - a workflow run names the Studio record
-- that started it (WS-STU D22c-1, Metorite task 2366)
-- ============================================================================
-- Spec: project-docs/specs/ai_studio_rows/D22.md (D22c-1, decision M of
--   task 5064) · R1 · R5 · R6.
--
-- R1: booked as 616, 619, 621, 623, then 625, because other PRs merged first.
--   On 2026-12-04 origin/main held 616
--   as its highest file. Check the number again at merge (premerge.sh).
--
-- Why: the Activity tab of a record shows the runs that the record started.
--   Before this file a run had no link to a package or a record, and the
--   run routes show each run of the org to each member who holds
--   `feature:workflows`. So the door could not read the runs of one record.
--
-- What: three nullable columns on `workflow_runs`, with no default, no
--   CHECK and no foreign key.
--   * `package_id` (UUID): the Studio package of the record.
--   * `record_id` (UUID): the record that started the run.
--   * `change_id` (BIGINT, the type of `studio_record_changes.id`): the
--     history row of the write that caused the run (fix round 3). For a
--     breach it is the last history row that the timer scan read in the same
--     statement. NULL for an update that changed no value (the history writes
--     no row), and for a run with no link.
--   `package_id` and `record_id` are both NULL, or both set. `change_id` is
--   set only with them. The runs read cuts a run by its history row, as the
--   history cuts that row, so a restricted viewer never reads a run of a
--   write that the history hides from it. The partial index
--   `workflow_runs_record_idx` on (package_id, record_id, started_at, id)
--   serves the read of the door. It skips each run with no link.
--
-- Who writes it: only `gateway/routes/workflows/service.py` `start_run`. It
--   checks that each id is a UUID, and the change a positive whole number,
--   before its INSERT. Two callers pass it: `scheduler.scan_due_timers` (a
--   timer breach, from its own read) and `triggers.dispatch_event` (a record
--   event, from the ContextVar of `studio/preview.py`, never from the
--   payload). The door takes the change id from the store
--   (`objects_store.collect_change_ids`), never from a request.
--   Who reads it: `gateway/routes/workflows/record_runs.py`, through the door
--   op `object:<name>.runs`.
--
-- Why the index has no `organization_id`: on a fresh ladder the generated
--   phases add `workflow_runs.organization_id` after the numbered files, so
--   an index that names it would fail there (as 420 and 601). A package id
--   is a UUID of one package of one org, so the read stays in one org. The
--   read also filters on `organization_id`, beside RLS.
--
-- Tenancy (R5): no new table, so `test_tenant_coverage.py` changes nothing.
--   `workflow_runs` keeps its FORCE RLS policy, and the policy covers the
--   new columns. No new policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Expand only (R6): three nullable columns with no default and no backfill,
--   so the ALTER changes only the catalog. The old gateway names each column
--   of its INSERT and never names these, so it writes NULL.
--   The index build is NOT free. CREATE INDEX (not CONCURRENTLY) reads each
--   row of `workflow_runs` while it holds a SHARE lock, so each run write
--   waits for the length of that scan. The old rows hold NULL, so the index
--   stays small, but the scan still reads the whole table, as 420 did. The
--   file runs in one transaction, so CONCURRENTLY is not possible here.
--   Idempotent: ADD COLUMN IF NOT EXISTS and CREATE INDEX IF NOT EXISTS.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and each run
--   writes this table. So the file sets `lock_timeout` first, as 420 does.
--
-- Fences: tests/unit/test_workflow_runs_record_link.py and
--   tests/unit/test_studio_record_runs_read_r8.py (R8), which find this file
--   by CONTENT, never by number (R1).
--
-- Depends on: 132_workflows.sql (the table).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS package_id UUID;
ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS record_id UUID;
ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS change_id BIGINT;

CREATE INDEX IF NOT EXISTS workflow_runs_record_idx
    ON workflow_runs (package_id, record_id, started_at, id)
    WHERE record_id IS NOT NULL;

COMMENT ON COLUMN workflow_runs.package_id IS
    'WS-STU D22c-1. The Studio package of the record that started the run, or NULL. Only service.start_run writes it, for its two callers scheduler.scan_due_timers and triggers.dispatch_event.';
COMMENT ON COLUMN workflow_runs.record_id IS
    'WS-STU D22c-1. The Studio record that started the run, or NULL. Only service.start_run writes it, for its two callers scheduler.scan_due_timers and triggers.dispatch_event.';

COMMENT ON COLUMN workflow_runs.change_id IS
    'WS-STU D22c-1. The studio_record_changes row of the write that caused the run, or the last row that the timer scan read for a breach, or NULL. Only service.start_run writes it. The runs read cuts a run by this row, as the history cuts it.';

COMMIT;
