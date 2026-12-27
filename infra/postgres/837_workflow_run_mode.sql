-- ============================================================================
-- 837_workflow_run_mode.sql - the mode of a workflow run (WS-FO FO-61a,
-- D241, Metorite task 4475)
-- ============================================================================
-- Spec: project-docs/specs/workflows_app.md §16.5 · R1 · R5 · R6.
--
-- R1: check the number again at merge (scripts/premerge.sh).
--
-- What: one nullable column. 'safe' marks a safe test, which runs only the data
--   steps of a workflow and sends nothing. NULL is every other run.
-- Why: a reader of the run list must see that a safe test sent nothing.
--
-- R6, expand only: a nullable column with no default. Old code names it nowhere,
--   and its inserts leave NULL, which reads as the mode of today.
-- Tenancy (R5): `workflow_runs` has organization_id with FORCE row level
--   security already. A column needs no policy of its own.
-- Idempotent: IF NOT EXISTS, and a guarded constraint.
--
-- Pinned by: tests/unit/test_workflows_safe_test_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS run_mode TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'workflow_runs_run_mode_check'
           AND conrelid = 'workflow_runs'::regclass
    ) THEN
        ALTER TABLE workflow_runs ADD CONSTRAINT workflow_runs_run_mode_check
            CHECK (run_mode IS NULL OR run_mode = 'safe');
    END IF;
END $$;

COMMENT ON COLUMN workflow_runs.run_mode IS
    'safe: a safe test that sent nothing (FO-61a). NULL: every other run.';

COMMIT;
