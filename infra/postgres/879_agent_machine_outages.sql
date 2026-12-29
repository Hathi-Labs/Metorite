-- ============================================================================
-- 879_agent_machine_outages.sql -- the outages of a machine that its person was told
-- about (WS-MCP MCAP-6c, task 7143).
--
-- What: one new table. `agent_machine_outages` holds one row for each machine that
--       went down: the member, the name of the machine, the start of its last
--       outage, if the member got the notice, and the end.
--       gateway/routes/projects/machine_outages.py is the one writer.
-- Why:  the sweep works out the state again every five minutes. This row is
--       its memory, so one outage gives one notice, and a second notice when
--       the machine is back (agent_coordination.md section 3.12.19, MCAP-6).
-- Depends on: 130_org_access_control.sql (organization).
--
-- It is NOT the state of a machine. No screen reads it. The read of
-- `machine_state.machine_states` stays the one source of each state.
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

CREATE TABLE IF NOT EXISTS agent_machine_outages (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member of the machine, in lower case.
    member_email     TEXT NOT NULL,
    -- The name of the machine after the trim and the case fold of the database.
    host_key         TEXT NOT NULL,
    -- The last sign of life before the outage.
    down_since       TIMESTAMPTZ NOT NULL,
    -- True when the member got the notice. Only then does the end send one.
    told             BOOLEAN NOT NULL DEFAULT false,
    -- NULL while the outage is open.
    ended_at         TIMESTAMPTZ,
    PRIMARY KEY (organization_id, member_email, host_key),
    CONSTRAINT agent_machine_outages_member CHECK (
        member_email <> '' AND member_email = lower(member_email)
        AND char_length(member_email) <= 320),
    CONSTRAINT agent_machine_outages_host CHECK (
        host_key <> '' AND host_key = lower(btrim(host_key))
        AND char_length(host_key) <= 60)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('agent_machine_outages')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE agent_machine_outages ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agent_machine_outages FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS agent_machine_outages_tenant_isolation ON agent_machine_outages;
        CREATE POLICY agent_machine_outages_tenant_isolation ON agent_machine_outages
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE agent_machine_outages IS
    'The last outage of each machine, so that one outage gives one notice (MCAP-6c, agent_coordination.md section 3.12.19). RLS covers the org.';

COMMIT;
