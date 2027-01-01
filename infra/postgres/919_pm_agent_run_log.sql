-- ============================================================================
-- 919_pm_agent_run_log.sql — the work log of an agent session (SRV-5a).
--
-- What: one new table, `pm_agent_run_log`.
--       * A row is one batch of one start order (705): the number of the batch
--         (`seq`), and at most 50 lines as JSON. A line is a text that the
--         agent said, or a step (`k`, `n`, `failed`).
--       * `created_at` is the time of the server. The delete counts from it.
--         The `at` in a line is display data of the machine.
--       * It has no person column. The order names the member.
--       Only gateway/routes/foreman_log.py writes the table. The daily prune
--       (gateway/agent_log_prune.py) calls the delete of that module.
-- Why:  epic 5929, task 7391 (SRV-5a), spec
--       project-docs/specs/metorite_forge.md §23.5 E. The activity store
--       (267) cuts at 20 rows, locks the run, refreshes the hold and feeds
--       agents. So the log has a table of its own.
-- Depends on: 130_org_access_control.sql (organization),
--       705_pm_agent_run_starts.sql and 491_pm_same_org_refs.sql (the function
--       `pm_same_org_ref`). So this file must sort after 705.
--
-- Expand only (R6): one new table, three indexes and one trigger on the new
-- table. No rename, no drop, no UPDATE, and no change to an existing table.
-- Old code names no new object. The table is empty at create, so a plain
-- CREATE INDEX blocks nothing.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the NULLIF form of
-- 608. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The org of a new row comes from the DEFAULT, the bound tenant. No GRANT: the
-- roles of 130 hold the default privileges.
-- The foreign key to pm_agent_run_starts takes a SHARE ROW EXCLUSIVE lock on
-- that table until COMMIT, so the file sets lock_timeout first.
-- The same-org guard: Postgres checks a foreign key with no row security. So
-- the file attaches `pm_same_org_ref` of 491 to `start_id`, as 705 does. A key
-- that names an order of another organization gets 23503 for each role.
-- The number is taken at build time (R1). On 2026-12-31 main held 900, and
-- open pull requests held 904 to 912. Check it again at merge. The tests find this
-- file by CONTENT, never by number.
--
-- Fences: tests/unit/test_forge_log_r8.py (R8), tests/unit/test_foreman_log_wire.py,
-- tests/unit/test_pm_fk_same_org_r8.py (the guard),
-- tests/unit/test_tenant_policy_nullif.py, tests/unit/test_tenant_coverage.py,
-- tests/unit/test_tenancy_boundary.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS pm_agent_run_log (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The start order that the batch belongs to. A delete of the order (or of
    -- its run or its task) deletes the log.
    start_id           UUID NOT NULL
                       REFERENCES pm_agent_run_starts (id) ON DELETE CASCADE,
    -- The number that the machine gives to the batch. It gives the order of the
    -- log, and a gap shows that lines are missing.
    seq                INTEGER NOT NULL
                       CONSTRAINT pm_agent_run_log_seq_range
                       CHECK (seq BETWEEN 0 AND 1000000),
    -- The lines after the mask of the server. The byte limit is a backstop.
    -- The wire takes 8 KB, and the mask can make a short text longer.
    lines              JSONB NOT NULL
                       CONSTRAINT pm_agent_run_log_lines_shape
                       CHECK (jsonb_typeof(lines) = 'array'
                              AND jsonb_array_length(lines) <= 50
                              AND octet_length(lines::text) <= 65536),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A batch that comes again makes no second row (ON CONFLICT DO NOTHING). It
-- also serves the read and the trim of one order.
CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_agent_run_log_batch
    ON pm_agent_run_log (organization_id, start_id, seq);
-- The daily delete, and the filter of the read by the days of the org.
CREATE INDEX IF NOT EXISTS pm_agent_run_log_org_created
    ON pm_agent_run_log (organization_id, created_at);
-- The CASCADE of an order. The foreign key looks up `start_id` alone, which
-- the unique index does not serve.
CREATE INDEX IF NOT EXISTS pm_agent_run_log_start
    ON pm_agent_run_log (start_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_agent_run_log')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_agent_run_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_agent_run_log FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_agent_run_log_tenant_isolation ON pm_agent_run_log;
        CREATE POLICY pm_agent_run_log_tenant_isolation ON pm_agent_run_log
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_agent_run_log_same_org_start_id
    BEFORE INSERT OR UPDATE OF start_id, organization_id ON pm_agent_run_log
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_agent_run_starts', 'start_id');

COMMENT ON TABLE pm_agent_run_log IS
    'SRV-5a: the work log of an agent session, display data only. Only '
    'gateway/routes/foreman_log.py writes it. metorite_forge.md §23.5.';

COMMIT;
