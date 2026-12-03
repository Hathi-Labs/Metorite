-- ============================================================================
-- 531_agent_run_topology.sql - the topology record of a team of agents
-- (WS-MCP SW-115, Metorite task 4154)
-- ============================================================================
-- Spec: project-docs/specs/agent_coordination.md §3.12.11 ("Teams and their
--   topology") and the row SW-115 · R1 · R5 · R6 · R7.
--
-- R1: the lane booked 531 on 2026-11-29, and main held 528. Check the number
--   again at merge (scripts/premerge.sh).
--
-- Why: the owner wants to see each team of agents as a group, labelled with
--   its topology (AMR-8, task 4209). The orchestrator of a team records the
--   topology that it chose on its own run. The map gives it on each session
--   node. With no record, the map UI infers a topology from the roles.
--
-- What: one nullable column on `pm_agent_runs`, and two named CHECKs:
--   * `topology`: NULL, or one of `pipeline`, `router`, `fan_out`,
--     `orchestrator_workers`, `creator_critic`, `hierarchical`, `swarm` and
--     `debate`. `pm_agent_runs_topology_check` holds the eight values.
--   * `pm_agent_runs_topology_on_run`: `topology IS NULL OR kind = 'run'`. A
--     child run (a sub-agent or a job) never holds a topology.
--   The gateway takes the value only from the closed list of its body schema
--   (`agent_runs.RUN_TOPOLOGIES`). Any other value is 422 at the schema.
--
-- Display data only: the topology grants nothing. No authorization check, no
--   visibility rule, no run slot and no session key reads it. So this file
--   adds no index. Fence: tests/unit/test_agent_label_fence.py.
--
-- Who writes it: only `gateway/routes/projects/agent_runs.py`, for a signed
--   agent on its own open run, from the body of
--   `PUT /projects/agent-runs/{id}/plan` (`set_run_plan`). A call with a value
--   replaces it. A call with no value keeps it.
--
-- Expand only (R6): one new nullable column with no default and no
--   backfill, so the ALTER changes only the catalog. Old code names each
--   column of its INSERT, so it never writes this one, and it reads `r.*`
--   with `getattr`, so an extra column changes no old reply. Both CHECKs pass
--   on NULL, so they go in NOT VALID and the file then validates them.
--   Idempotent: ADD COLUMN IF NOT EXISTS, and each CHECK is added only while
--   `pg_constraint` lacks its name. A second run changes nothing.
--
-- Tenancy (R5): `pm_agent_runs` is tenant-scoped, with FORCE RLS and the
--   generated policies. A new column changes neither. So this file adds no
--   table, no policy and no `gen_tenant_migration.EXEMPT` row. The column
--   holds no member address, so the member purge needs no change.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and each run
--   write takes this table. So the file sets `lock_timeout` first, as 470
--   does. On a lock timeout the runner tries the whole file again.
--
-- Depends on: 267_pm_agent_runs.sql (the table), 475_agent_run_child.sql
--   (`kind`).
-- Pinned by: tests/unit/test_agent_label_fence.py and
--   tests/unit/test_agent_map_r8.py, which find this file by CONTENT, never
--   by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE pm_agent_runs ADD COLUMN IF NOT EXISTS topology TEXT NULL;

DO $pm_topology$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_topology_check') THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_topology_check
            CHECK (topology IS NULL
                   OR topology IN ('pipeline', 'router', 'fan_out', 'orchestrator_workers',
                                   'creator_critic', 'hierarchical', 'swarm', 'debate'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'pm_agent_runs_topology_on_run') THEN
        ALTER TABLE pm_agent_runs ADD CONSTRAINT pm_agent_runs_topology_on_run
            CHECK (topology IS NULL OR kind = 'run')
            NOT VALID;
    END IF;
END $pm_topology$;

ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_topology_check;
ALTER TABLE pm_agent_runs VALIDATE CONSTRAINT pm_agent_runs_topology_on_run;

COMMENT ON COLUMN pm_agent_runs.topology IS
    'WS-MCP SW-115. The topology of the team that the agent of this run leads: pipeline, router, fan_out, orchestrator_workers, creator_critic, hierarchical, swarm or debate. Set only on a plain run (kind = run). Display data only: no authorization check, run slot or session key reads it. NULL when the agent recorded none. Only routes/projects/agent_runs.py writes it.';
