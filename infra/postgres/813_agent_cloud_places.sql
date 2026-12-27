-- ============================================================================
-- 813_agent_cloud_places.sql -- the cloud places of a member (CLD-3a, task
-- 6562).
--
-- What: one new table. `agent_cloud_places` holds one row for each cloud place
--       that a member added: the member, the kind and the time. A Claude cloud
--       place is a hand-off to claude.ai, so it has no connection and no
--       token. gateway/routes/agent_cloud_places.py is the one writer.
-- Why:  a place with no connection has no row in `agent_connection`, so the
--       "Where to run" list cannot show it (metorite_forge.md section 19).
-- Depends on: 130_org_access_control.sql (organization).
--
-- It holds no secret, no address of a session, no prompt and no free text.
--
-- Expand only (R6): one new table. No rename, no drop, no change of an old
-- column, CHECK or row. Idempotent: CREATE ... IF NOT EXISTS and an RLS block
-- guarded on relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
-- and one policy with USING and WITH CHECK, in the NULLIF form of 608. The org
-- of a new row comes from the DEFAULT, the bound tenant. The writer never
-- names it. RLS binds the tenant only, so each statement of the writer names
-- the member too.
--
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS agent_cloud_places (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member who owns the record, in lower case. Nobody else reads it.
    member_email     TEXT NOT NULL,
    -- No route writes 'codespace' yet. CLD-6 does.
    kind             TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT agent_cloud_places_member CHECK (
        member_email <> '' AND member_email = lower(member_email)
        AND char_length(member_email) <= 320),
    CONSTRAINT agent_cloud_places_kind CHECK (kind IN ('claude_cloud', 'codespace'))
);

-- One Claude cloud place for each member. It also serves the read of the
-- member's list and the member purge.
CREATE UNIQUE INDEX IF NOT EXISTS agent_cloud_places_one_claude
    ON agent_cloud_places (organization_id, member_email)
    WHERE kind = 'claude_cloud';

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('agent_cloud_places')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE agent_cloud_places ENABLE ROW LEVEL SECURITY;
        ALTER TABLE agent_cloud_places FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS agent_cloud_places_tenant_isolation ON agent_cloud_places;
        CREATE POLICY agent_cloud_places_tenant_isolation ON agent_cloud_places
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE agent_cloud_places IS
    'The cloud places of a member, with no secret (CLD-3a, metorite_forge.md section 19.5). RLS covers the org.';

COMMIT;
