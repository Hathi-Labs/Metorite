-- ============================================================================
-- 655_pm_agent_run_notices.sql — the notice channel of SW-64: a short message
-- to a running agent, read at its next Metorite call.
--
-- What: one new table, `pm_agent_run_notices`.
--       * A row is one notice to one open task run. `kind` holds all five
--         kinds of the spec now (`steer`, `pause`, `watch`, `request` and
--         `task_changed`), so SW-65 and EOS-4 need no swap of the CHECK.
--         SW-64 writes `steer` and `pause` only.
--       * The sender is a member (`sender_email`) or a run (`sender_run_id`,
--         SW-65). The display name of a member is read from app_user at read
--         time, never stored.
--       * `delivered_at` is the first time the run's own agent got the row on
--         a tool result. `read_at` is the thought of that agent that names
--         the id. A row rides each result until it is read.
--       Only gateway/routes/projects/agent_notices.py writes the table.
-- Why:  WS-MCP SW-64, task 5462, spec project-docs/specs/agent_coordination.md
--       §3.11.1 "The notice channel" and §5.11 SW-64.
-- Depends on: 130_org_access_control.sql (organization), 267_pm_agent_runs.sql
--       (pm_agent_runs) and 491_pm_same_org_refs.sql (the function
--       `pm_same_org_ref`). So this file must sort after 491.
--
-- Expand only (R6): one new table, two indexes and two triggers on the new
-- table. No rename, no drop, no UPDATE, and no change to an existing table.
-- Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 305_pm_agent_run_strands.sql and 559_pm_agent_dispatches.sql. The policy
-- reads the setting in the NULLIF form of 608 (task 4420), so a reused
-- connection that reads '' finds no row and raises no 22P02. `REFERENCES`
-- comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The foreign key is inline, never `ADD CONSTRAINT <table>_org_fk`, because
-- generated phase 3 adds that name. The org of a new row comes from the
-- DEFAULT, the bound tenant. No GRANT: the roles of 130 hold the default
-- privileges.
-- The same-org guard (task 3846): Postgres checks a foreign key with no row
-- security. So the file attaches `pm_same_org_ref` of 491 to `run_id` and to
-- `sender_run_id`, in the shape of 559. A key that names a run of another
-- organization gets 23503 for each role, a bypass role too.
-- `run_id` cascades: a delete of the run deletes its notices.
-- `sender_run_id` sets NULL: a notice outlives the run that sent it.
-- The number is taken at build time (R1). Main held 653 on 2026-12-08, and
-- another lane booked 654. So this lane takes 655. Check it again at merge.
-- The tests find this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_agent_notices_r8.py (FORCE RLS as the app role,
-- the route, the delivery and two orgs that never meet),
-- tests/unit/test_pm_fk_same_org_r8.py (the two guards),
-- tests/unit/test_tenant_coverage.py, tests/unit/test_tenancy_boundary.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_agent_run_notices (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id   UUID NOT NULL
                      REFERENCES organization (id) ON DELETE CASCADE
                      DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The open task run that the notice goes to.
    run_id            UUID NOT NULL
                      REFERENCES pm_agent_runs (id) ON DELETE CASCADE,
    -- SW-64 writes steer and pause. SW-65 writes watch and request. EOS-4
    -- writes task_changed.
    kind              TEXT NOT NULL
                      CONSTRAINT pm_agent_run_notices_kind_check
                      CHECK (kind IN ('steer', 'pause', 'watch', 'request', 'task_changed')),
    -- The text, with the fixed words of a pause. At most 1,000 characters.
    body              TEXT NOT NULL
                      CONSTRAINT pm_agent_run_notices_body_len
                      CHECK (char_length(body) BETWEEN 1 AND 1000),
    -- The member who sent it, in lower case. NULL for a run sender.
    sender_email      TEXT NULL,
    -- The run that sent it (SW-65). NULL for a member sender.
    sender_run_id     UUID NULL
                      REFERENCES pm_agent_runs (id) ON DELETE SET NULL,
    -- The key of the write. A replay returns the first row.
    idempotency_key   TEXT NOT NULL
                      CONSTRAINT pm_agent_run_notices_key_len
                      CHECK (char_length(idempotency_key) BETWEEN 1 AND 200),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The first tool result of the run's own agent that held the notice.
    delivered_at      TIMESTAMPTZ NULL,
    -- The thought of the run's own agent that named the id.
    read_at           TIMESTAMPTZ NULL
);

-- The replay of a key: one row for each key of each run.
CREATE UNIQUE INDEX IF NOT EXISTS pm_agent_run_notices_key
    ON pm_agent_run_notices (organization_id, run_id, idempotency_key);
-- The delivery read (unread, oldest first) and the rolling cap of one run.
CREATE INDEX IF NOT EXISTS pm_agent_run_notices_run
    ON pm_agent_run_notices (run_id, read_at, created_at);
-- The SET NULL of a run delete, for the sender.
CREATE INDEX IF NOT EXISTS pm_agent_run_notices_sender_run
    ON pm_agent_run_notices (sender_run_id)
    WHERE sender_run_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_run_notices')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_run_notices ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_run_notices FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_run_notices_tenant_isolation ON pm_agent_run_notices;
        CREATE POLICY pm_agent_run_notices_tenant_isolation ON pm_agent_run_notices
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_agent_run_notices_same_org_run_id
    BEFORE INSERT OR UPDATE OF run_id, organization_id ON pm_agent_run_notices
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'run_id');

CREATE OR REPLACE TRIGGER trg_pm_agent_run_notices_same_org_sender_run_id
    BEFORE INSERT OR UPDATE OF sender_run_id, organization_id ON pm_agent_run_notices
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'sender_run_id');

COMMENT ON TABLE pm_agent_run_notices IS
    'WS-MCP SW-64: a notice to a running agent (steer, pause, watch, request, '
    'task_changed). Only gateway/routes/projects/agent_notices.py writes it. '
    'agent_coordination.md §3.11.1.';

COMMIT;
