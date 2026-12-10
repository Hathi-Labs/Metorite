-- ============================================================================
-- 686_pm_agent_run_starts.sql — the start order of Metorite Forge (FORGE-3).
--
-- What: one new table, `pm_agent_run_starts`.
--       * A row is one start order: "start agent X on task Z, at this seat".
--         It hangs from an agent run, as the notices (655) and the strands
--         (305) do. One run can have more than one order over its life: the
--         first start, and one after each answer (FORGE-6).
--       * `seat_connection_id` is one agent connection that has a row in the
--         machine record (539). The route checks that the seat is a seat of the
--         member who orders (the person check, `forge_checks.py`).
--       * `state` holds the seven states of the spec now, so FORGE-4 and
--         later slices need no swap of the CHECK. FORGE-3 writes `waiting`.
--       * A read derives `cancelled` for an order that is 24 hours old and
--         has not run. No sweeper writes it.
--       Only gateway/routes/projects/agent_run_starts.py writes the table.
-- Why:  epic 5929, task 5956 (FORGE-3), spec
--       project-docs/specs/metorite_forge.md §4.3, §4.4 and §14.2 FORGE-3.
-- Depends on: 130_org_access_control.sql (organization), 267_pm_agent_runs.sql
--       (pm_agent_runs), 146_projects.sql (pm_tasks) and 491_pm_same_org_refs.sql (the
--       function `pm_same_org_ref`). So this file must sort after 491.
--
-- Expand only (R6): one new table, four indexes and two triggers on the new
-- table. No rename, no drop, no UPDATE, and no change to an existing table.
-- Old code names no new object. The table is empty at create, so a plain
-- CREATE INDEX blocks nothing, and the file needs no CONCURRENTLY.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 655_pm_agent_run_notices.sql. The policy reads the setting in the NULLIF
-- form of 608, so a reused connection that reads '' finds no row and raises
-- no 22P02. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet
-- in tests/unit/test_tenancy_boundary.py matches the two with no comma
-- between. The foreign key is inline, never `ADD CONSTRAINT <table>_org_fk`,
-- because generated phase 3 adds that name. The org of a new row comes from
-- the DEFAULT, the bound tenant. No GRANT: the roles of 130 hold the default
-- privileges.
-- The same-org guard (task 3846): Postgres checks a foreign key with no row
-- security. So the file attaches `pm_same_org_ref` of 491 to `run_id` and to
-- `task_id`, in the shape of 655. A key that names a row of another
-- organization gets 23503 for each role, a bypass role too.
-- `seat_connection_id` and `moved_from` have no foreign key. A seat is a
-- record of where the order went, and it stays after the connection goes.
-- FORGE-20 writes `moved_from`, and the slice that adds its key adds its
-- guard.
-- The number is taken at build time (R1). Main held 685 on 2026-12-10, and
-- no open pull request held 686. Check it again at merge. The tests find
-- this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_forge_starts_r8.py (FORCE RLS as the app role, the
-- routes, two orgs that never meet), tests/unit/test_forge_checks_r8.py,
-- tests/unit/test_pm_fk_same_org_r8.py (the two guards),
-- tests/unit/test_tenant_coverage.py, tests/unit/test_tenancy_boundary.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_agent_run_starts (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The run that the order starts. A delete of the run deletes its orders.
    run_id             UUID NOT NULL
                       REFERENCES pm_agent_runs (id) ON DELETE CASCADE,
    task_id            UUID NOT NULL
                       REFERENCES pm_tasks (id) ON DELETE CASCADE,
    -- The person who ordered it, in lower case. The job acts as that person.
    member_email       TEXT NOT NULL
                       CONSTRAINT pm_agent_run_starts_member_len
                       CHECK (member_email <> '' AND char_length(member_email) <= 320),
    -- The screen or the client that sent the order. FORGE-3 writes `member`.
    ordered_by         TEXT NOT NULL
                       CONSTRAINT pm_agent_run_starts_ordered_by_shape
                       CHECK (ordered_by ~ '^[a-z0-9][a-z0-9:_.-]{0,79}$'),
    -- The seat: one agent connection with a machine record. NULL until
    -- Metorite picks a seat.
    seat_connection_id UUID NULL,
    -- The key of a CLI (`claude`, `codex`, `custom:<name>`). NULL: the
    -- default of the seat.
    agent              TEXT NULL
                       CONSTRAINT pm_agent_run_starts_agent_shape
                       CHECK (agent IS NULL OR agent ~ '^[a-z0-9][a-z0-9:_.-]{0,63}$'),
    -- The label of an allowed folder, never a path. FORGE-4 fills it.
    folder             TEXT NULL
                       CONSTRAINT pm_agent_run_starts_folder_len
                       CHECK (folder IS NULL OR (char_length(folder) BETWEEN 1 AND 80
                              AND folder !~ '[\x01-\x1f\x7f-\x9f]')),
    kind               TEXT NOT NULL DEFAULT 'work'
                       CONSTRAINT pm_agent_run_starts_kind_check
                       CHECK (kind IN ('work', 'answer', 'fix', 'verify')),
    state              TEXT NOT NULL DEFAULT 'waiting'
                       CONSTRAINT pm_agent_run_starts_state_check
                       CHECK (state IN ('waiting', 'taken', 'running', 'stopping',
                                        'ended', 'refused', 'cancelled')),
    -- A closed word: what a `waiting` order waits for, or why it was refused.
    reason             TEXT NULL
                       CONSTRAINT pm_agent_run_starts_reason_shape
                       CHECK (reason IS NULL OR reason ~ '^[a-z][a-z_]{0,39}$'),
    result             TEXT NULL
                       CONSTRAINT pm_agent_run_starts_result_check
                       CHECK (result IS NULL OR result IN ('done', 'failed', 'stopped',
                                                           'limit', 'signed_out', 'lost')),
    lease_until        TIMESTAMPTZ NULL,
    -- The `instance` of the Foreman that took the order: 16 hex characters.
    taken_by_instance  TEXT NULL
                       CONSTRAINT pm_agent_run_starts_instance_shape
                       CHECK (taken_by_instance IS NULL OR taken_by_instance ~ '^[0-9a-f]{16}$'),
    -- The counts of sub-agents: running, done and failed.
    subagents          JSONB NOT NULL DEFAULT '{}'::jsonb
                       CONSTRAINT pm_agent_run_starts_subagents_shape
                       CHECK (jsonb_typeof(subagents) = 'object'
                              AND (subagents - ARRAY['running', 'done', 'failed']) = '{}'::jsonb),
    commit_sha         TEXT NULL
                       CONSTRAINT pm_agent_run_starts_commit_shape
                       CHECK (commit_sha IS NULL OR commit_sha ~ '^[0-9a-f]{7,64}$'),
    -- The order that this one replaces (FORGE-20).
    moved_from         UUID NULL,
    made_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    taken_at           TIMESTAMPTZ NULL,
    running_at         TIMESTAMPTZ NULL,
    ended_at           TIMESTAMPTZ NULL
);

