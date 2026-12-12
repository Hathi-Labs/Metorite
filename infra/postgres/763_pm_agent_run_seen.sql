-- ============================================================================
-- 763_pm_agent_run_seen.sql — a member saw the result of an agent run
-- (FORGE-W8, task 6065).
--
-- What: one new table, `pm_agent_run_seen`.
--       * A row says: this member looked at this ended run. The board card
--         says Ready for the newest completed run of a task until the viewer
--         has a row for that run (metorite_forge.md §11.6a).
--       * One row for each run and member: the UNIQUE key
--         (organization_id, run_id, member_email). Postgres takes no
--         expression in a key, so a CHECK keeps the address in lower case,
--         and the plain column is in the key. `id` is the row id, as each
--         pm_ table has one.
--       Only gateway/routes/projects/agent_runs.py writes the table
--       (`POST /projects/agent-runs/{run_id}/seen`). One statement reads the
--       run and stores its `ended_at` as `seen_at`, so a mark hides exactly
--       the end that the member saw. An open run gets no row. A second mark
--       updates the row of the caller (ON CONFLICT ... DO UPDATE) to the
--       end it read, so the table keeps one row for each run and member.
-- Why:  task 6065 (FORGE-W8), spec project-docs/specs/metorite_forge.md
--       §11.6a and §14.
-- Depends on: 130_org_access_control.sql (organization), 267_pm_agent_runs.sql
--       (pm_agent_runs) and 491_pm_same_org_refs.sql (the function
--       `pm_same_org_ref`). So this file must sort after 491.
--
-- Expand only (R6): one new table, one index and one trigger on the new
-- table. No rename, no drop, no UPDATE, and no change to an existing table.
-- Old code names no new object. The table is empty at create, so a plain
-- CREATE INDEX blocks nothing, and the file needs no CONCURRENTLY.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 705_pm_agent_run_starts.sql. The policy reads the setting in the NULLIF
-- form of 608, so a reused connection that reads '' finds no row and raises
-- no 22P02. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet
-- in tests/unit/test_tenancy_boundary.py matches the two with no comma
-- between. The foreign key is inline, never `ADD CONSTRAINT <table>_org_fk`,
-- because generated phase 3 adds that name. The org of a new row comes from
-- the DEFAULT, the bound tenant. No GRANT: the roles of 130 hold the default
-- privileges.
-- The same-org guard (task 3846): Postgres checks a foreign key with no row
-- security. So the file attaches `pm_same_org_ref` of 491 to `run_id`, in
-- the shape of 705. A key that names a run of another organization gets
-- 23503 for each role, a bypass role too.
-- The number is taken at build time (R1). Main held 760 on 2026-12-12, open
-- pull requests held 761 and 762, and the ledger booked 763. Check it again
-- at merge. The tests find this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_agent_ready_r8.py (FORCE RLS as the app role, the
-- route, two orgs that never meet), tests/unit/test_pm_fk_same_org_r8.py
-- (the guard), tests/unit/test_tenant_coverage.py,
-- tests/unit/test_tenancy_boundary.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_agent_run_seen (
    -- A row id, as each pm_ table has. The same-org guard and its fence
    -- read a row by `id`.
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The run that the member saw. A delete of the run deletes its marks.
    run_id             UUID NOT NULL
                       REFERENCES pm_agent_runs (id) ON DELETE CASCADE,
    -- The member who saw it, in lower case, from the signed session only.
    member_email       TEXT NOT NULL
                       CONSTRAINT pm_agent_run_seen_member_lower
                       CHECK (member_email = lower(member_email)
                              AND member_email <> ''
                              AND char_length(member_email) <= 320),
    -- The `ended_at` of the run that the mark saw. The route always writes
    -- it. The DEFAULT is unused by the route: it only fills a direct insert,
    -- such as a probe of the same-org guard.
    seen_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- One mark for each run and member. The write is ON CONFLICT ... DO
    -- UPDATE on this key, and the read finds the mark of the viewer through it.
    CONSTRAINT pm_agent_run_seen_one UNIQUE (organization_id, run_id, member_email)
);

-- The CASCADE of a run delete. The UNIQUE key leads with the org, so a
-- delete by run alone needs its own index.
CREATE INDEX IF NOT EXISTS pm_agent_run_seen_run
    ON pm_agent_run_seen (run_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_run_seen')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_run_seen ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_run_seen FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_run_seen_tenant_isolation ON pm_agent_run_seen;
        CREATE POLICY pm_agent_run_seen_tenant_isolation ON pm_agent_run_seen
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_agent_run_seen_same_org_run_id
    BEFORE INSERT OR UPDATE OF run_id, organization_id ON pm_agent_run_seen
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_runs', 'run_id');

COMMENT ON TABLE pm_agent_run_seen IS
    'FORGE-W8: a member saw the result of an ended agent run. Only '
    'gateway/routes/projects/agent_runs.py writes it. '
    'metorite_forge.md §11.6a.';

COMMIT;
