-- ============================================================================
-- 805_agent_run_reach.sql — how to reach the live session of a run
-- (FORGE-STEER, task 6526).
--
-- What: `pm_agent_runs.reach`, a JSONB object, nullable, with no default.
--   NULL means that no program reported it, and each row of today is NULL.
-- Why:  task 6524. A member opens the live session that a task started, from
--   the task card. The program that started the session reports it.
--
-- A Resume and a reopen set it to NULL, with the label of the session.
--
-- The keys, each one optional:
--   * `session`      the id of the background session, for `claude attach`
--                    (8 hex characters).
--   * `url`          the Remote Control link of the session, https only.
--   * `account`      the masked Claude account that runs it, a***@example.com.
--   * `name`         the name of the session in the Claude app.
--   * `machine`      the name of the machine, from the box record or the run's host.
--   * `reported_at`  when the report came, by the database clock.
--
-- Expand only (R6): one nullable column with no default, so no row is written
--   again. Old code never names the column.
-- Idempotent: ADD COLUMN IF NOT EXISTS carries its own CHECK.
-- Grants: none. A new column takes the grants of its table.
-- Writer: gateway/routes/projects/agent_reach.py alone.
-- Depends on: 267_pm_agent_runs.sql (the table).
-- The number was booked at build time (R1). Check it again at merge.
-- Fence: tests/unit/test_agent_reach_r8.py (R8).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE pm_agent_runs
    ADD COLUMN IF NOT EXISTS reach JSONB NULL
    CONSTRAINT pm_agent_runs_reach_object
        CHECK (reach IS NULL OR (jsonb_typeof(reach) = 'object'
                                 AND octet_length(reach::text) <= 4096));

COMMENT ON COLUMN pm_agent_runs.reach IS
    'FORGE-STEER (task 6526): how to reach the live session of this run. '
    'Display data only, shown to the run''s own member only. No authorization '
    'check reads it. Only routes/projects/agent_reach.py writes it.';

COMMIT;
