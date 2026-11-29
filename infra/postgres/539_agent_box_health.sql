-- ============================================================================
-- 539_agent_box_health.sql — the machine record of an agent box (WS-MCP
-- SW-77a, Metorite task 1923, agent_coordination.md SW-77a).
--
-- What: one new table. `agent_box_health` holds the latest report of each box
--       connection: the server time, the free memory and disk, the load, the
--       sessions, the sign-in, account and quota states, a short note,
--       whether the CI lane is busy, the lease counts and the idle work
--       counts. One row for each box connection: each report replaces the row
--       (an upsert), so the table never grows past the box connections of the
--       org. `gateway/routes/box_health.py` is the ONE writer (the one-channel
--       rule of SW-77a). The read and "offline" are SW-77b.
-- Why:  the runner on a box (SW-78) reports each minute through the MCP tool
--       `report_box_health`, with a box token that holds `box:runner`.
-- Depends on: 130_org_access_control.sql (organization),
--       248_agent_access_tokens.sql (agent_connection).
--
-- Expand only (R6): one new table and one index. No rename, no drop, no
-- change to an existing table. No running code reads or writes the table
-- before this release. Idempotent per infra/postgres/README.md: CREATE TABLE
-- IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and an RLS block guarded on
-- relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, as 510 does.
-- `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The writer takes the org from the bound tenant, and the connection and the
-- member from the connection row, never from a request body. No GRANT: the
-- roles of 130 hold the default privileges.
--
-- Untrusted values: the box reports each value, so each one is display data.
-- The CHECKs hold the ranges, the three closed lists, the note rule and the
-- keys of `idle_counts`. The route checks each first (422), and
-- acb_auth/agent_oauth.py holds the one copy of each rule (`BOX_*`).
--
-- The number (R1): 535 was booked for task 1923 when the branch took main
-- (main's top was 534). The merge gate renumbered it to 539, above main's 536. Pinned by
-- tests/unit/test_agent_box_health_r8.py, which finds this file by CONTENT,
-- never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS agent_box_health (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    connection_id    UUID NOT NULL
                     REFERENCES agent_connection (id) ON DELETE CASCADE,
    -- The member of the connection, copied from the connection row.
    member_email     TEXT NOT NULL,
    -- The server time of the latest report. Never a time that the box sent.
    reported_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    mem_free_mb      INTEGER,
    disk_free_mb     INTEGER,
    load_1m          NUMERIC(8, 2),
    sessions         INTEGER,
    sign_in_state    TEXT NOT NULL DEFAULT 'unknown',
    -- Best effort: the box reads it from its own client.
    account_state    TEXT NOT NULL DEFAULT 'unknown',
    quota_state      TEXT NOT NULL DEFAULT 'unknown',
    account_note     TEXT,
    ci_lane_busy     BOOLEAN,
    -- {kind: count}, each count a non-negative integer.
    leases           JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- {S1..S7|UNKNOWN: {did, would}}. Counts only: no item detail.
    idle_counts      JSONB NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (organization_id, connection_id),
    CONSTRAINT agent_box_health_member CHECK (
        member_email <> '' AND char_length(member_email) <= 320),
    CONSTRAINT agent_box_health_ranges CHECK (
        (mem_free_mb IS NULL OR mem_free_mb BETWEEN 0 AND 10000000)
        AND (disk_free_mb IS NULL OR disk_free_mb BETWEEN 0 AND 10000000)
        AND (load_1m IS NULL OR load_1m BETWEEN 0 AND 1000)
        AND (sessions IS NULL OR sessions BETWEEN 0 AND 1000)),
    CONSTRAINT agent_box_health_states CHECK (
        sign_in_state IN ('signed_in', 'signed_out', 'unknown')
        AND account_state IN ('ok', 'rate_limited', 'unknown')
        AND quota_state IN ('ok', 'near_limit', 'limited', 'unknown')),
    CONSTRAINT agent_box_health_note CHECK (
        account_note IS NULL
        OR (char_length(account_note) <= 200
            AND account_note !~ '[\x01-\x1f\x7f-\x9f]')),
    CONSTRAINT agent_box_health_leases CHECK (
        jsonb_typeof(leases) = 'object' AND pg_column_size(leases) <= 2048),
    CONSTRAINT agent_box_health_idle CHECK (
        jsonb_typeof(idle_counts) = 'object'
        AND (idle_counts - ARRAY['S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'UNKNOWN'])
            = '{}'::jsonb)
);

-- The cascade of a connection delete reads this column.
CREATE INDEX IF NOT EXISTS agent_box_health_connection
    ON agent_box_health (connection_id);

DO $rls$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['agent_box_health'] LOOP
        IF NOT EXISTS (
            SELECT 1 FROM pg_class
             WHERE oid = to_regclass(t)
               AND relrowsecurity
               AND relforcerowsecurity
        ) THEN
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
            EXECUTE format('ALTER TABLE %I FORCE  ROW LEVEL SECURITY', t);
            EXECUTE format('DROP POLICY IF EXISTS %I ON %I', t || '_tenant_isolation', t);
            EXECUTE format(
                'CREATE POLICY %I ON %I '
                'USING      (organization_id = current_setting(''app.tenant_id'', true)::uuid) '
                'WITH CHECK (organization_id = current_setting(''app.tenant_id'', true)::uuid)',
                t || '_tenant_isolation', t);
        END IF;
    END LOOP;
END
$rls$;

COMMENT ON TABLE agent_box_health IS
    'The latest report of each agent box connection (WS-MCP SW-77a). One row '
    'for each box. Untrusted display data. Only gateway/routes/box_health.py '
    'writes it.';

COMMIT;
