-- ============================================================================
-- 929_agent_enroll_code.sql - the one-time code that connects a machine with
-- nobody at a terminal (SRV-2a, Metorite task 7469)
-- ============================================================================
-- Spec: project-docs/specs/metorite_forge.md §23.3 A and B · R1 · R5 · R6 ·
--   R7 · R8.
--
-- R1: on 2027-01-01 main held 926, and two other branches held 927 and 928.
--   Check the number again at merge (scripts/premerge.sh). The tests find this
--   file by CONTENT, never by number.
--
-- What: one new table, `agent_enroll_code`. A row is one code that a person
--   made: who made it, the name of the machine, one project, and the days of
--   the two tokens. It holds the SHA-256 of the code (`mec_...`), never the
--   code. The trade writes `used_at` and the two connection ids.
--
-- Why the table is RLS-EXEMPT (R5 (a)): the trade finds a code by its hash
--   BEFORE it knows the tenant, as for `agent_token` (248) and
--   `connector_pairing` (582). The row carries `organization_id` with a
--   foreign key, and the spend returns it, so the trade binds that tenant
--   before it touches anything else. Each other statement names the org of the
--   session as a predicate. `scripts/gen_tenant_migration.py` lists the table
--   in `EXEMPT` with this reason. That entry is the security review.
--   `tests/unit/test_tenant_coverage.py` pins it.
--
-- The rules of the rows:
--   * `acb_auth.foreman_enroll` is the one reader and writer. A member purge
--     (`routes/admin/members.py`) deletes the rows of the member.
--   * `expires_at` is the end of the code. The life has ONE constant,
--     `foreman_enroll.CODE_LIFE_S`, so no CHECK here holds a second copy of it.
--     To end a code early is to move `expires_at` to now.
--   * The two connection ids have no foreign key, as `pairing_id` of 582. A
--     row lives 7 days, and the connections stay.
--   * The daily delete of the job worker (`gateway/enroll_code_prune.py`)
--     deletes rows that are older than 7 days.
--
-- Grants: the table has no policy. So the file revokes every privilege from
--   PUBLIC and from the three Supabase roles, in the loop of 222. The app role
--   `acb_app` gets SELECT, INSERT, UPDATE and DELETE in a guarded block.
--
-- R6: expand only. One new table and two indexes, with IF NOT EXISTS. It
--   changes no table that exists, and old code names nothing new. A second run
--   changes nothing. The foreign key takes a lock of `organization` to the end
--   of the statement, so the file sets `lock_timeout` first.
-- ============================================================================

SET lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS agent_enroll_code (
    id                   UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id      UUID        NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    member_email         TEXT        NOT NULL,
    -- The name of the machine. Both connections get it.
    name                 TEXT        NOT NULL,
    -- The one project of the agent token. The person could see it at the making.
    project_id           UUID        NOT NULL,
    -- The life of the two tokens, in days.
    days                 INTEGER     NOT NULL,
    -- The lowercase hex SHA-256 of the whole code, `mec_` included.
    code_hash            TEXT        NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at           TIMESTAMPTZ NOT NULL,
    used_at              TIMESTAMPTZ,
    agent_connection_id  UUID,
    runner_connection_id UUID,
    CONSTRAINT agent_enroll_code_hash_key UNIQUE (code_hash),
    CONSTRAINT agent_enroll_code_hash_shape
        CHECK (code_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT agent_enroll_code_member_shape
        CHECK (member_email <> '' AND member_email = lower(member_email)
               AND char_length(member_email) <= 320),
    CONSTRAINT agent_enroll_code_name_length
        CHECK (char_length(name) BETWEEN 1 AND 100),
    CONSTRAINT agent_enroll_code_days_range
        CHECK (days BETWEEN 1 AND 365),
    CONSTRAINT agent_enroll_code_end_after_making
        CHECK (expires_at >= created_at),
    -- Only a trade gives a row its connections, and it gives both or none.
    CONSTRAINT agent_enroll_code_pair
        CHECK ((agent_connection_id IS NULL) = (runner_connection_id IS NULL)
               AND (agent_connection_id IS NULL OR used_at IS NOT NULL))
);

-- The live codes of a person, and the purge of a member.
CREATE INDEX IF NOT EXISTS idx_agent_enroll_code_member
    ON agent_enroll_code (organization_id, member_email);

-- The daily delete.
CREATE INDEX IF NOT EXISTS idx_agent_enroll_code_created
    ON agent_enroll_code (organization_id, created_at);

COMMENT ON TABLE agent_enroll_code IS
    'The one-time codes that connect a machine (metorite_forge.md 23.3, '
    'SRV-2a). RLS-EXEMPT: the trade finds a code by its hash before it knows '
    'the tenant. Holds the SHA-256 of each code, never the code.';

REVOKE ALL ON TABLE agent_enroll_code FROM PUBLIC;

DO $$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new table to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON TABLE agent_enroll_code FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE agent_enroll_code TO acb_app;
    END IF;
END
$$;
