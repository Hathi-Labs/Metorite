-- ============================================================================
-- 899_pm_plan_applies.sql — the record of each plan that the plan door saved
-- (WS-39 EM-2, Metorite task 7174, epic 7172).
--
-- What: one new table, `pm_plan_applies`.
--       * A row is one call of `POST /projects/plan/apply`: the member, the
--         idempotency key, the hash of the body, the project and the result.
--         Its `id` is the plan id of the answer.
--       * `result` names each task that the call made or moved, with its
--         version and its old parent, each `blocks` link between two new tasks,
--         and a mark in the order of `pm_activities.seq`. It holds no title.
--         Each membership that the call made holds the address and the name of
--         the person, because a replay answers `members_added` from the row.
--         `POST /projects/plan/undo` reads it, and adds what the undo did.
--       * `undone_at` is the time of the undo, or NULL.
--       * The UNIQUE index on (organization_id, applied_by, idempotency_key)
--         makes a replay return the first result.
--       Only gateway/routes/projects/plan_apply.py writes the table.
-- Why:  project-docs/specs/project_management_app.md §13.10.5. The door saves
--       milestones and tasks in one transaction, once for each key, and one
--       server call undoes the save. The shape is the shape of
--       `pm_template_applies` (384), with the policy form of 608 and the
--       same-org guard of 491.
-- Depends on: 130_org_access_control.sql (organization), 146 (pm_projects)
--       and 491_pm_same_org_refs.sql (the function `pm_same_org_ref`). So
--       this file must sort after 491.
--
-- Expand only (R6): one new table, two indexes and one trigger on the new
-- table. No rename, no drop, no UPDATE, and no change to an existing table.
-- Old code names no new object. The table is empty at create, so a plain
-- CREATE INDEX blocks nothing.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE TRIGGER and an RLS block
-- guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK. The policy reads the
-- setting in the NULLIF form of 608, so a reused connection that reads ''
-- finds no row and raises no 22P02. `REFERENCES` comes before `DEFAULT`,
-- because the tenancy ratchet in tests/unit/test_tenancy_boundary.py matches
-- the two with no comma between. The org of a new row comes from the DEFAULT,
-- the bound tenant. No GRANT: the roles of 130 hold the default privileges.
-- The foreign key to pm_projects takes a SHARE ROW EXCLUSIVE lock on that
-- table until COMMIT, so the file sets lock_timeout first.
-- The same-org guard: Postgres checks a foreign key with no row security. So
-- the file attaches `pm_same_org_ref` of 491 to `project_id`. A key that
-- names a project of another organization gets 23503 for each role, a bypass
-- role too. The ids in `result` are JSON and not keys. The undo reads each
-- one again through the visibility seam and RLS.
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_projects_plan_apply_r8.py (R8, the door, the undo,
-- the read and two orgs), tests/unit/test_pm_fk_same_org_r8.py (the guard),
-- tests/unit/test_tenant_policy_nullif.py, tests/unit/test_tenant_coverage.py,
-- tests/unit/test_tenancy_boundary.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS pm_plan_applies (
    -- The plan id: the answer, the activity rows and the undo name it.
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The one project of the call. A delete of the project deletes the row.
    project_id         UUID NOT NULL
                       REFERENCES pm_projects (id) ON DELETE CASCADE,
    -- The member who pressed, in lower case, from the signed session only.
    applied_by         TEXT NOT NULL
                       CONSTRAINT pm_plan_applies_by
                       CHECK (applied_by = lower(applied_by) AND applied_by <> ''),
    idempotency_key    TEXT NOT NULL
                       CONSTRAINT pm_plan_applies_key
                       CHECK (char_length(idempotency_key) BETWEEN 1 AND 128),
    request_hash       TEXT NOT NULL
                       CONSTRAINT pm_plan_applies_hash
                       CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    result             JSONB NOT NULL DEFAULT '{}'::jsonb
                       CONSTRAINT pm_plan_applies_result
                       CHECK (jsonb_typeof(result) = 'object'),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    undone_at          TIMESTAMPTZ NULL
);

-- One row for each key of a member. A replay finds it, and a race of two
-- calls with one key makes one plan.
CREATE UNIQUE INDEX IF NOT EXISTS uq_pm_plan_applies_key
    ON pm_plan_applies (organization_id, applied_by, idempotency_key);

-- The CASCADE of a project delete.
CREATE INDEX IF NOT EXISTS pm_plan_applies_project_idx
    ON pm_plan_applies (project_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_plan_applies')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_plan_applies ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_plan_applies FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_plan_applies_tenant_isolation ON pm_plan_applies;
        CREATE POLICY pm_plan_applies_tenant_isolation ON pm_plan_applies
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

CREATE OR REPLACE TRIGGER trg_pm_plan_applies_same_org_project_id
    BEFORE INSERT OR UPDATE OF project_id, organization_id ON pm_plan_applies
    FOR EACH ROW EXECUTE FUNCTION pm_same_org_ref('pm_projects', 'project_id');

COMMENT ON TABLE pm_plan_applies IS
    'One call of the plan door, keyed by the member and the idempotency key (WS-39 EM-2). '
    'Only gateway/routes/projects/plan_apply.py writes it. '
    'project-docs/specs/project_management_app.md §13.10.5.';

COMMIT;
