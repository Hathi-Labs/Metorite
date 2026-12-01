-- ============================================================================
-- 565_pm_intake_duplicate_of_index.sql - the index that serves the ruling arm
-- of the report count (WS-SF SF-4c, Metorite task 4606)
-- ============================================================================
-- Spec: project-docs/specs/software_factory.md §3.4 (SF-4c) · R1 · R5 · R6 ·
--   R7 · R8.
--
-- R1: the lane ledger booked 565 for this task. Another lane holds 564 in an
--   open pull request. Check the number again at merge (scripts/premerge.sh).
--
-- Why: the report count (relations.report_counts_sql) walks back from a task,
--   one step at a time. The merge arm and the link arm look up by the step
--   value, on an index. No index held `pm_intake.duplicate_of_task_id`. So
--   the ruling arm read every duplicate ruling of the org into a MATERIALIZED
--   CTE, and each step of the walk then scanned that CTE. Each open of a
--   task panel paid for all the rulings of the org, and the statement has no
--   timeout.
--
-- What: one partial index, `idx_pm_intake_duplicate_of`, on
--   `duplicate_of_task_id`, for the `duplicate` wrappers only. The ruling arm
--   is now a lateral arm that names `i.duplicate_of_task_id = v.id` and
--   `i.status = 'duplicate'`, so the planner can use the partial index. Few
--   wrappers are duplicates, so the index stays small.
--
-- Why a plain build is safe here: `pm_intake` holds one row for each capture,
--   so the table is small today. The build reads the whole table, and the index
--   keeps the `duplicate` rows only. A plain build takes a SHARE lock: reads
--   pass, and intake writes wait until the build ends.
--   CONCURRENTLY cannot run inside the transaction of the test ladder, and a
--   failed concurrent build leaves an INVALID index that IF NOT EXISTS then
--   keeps. A plain build that fails leaves no index, so the next run of the
--   file builds it again. Migration 498 does the same.
--
-- Expand only (R6): an index changes no row and no column, so old code reads
--   and writes as before. No data change and no other DDL.
--   Idempotent: CREATE INDEX IF NOT EXISTS. A second run changes nothing.
--
-- RLS (R5): `pm_intake` keeps its FORCE RLS and its policy. An index adds no
--   table and no policy, so this file adds no `gen_tenant_migration.EXEMPT`
--   row. Each arm of the count still binds the org itself.
--
-- Never wait for the lock: the file sets `lock_timeout` first, as 498 does.
--   scripts/apply_migrations.sh sets the same value in its prelude. The line
--   here keeps the limit when another tool feeds the file. On a lock timeout
--   the runner tries the whole file again.
--
-- Depends on: 164_projects_intake.sql (the table and the column).
-- Pinned by: tests/unit/test_projects_intake_attach_r8.py (the plan of the
--   count uses this index on each step of the ruling arm) and
--   tests/unit/test_projects_intake_attach.py, which find this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

CREATE INDEX IF NOT EXISTS idx_pm_intake_duplicate_of
    ON pm_intake (duplicate_of_task_id)
    WHERE status = 'duplicate';
