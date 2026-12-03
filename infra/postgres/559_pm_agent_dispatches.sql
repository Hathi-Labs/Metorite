-- ============================================================================
-- 559_pm_agent_dispatches.sql — the dispatch record of SW-108b: one row for
-- each task that an orchestrator gave out from its own open run.
--
-- What: one new table, `pm_agent_dispatches`. The route
--       `POST /projects/agent-runs/{run_id}/dispatches`
--       (gateway/routes/projects/agent_runs.py) is the only writer, and the
--       edge tool `dispatch_task` calls it. A row holds the task, the run of
--       the orchestrator, an optional session label of the lane, who wrote
--       it and when. `used_by_run_id` stays NULL in SW-108b-1. SW-108b-2
--       (task 4579) lets the claim of a lane take an open row and mark it.
--       The row is display data. No gate, holder rule, visibility rule or
--       session key reads it.
-- Why:  WS-MCP SW-108b-1, task 4152, spec
--       project-docs/specs/agent_coordination.md §3.12.10 "The dispatch
--       record". The owner said yes to the table on 2026-11-30 (Q23).
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_tasks), 267_pm_agent_runs.sql (pm_agent_runs) and
--       491_pm_same_org_refs.sql (the function `pm_same_org_ref`). So this
--       file must sort after 491.
--
-- Expand only (R6): one new table, four new indexes and three triggers on
-- the new table. No rename, no drop, no UPDATE, and no change to an existing
-- table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 557_pm_github_writeback.sql. `REFERENCES` comes before `DEFAULT`, because
-- the tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two
-- with no comma between. The foreign key is inline, never
-- `ADD CONSTRAINT <table>_org_fk`, because generated phase 3 adds that name.
-- The org of a new row comes from the DEFAULT, the bound tenant. No GRANT:
-- the roles of 130 hold the default privileges.
-- The same-org guard (task 3846): a foreign key does not hold the
-- organization, because Postgres checks a key with no row security. So the
-- file attaches `pm_same_org_ref` of 491 to each of the three keys, in the
-- shape of 516. A key that names a row of another organization gets 23503
-- for each role, a bypass role too.
-- Each key cascades. A delete of the task, of the dispatcher run or of the
-- run that used the row deletes the row. Never SET NULL on
-- `used_by_run_id`: a row that came back unused would link a second claim.
-- No index names `agent_label`: the label is display data, and no read may
-- find a row by it alone (test_agent_label_fence.py).
-- The number is taken at build time (R1). It is booked for this lane (559,
-- task 4152). Main held 557 on 2026-11-30. Check it again at merge. The
-- tests find this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_agent_run_dispatch_r8.py (`TestTheDispatchRecord`:
-- FORCE RLS as a role that is not a superuser, not the owner and not
-- BYPASSRLS, the route, the cascades and two orgs that never meet),
-- tests/unit/test_pm_fk_same_org_r8.py (the three guards),
-- tests/unit/test_tenant_coverage.py, tests/unit/test_agent_label_fence.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_agent_dispatches (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The task that the orchestrator gave out.
    task_id            UUID NOT NULL
                       REFERENCES pm_tasks (id) ON DELETE CASCADE,
    -- The open run of the orchestrator that gave it out.
    dispatcher_run_id  UUID NOT NULL
                       REFERENCES pm_agent_runs (id) ON DELETE CASCADE,
    -- The session label of the lane, cleaned by
    -- agent_runs.clean_agent_label. 40 is AGENT_LABEL_MAX. Display data only.
    agent_label        TEXT NULL
                       CONSTRAINT pm_agent_dispatches_agent_label_len
                       CHECK (agent_label IS NULL
                              OR char_length(agent_label) BETWEEN 1 AND 40),
    -- The actor of the write: the member of the signed context.
    created_by         TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The run of the lane whose claim took the row (SW-108b-2). NULL while
    -- the row is open.
    used_by_run_id     UUID NULL
                       REFERENCES pm_agent_runs (id) ON DELETE CASCADE,
    CONSTRAINT pm_agent_dispatches_not_self
        CHECK (used_by_run_id IS NULL OR used_by_run_id <> dispatcher_run_id)
);

-- The open rows of one task: the pick of SW-108b-2.
CREATE INDEX IF NOT EXISTS pm_agent_dispatches_open
    ON pm_agent_dispatches (organization_id, task_id)
    WHERE used_by_run_id IS NULL;
-- The cascade of a task delete.
CREATE INDEX IF NOT EXISTS pm_agent_dispatches_task
    ON pm_agent_dispatches (task_id);
-- The cascade of a run delete, for the dispatcher.
CREATE INDEX IF NOT EXISTS pm_agent_dispatches_dispatcher
    ON pm_agent_dispatches (dispatcher_run_id);
-- The cascade of a run delete, for the run that used the row.
CREATE INDEX IF NOT EXISTS pm_agent_dispatches_used_by
    ON pm_agent_dispatches (used_by_run_id)
    WHERE used_by_run_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_dispatches')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_dispatches ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_dispatches FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_dispatches_tenant_isolation ON pm_agent_dispatches;
        CREATE POLICY pm_agent_dispatches_tenant_isolation ON pm_agent_dispatches
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_agent_dispatches_same_org_task_id
    BEFORE INSERT OR UPDATE OF task_id, organization_id ON pm_agent_dispatches
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_tasks', 'task_id');

CREATE OR REPLACE TRIGGER trg_pm_agent_dispatches_same_org_dispatcher_run_id
    BEFORE INSERT OR UPDATE OF dispatcher_run_id, organization_id ON pm_agent_dispatches
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'dispatcher_run_id');

CREATE OR REPLACE TRIGGER trg_pm_agent_dispatches_same_org_used_by_run_id
    BEFORE INSERT OR UPDATE OF used_by_run_id, organization_id ON pm_agent_dispatches
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'used_by_run_id');

COMMENT ON TABLE pm_agent_dispatches IS
    'WS-MCP SW-108b: one task that an orchestrator gave out from its own open run. '
    'Display data only. Only gateway/routes/projects/agent_runs.py writes it. '
    'agent_coordination.md §3.12.10.';

COMMIT;