-- The second lock of §4.5: at most one open order for each run.
CREATE UNIQUE INDEX IF NOT EXISTS pm_agent_run_starts_one_open_per_run
    ON pm_agent_run_starts (run_id)
    WHERE state IN ('waiting', 'taken', 'running', 'stopping');
-- The sync read of FORGE-4: the open orders of one seat.
CREATE INDEX IF NOT EXISTS pm_agent_run_starts_seat_open
    ON pm_agent_run_starts (organization_id, seat_connection_id)
    WHERE state IN ('waiting', 'taken', 'running', 'stopping');
-- The read of one task, newest first, and the CASCADE of a task delete.
CREATE INDEX IF NOT EXISTS pm_agent_run_starts_task
    ON pm_agent_run_starts (task_id, made_at);
-- The CASCADE of a run delete.
CREATE INDEX IF NOT EXISTS pm_agent_run_starts_run
    ON pm_agent_run_starts (run_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_run_starts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_run_starts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_run_starts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_run_starts_tenant_isolation ON pm_agent_run_starts;
        CREATE POLICY pm_agent_run_starts_tenant_isolation ON pm_agent_run_starts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_agent_run_starts_same_org_run_id
    BEFORE INSERT OR UPDATE OF run_id, organization_id ON pm_agent_run_starts
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'run_id');

CREATE OR REPLACE TRIGGER trg_pm_agent_run_starts_same_org_task_id
    BEFORE INSERT OR UPDATE OF task_id, organization_id ON pm_agent_run_starts
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_tasks', 'task_id');

COMMENT ON TABLE pm_agent_run_starts IS
    'FORGE-3: a start order of Metorite Forge. Only '
    'gateway/routes/projects/agent_run_starts.py writes it. '
    'metorite_forge.md §4.3 and §4.4.';

COMMIT;
