-- ============================================================================
-- 653_answer_stand_ins.sql — the stand-in record of SW-121a: an admin whom a
-- member lets answer the agent questions that name that member in `for`.
--
-- What: one new table, `pm_answer_stand_ins`, its indexes, and one trigger
--       that keeps each row as written. The routes of
--       gateway/routes/projects/answer_stand_ins.py are the one writer.
--       `agent_runs.answer_right` reads an active row for the `stand_in`
--       arm. A row is ACTIVE when `revoked_at` is NULL and `expires_at` is
--       NULL or in the future.
-- Why:  WS-MCP SW-121a, task 5037, spec
--       project-docs/specs/agent_coordination.md §5.13.8 "The stand-in
--       record". The owner chose a new tenant table (Q24b, answer 8e5baab5).
-- Depends on: 130_org_access_control.sql (organization). No other key.
--
-- Expand only (R6): one new table, two new indexes, one new function and
-- one trigger on the new table. No rename, no drop, no UPDATE, and no change
-- to an existing table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, CREATE OR REPLACE FUNCTION, CREATE OR REPLACE
-- TRIGGER and an RLS block guarded on relforcerowsecurity. A second run
-- changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, with NULLIF in both
-- (608), in the shape of 644. `REFERENCES` comes before `DEFAULT`, because
-- the tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two
-- with no comma between. The org of a new row comes from the DEFAULT, the
-- bound tenant. No GRANT: the roles of 130 hold the default privileges.
--
-- The trigger: an UPDATE is legal only as the one write of `revoked_at`
-- and `revoked_by` on a row that has neither. Each other UPDATE raises. A
-- DELETE stays legal, so the cascade of an organization works.
--
-- The number was taken at build time (R1): main held 644, and open PRs held
-- 641, 642 and 643 on 2026-12-06. Check it again at merge. The tests find
-- this file by CONTENT, never by number.
--
-- Fences: tests/unit/test_answer_stand_ins_r8.py (FORCE RLS as a role that
-- is not a superuser, not the owner and not BYPASSRLS, the routes, the
-- trigger and two orgs that never meet), tests/unit/test_tenant_coverage.py,
-- tests/unit/test_tenancy_boundary.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS pm_answer_stand_ins (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The addressee who gives the right, in lower case. The session sets it.
    giver            TEXT NOT NULL,
    -- The admin who may answer for the giver, in lower case.
    stand_in         TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- The door of the create: the settings panel, the card or the chat.
    created_via      TEXT NOT NULL DEFAULT 'settings',
    -- NULL means no end date (Q24c). No default end date applies.
    expires_at       TIMESTAMPTZ NULL,
    -- Set once, together, by the giver or by the stand-in.
    revoked_at       TIMESTAMPTZ NULL,
    revoked_by       TEXT NULL,
    CONSTRAINT pm_answer_stand_ins_not_self CHECK (giver <> stand_in),
    CONSTRAINT pm_answer_stand_ins_lower
        CHECK (giver = lower(giver) AND stand_in = lower(stand_in)),
    CONSTRAINT pm_answer_stand_ins_len
        CHECK (char_length(giver) BETWEEN 3 AND 320
               AND char_length(stand_in) BETWEEN 3 AND 320),
    CONSTRAINT pm_answer_stand_ins_via
        CHECK (created_via IN ('settings', 'card', 'chat')),
    CONSTRAINT pm_answer_stand_ins_end
        CHECK (expires_at IS NULL OR expires_at > created_at),
    CONSTRAINT pm_answer_stand_ins_revoke
        CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))
);

-- One row with no revoke for each pair. A row whose end date passed keeps
-- its place here until a new create ends it (answer_stand_ins.py).
CREATE UNIQUE INDEX IF NOT EXISTS pm_answer_stand_ins_one_open
    ON pm_answer_stand_ins (organization_id, giver, stand_in)
    WHERE revoked_at IS NULL;
-- The records that name a stand-in: the list `for_others`.
CREATE INDEX IF NOT EXISTS pm_answer_stand_ins_stand_in
    ON pm_answer_stand_ins (organization_id, stand_in)
    WHERE revoked_at IS NULL;

CREATE OR REPLACE FUNCTION pm_answer_stand_ins_keep() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    IF OLD.revoked_at IS NULL
       AND NEW.revoked_at IS NOT NULL
       AND NEW.revoked_by IS NOT NULL
       AND NEW.id = OLD.id
       AND NEW.organization_id = OLD.organization_id
       AND NEW.giver = OLD.giver
       AND NEW.stand_in = OLD.stand_in
       AND NEW.created_at = OLD.created_at
       AND NEW.created_via = OLD.created_via
       AND NEW.expires_at IS NOT DISTINCT FROM OLD.expires_at THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'pm_answer_stand_ins: a record is kept as written. Only one revoke may change it.'
        USING ERRCODE = 'check_violation';
END
$fn$;

CREATE OR REPLACE TRIGGER trg_pm_answer_stand_ins_keep
    BEFORE UPDATE ON pm_answer_stand_ins
    FOR EACH ROW EXECUTE FUNCTION pm_answer_stand_ins_keep();

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_answer_stand_ins')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_answer_stand_ins ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_answer_stand_ins FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_answer_stand_ins_tenant_isolation ON pm_answer_stand_ins;
        CREATE POLICY pm_answer_stand_ins_tenant_isolation ON pm_answer_stand_ins
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_answer_stand_ins IS
    'WS-MCP SW-121a (task 5037): an admin whom a member lets answer the agent '
    'questions addressed to that member. Only gateway/routes/projects/'
    'answer_stand_ins.py writes it. agent_coordination.md §5.13.8.';

COMMIT;
