-- ============================================================================
-- 817_pm_member_switch_runs.sql - the undo record of the switch to project
-- members (WS-64 PJM-5, D-OP-18, Metorite task 6515)
-- ============================================================================
-- Spec: project-docs/specs/one_projects_app.md §9g.4 · R1 · R5 · R6.
--
-- R1: check the number again at merge (scripts/premerge.sh).
--
-- What: one new table. One row for each run of `scripts/project_members_switch.py
--   --apply`. `changes` is a JSON array of the grants that the run wrote or
--   removed, with the role before and the role after.
--   gateway/routes/projects/member_switch.py is the one writer.
-- Why: the run closes each project that is open to everyone. An undo needs to
--   know what the run did, and must leave a role that changed since.
--
-- One live run for each company: the partial unique index. A run that was
--   undone does not count, so the company can switch over again.
--
-- R6, expand only: one new table. Old code names no new object.
-- Tenancy (R5): `organization_id` with ENABLE and FORCE row level security and
--   one policy with USING and WITH CHECK. The org of a new row comes from the
--   DEFAULT, the bound tenant, or from the writer, and the policy checks it.
-- Idempotent: IF NOT EXISTS, and an RLS block guarded on relforcerowsecurity.
--
-- Pinned by: tests/unit/test_project_members_switch_r8.py, which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS pm_member_switch_runs (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
    -- The person at the box who ran it, by email.
    ran_by           TEXT NOT NULL,
    changes          JSONB NOT NULL CHECK (jsonb_typeof(changes) = 'array'),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    undone_at        TIMESTAMPTZ NULL,
    undone_by        TEXT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_member_switch_runs_live
    ON pm_member_switch_runs (organization_id) WHERE undone_at IS NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_member_switch_runs')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_member_switch_runs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_member_switch_runs FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_member_switch_runs_tenant_isolation ON pm_member_switch_runs;
        CREATE POLICY pm_member_switch_runs_tenant_isolation ON pm_member_switch_runs
            USING (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_member_switch_runs IS
    'One row for each switch of a company to project members, with what an undo needs (PJM-5). '
    'Only gateway/routes/projects/member_switch.py writes it. '
    'project-docs/specs/one_projects_app.md §9g.4.';

COMMIT;
