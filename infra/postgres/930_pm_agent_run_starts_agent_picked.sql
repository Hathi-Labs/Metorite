-- ============================================================================
-- 930_pm_agent_run_starts_agent_picked.sql: who chose the coding tool of a
-- start order (FORGE-READY-5 and 6, Metorite tasks 7346 and 7487, epic 5929).
--
-- What: one column on the start order of Metorite Forge (705).
--       * `agent_picked`: true when the server picked the coding tool in
--         `agent` at a take, because no person named one. An order that goes on
--         with the work of another one copies the tool and the mark. False when a
--         person named the tool, when `agent` is NULL, and in each row that old
--         code wrote.
-- Why:  the take writes its pick into `agent`. After a lease that ends, the
--       next take read that pick as the choice of a person, and it waited for
--       that tool (project-docs/specs/metorite_forge.md §21.1). Only
--       gateway/routes/projects/agent_run_starts.py writes the column.
-- Depends on: 705_pm_agent_run_starts.sql.
--
-- Expand only (R6): one column with a constant default, so Postgres rewrites no
-- row. Old code names no new column, and its rows read false, which is the
-- behaviour of before. A second run changes nothing.
-- Tenant-scoped (R5): the table keeps its organization_id, FORCE row level
-- security and its policy.
--
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
-- Fence: tests/unit/test_forge_ready_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE pm_agent_run_starts
    ADD COLUMN IF NOT EXISTS agent_picked BOOLEAN NOT NULL DEFAULT false;

COMMIT;
