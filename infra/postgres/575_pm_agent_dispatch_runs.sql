-- ============================================================================
-- 575_pm_agent_dispatch_runs.sql — the ledger of the cap on live agent runs
-- that the Projects dispatch sink starts.
--
-- What: one new table, `pm_agent_dispatch_runs`. Each row is one run that
--       `gateway/routes/projects/agent_dispatch.py` started: the run id, the
--       member who assigned the task (lowercase), the agent, the task id,
--       the start time, and the close time and close state. The cap counts
--       the open rows of one member. A run closes when its closing write
--       sets `closed_at` by `run_id`.
-- Why:  H-444 gap 1 (task 4693), spec project-docs/specs/
--       project_management_app.md §6.4. The cap read `pm_activities` first.
--       `pm_activities.task_id` cascades, so a task delete removed the
--       "started" row and freed the slot of a live run. `task_id` here has NO
--       foreign key and no cascade. A task delete keeps the row, and the row
--       keeps the task id for the audit.
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_tasks), 161_projects_tenancy.sql (the org of pm_tasks).
--
-- Expand only (R6): one new table, its indexes, one guard function and one
-- trigger. No rename, no drop, and no change to an existing table. Old code
-- names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS, CREATE
-- INDEX IF NOT EXISTS, CREATE OR REPLACE FUNCTION, DROP TRIGGER IF EXISTS and
-- an RLS block guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK.
-- `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The number is booked for task 4693 (R1). Check it again at merge.
-- Pinned by tests/unit/test_projects_agent_dispatch_cap_r8.py, which finds
-- this file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_agent_dispatch_runs (
    run_id           UUID PRIMARY KEY,
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member who assigned the task, lowercase. The cap counts by it.
    -- An empty value is the bucket of runs with no member. Only a cap rule
    -- that admits such a run writes it, and the default rule does not.
    member           TEXT NOT NULL,
    agent            TEXT NOT NULL,
    -- No key on purpose: a task delete must not free the slot of a live run.
    task_id          UUID NOT NULL,
    started_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at        TIMESTAMPTZ NULL,
    close_state      TEXT NULL,
    CONSTRAINT pm_agent_dispatch_runs_member CHECK (member = lower(member)),
    CONSTRAINT pm_agent_dispatch_runs_close
        CHECK ((closed_at IS NULL) = (close_state IS NULL)),
    CONSTRAINT pm_agent_dispatch_runs_close_state
        CHECK (close_state IS NULL OR close_state IN ('finished', 'failed'))
);

-- The count of the cap: the open runs of one member, in the window.
CREATE INDEX IF NOT EXISTS pm_agent_dispatch_runs_open_idx
    ON pm_agent_dispatch_runs (organization_id, member, started_at)
    WHERE closed_at IS NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_dispatch_runs')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_dispatch_runs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_dispatch_runs FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_dispatch_runs_tenant_isolation ON pm_agent_dispatch_runs;
        CREATE POLICY pm_agent_dispatch_runs_tenant_isolation ON pm_agent_dispatch_runs
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_agent_dispatch_runs IS
    'H-444 gap 1: one row for each agent run that the Projects dispatch sink '
    'started. The cap counts the open rows of a member. task_id has no key, '
    'so a task delete keeps the row. Only '
    'gateway/routes/projects/agent_dispatch.py writes it. '
    'project_management_app.md §6.4.';

-- The task id names a task of the SAME organization (R5). It has no foreign
-- key, so tests/unit/test_pm_fk_same_org_r8.py does not list it. The guard
-- runs on an INSERT, and on an UPDATE that changes the task or the org. The
-- close UPDATE changes neither, so it does not run there. The shape is the
-- named guard of 560.
CREATE OR REPLACE FUNCTION pm_agent_dispatch_runs_same_org() RETURNS trigger
LANGUAGE plpgsql AS $fn$
DECLARE
    moved BOOLEAN := TG_OP = 'INSERT';
BEGIN
    IF TG_OP = 'UPDATE' THEN
        moved := NEW.organization_id IS DISTINCT FROM OLD.organization_id
                 OR NEW.task_id IS DISTINCT FROM OLD.task_id;
    END IF;
    IF moved
       AND NOT EXISTS (SELECT 1 FROM pm_tasks
                        WHERE id = NEW.task_id
                          AND organization_id = NEW.organization_id) THEN
        RAISE EXCEPTION 'pm_agent_dispatch_runs: the task is not a task of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pm_agent_dispatch_runs_same_org ON pm_agent_dispatch_runs;
CREATE TRIGGER pm_agent_dispatch_runs_same_org
    BEFORE INSERT OR UPDATE OF organization_id, task_id
    ON pm_agent_dispatch_runs
    FOR EACH ROW EXECUTE FUNCTION pm_agent_dispatch_runs_same_org();

COMMIT;
