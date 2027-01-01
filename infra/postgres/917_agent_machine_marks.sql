-- ============================================================================
-- 917_agent_machine_marks.sql -- the machines that a person set to "Not in
-- use" (WS-MCP MCAP-6a, task 7136).
--
-- What: one new table. `agent_machine_marks` holds one row for each machine
--       that a person set to "Not in use": the member, the name of the machine
--       and the time. gateway/routes/projects/machine_state.py is the one
--       writer.
-- Why:  a machine that sends no health report has no row in the machine
--       record, and that row needs a box connection. So the choice
--       of the person has no other home (agent_coordination.md section
--       3.12.19, MCAP-6).
-- Depends on: 130_org_access_control.sql (organization).
--
-- It is NOT a second machine record. It holds no health value, no state and
-- no report. The read works out each state. A mark that is older than the
-- newest sign of life of its machine has no effect, so no job clears it.
--
-- Expand only (R6): one new table. No rename, no drop, no change of an old
-- column, CHECK or row. Idempotent: CREATE ... IF NOT EXISTS and an RLS block
-- guarded on relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
-- and one policy with USING and WITH CHECK, in the NULLIF form of 608. The org
-- of a new row comes from the DEFAULT, the bound tenant.
--
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS agent_machine_marks (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member of the machine, in lower case.
    member_email     TEXT NOT NULL,
    -- The name of the machine after a trim and a case fold, the match of
    -- agent_coordination.md section 3.12.19 rule 4.
    host_key         TEXT NOT NULL,
    not_in_use_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, member_email, host_key),
    CONSTRAINT agent_machine_marks_member CHECK (
        member_email <> '' AND member_email = lower(member_email)
        AND char_length(member_email) <= 320),
    CONSTRAINT agent_machine_marks_host CHECK (
        host_key <> '' AND host_key = lower(btrim(host_key))
        AND char_length(host_key) <= 60
        AND host_key !~ '[\x01-\x1f\x7f-\x9f]')
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('agent_machine_marks')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE agent_machine_marks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agent_machine_marks FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS agent_machine_marks_tenant_isolation ON agent_machine_marks;
        CREATE POLICY agent_machine_marks_tenant_isolation ON agent_machine_marks
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE agent_machine_marks IS
    'The machines that a person set to "Not in use" (MCAP-6a, agent_coordination.md section 3.12.19). It holds no health value. RLS covers the org.';

COMMIT;
