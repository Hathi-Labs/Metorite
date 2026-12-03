-- ============================================================================
-- 582_connector_pairing.sql - the pairing of a local connector and its link
-- credential (WS-LNK LNK-2, Metorite task 3659)
-- ============================================================================
-- Spec: project-docs/specs/integrations_console.md §3.8.4, §3.8.7 rules h and
--   k, §3.8.12 · R1 · R5 · R6 · R7 · R8.
--
-- R1: the lane built this as 570. On 2026-12-01 main moved to 580, so the lane
--   renumbered it to 582 (booked on the lane log at 20:2x UTC). Check the
--   number again at merge (scripts/premerge.sh).
--
-- What: two new tables and one unique index.
--   * `connector_pairing` holds the pending record of one pairing (kind
--     `pairing`), and one wrong code that an admin typed (kind `miss`). The
--     rows of both kinds count the rate limits, so they share one table.
--   * `connector_link_credential` holds the SHA-256 of one link credential
--     (`mlc_...`), never the credential.
--   * `integration_connections_id_org_key` is the target of the two
--     composite foreign keys, so a row can name a connection of its own org
--     only.
--
-- Why both tables are RLS-EXEMPT (R5 (a)):
--   * The program starts and polls a pairing BEFORE any tenant exists for
--     it. The start names no org (rule h), so a policy keyed on
--     app.tenant_id could never match those reads. Before the approval, a
--     pairing row holds two hashes and the display fields, and no tenant
--     data. The approval adds the org id and the connection id only.
--   * The door looks a credential up by its hash before it knows the
--     tenant, as for `agent_token` (248) and `sandbox_capabilities` (503).
--     The row carries `organization_id` with a foreign key, and the lookup
--     returns it, so the caller binds that tenant before it reads anything
--     else.
--   `scripts/gen_tenant_migration.py` lists both tables in `EXEMPT` with
--   these reasons. That entry is the security review.
--   `tests/unit/test_tenant_coverage.py` pins it.
--
-- Why a table of its own for the credential, and not a value of
--   `agent_connection.credential`: a row of `agent_token` authenticates on
--   `/mcp` as the member of its connection (`agent_edge/bearer.py`). A link
--   credential there would act as the approving admin. Its own table keeps
--   it out of every reader of `agent_token`.
--
-- The rules of the rows:
--   * A pairing row lives 10 minutes at most (a CHECK). The store computes
--     both times in the INSERT, from the clock of the database.
--   * `(approved_at IS NULL) = (organization_id IS NULL)` on a pairing row.
--     A claim needs the connection. A miss row names its org and holds no
--     hash and no display field.
--   * A sweep in `acb_auth.connector_pairing.sweep` deletes rows older than
--     2 hours, 500 at a time, at each start.
--
-- Grants: no RLS policy, because the tables are exempt. So the file revokes
--   every privilege from PUBLIC and from the three Supabase roles, in the
--   loop of 222. The app role `acb_app` gets SELECT, INSERT, UPDATE and
--   DELETE in a guarded block.
--
-- R6: expand only. Two new tables and one new index, with IF NOT EXISTS. It
--   changes no column that exists, and old code names nothing new. A second
--   run changes nothing.
--
-- Never wait for the lock: the index takes a SHARE lock of
--   `integration_connections`, so the file sets `lock_timeout` first, as 565
--   does. On a lock timeout the runner tries the whole file again. The table
--   holds a few rows for each org, so the build is short.
--
-- Pinned by: tests/unit/test_tenant_coverage.py and
--   tests/unit/test_connector_pairing_r8.py, which find this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

-- The target of the composite foreign keys below. `id` is the primary key,
-- so the pair is unique already. This index only lets a key name the pair.
CREATE UNIQUE INDEX IF NOT EXISTS integration_connections_id_org_key
    ON integration_connections (id, organization_id);

CREATE TABLE IF NOT EXISTS connector_pairing (
    id               UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    kind             TEXT        NOT NULL,
    -- The lowercase hex SHA-256 of the device code. Never the code.
    device_code_hash TEXT,
    -- The HMAC-SHA256 of the user code with a server key (§3.8.4). A plain
    -- hash of a 40-bit code is easy to reverse.
    user_code_hash   TEXT,
    connector_kind   TEXT,
    machine          TEXT,
    program_version  TEXT,
    typed_domain     TEXT,
    source_addr      TEXT,
    -- The IPv4 address, or the /64 of an IPv6 address. The start limit
    -- counts by it.
    source_key       TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ,
    interval_s       INTEGER     NOT NULL DEFAULT 5,
    last_polled_at   TIMESTAMPTZ,
    organization_id  UUID        REFERENCES organization (id) ON DELETE CASCADE,
    connection_id    UUID,
    approved_at      TIMESTAMPTZ,
    claimed_at       TIMESTAMPTZ,
    CONSTRAINT connector_pairing_kind_known
        CHECK (kind IN ('pairing', 'miss')),
    CONSTRAINT connector_pairing_connector_kind_known
        CHECK (connector_kind IS NULL OR connector_kind IN ('tally')),
    CONSTRAINT connector_pairing_device_hash_shape
        CHECK (device_code_hash IS NULL OR device_code_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT connector_pairing_user_hash_shape
        CHECK (user_code_hash IS NULL OR user_code_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT connector_pairing_machine_length
        CHECK (machine IS NULL OR char_length(machine) BETWEEN 1 AND 64),
    CONSTRAINT connector_pairing_version_length
        CHECK (program_version IS NULL OR char_length(program_version) BETWEEN 1 AND 32),
    CONSTRAINT connector_pairing_domain_length
        CHECK (typed_domain IS NULL OR char_length(typed_domain) BETWEEN 1 AND 253),
    CONSTRAINT connector_pairing_source_addr_length
        CHECK (source_addr IS NULL OR char_length(source_addr) <= 45),
    CONSTRAINT connector_pairing_source_key_length
        CHECK (source_key IS NULL OR char_length(source_key) <= 64),
    CONSTRAINT connector_pairing_ttl_ceiling
        CHECK (expires_at IS NULL OR expires_at <= created_at + interval '10 minutes'),
    CONSTRAINT connector_pairing_interval_range
        CHECK (interval_s BETWEEN 5 AND 60),
    -- A pairing row holds both hashes and every display field.
    CONSTRAINT connector_pairing_pairing_shape
        CHECK (kind <> 'pairing' OR (
            device_code_hash IS NOT NULL AND user_code_hash IS NOT NULL
            AND connector_kind IS NOT NULL AND machine IS NOT NULL
            AND program_version IS NOT NULL AND typed_domain IS NOT NULL
            AND source_addr IS NOT NULL AND source_key IS NOT NULL
            AND expires_at IS NOT NULL)),
    -- Rule h: the org comes with the approval, and only with it.
    CONSTRAINT connector_pairing_org_with_approval
        CHECK (kind <> 'pairing' OR ((approved_at IS NULL) = (organization_id IS NULL))),
    CONSTRAINT connector_pairing_claim_needs_connection
        CHECK (claimed_at IS NULL OR connection_id IS NOT NULL),
    -- MATCH SIMPLE skips the composite key when one column is NULL, so a
    -- connection id always comes with its org.
    CONSTRAINT connector_pairing_connection_needs_org
        CHECK (connection_id IS NULL OR organization_id IS NOT NULL),
    -- A miss row names its org, and holds no hash and no display field.
    CONSTRAINT connector_pairing_miss_shape
        CHECK (kind <> 'miss' OR (
            organization_id IS NOT NULL AND device_code_hash IS NULL
            AND user_code_hash IS NULL AND connector_kind IS NULL
            AND machine IS NULL AND program_version IS NULL
            AND typed_domain IS NULL AND source_addr IS NULL
            AND source_key IS NULL AND expires_at IS NULL
            AND connection_id IS NULL AND approved_at IS NULL
            AND claimed_at IS NULL AND last_polled_at IS NULL)),
    CONSTRAINT connector_pairing_connection_fkey
        FOREIGN KEY (connection_id, organization_id)
        REFERENCES integration_connections (id, organization_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS connector_pairing_device_hash_key
    ON connector_pairing (device_code_hash) WHERE kind = 'pairing';

CREATE UNIQUE INDEX IF NOT EXISTS connector_pairing_user_hash_key
    ON connector_pairing (user_code_hash) WHERE kind = 'pairing';

-- The start limit of one source.
CREATE INDEX IF NOT EXISTS idx_connector_pairing_source
    ON connector_pairing (source_key, created_at);

-- The sweep, and the global count of misses.
CREATE INDEX IF NOT EXISTS idx_connector_pairing_created
    ON connector_pairing (created_at);

-- "Expire the other rows of this connection", and the cascade.
CREATE INDEX IF NOT EXISTS idx_connector_pairing_connection
    ON connector_pairing (connection_id);

-- The lockout of one org.
CREATE INDEX IF NOT EXISTS idx_connector_pairing_org_misses
    ON connector_pairing (organization_id, created_at) WHERE kind = 'miss';

COMMENT ON TABLE connector_pairing IS
    'The pending pairings of local connectors and the wrong codes of the '
    'approve form (integrations_console.md 3.8.4, LNK-2). RLS-EXEMPT: the '
    'program starts and polls before a tenant exists. Holds hashes of the two '
    'codes, never a code.';

CREATE TABLE IF NOT EXISTS connector_link_credential (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    -- The lowercase hex SHA-256 of the whole credential, `mlc_` included.
    credential_hash TEXT        NOT NULL,
    organization_id UUID        NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    connection_id   UUID        NOT NULL,
    -- The pairing that minted it. No foreign key: the sweep deletes the
    -- pairing row after 2 hours, and the credential stays.
    pairing_id      UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at    TIMESTAMPTZ,
    revoked_at      TIMESTAMPTZ,
    -- No CHECK, as `agent_connection.revoked_reason` (348): a CHECK could let
    -- one wrong string roll a revoke back. The store refuses an unknown value.
    revoked_reason  TEXT,
    CONSTRAINT connector_link_credential_hash_key UNIQUE (credential_hash),
    CONSTRAINT connector_link_credential_hash_shape
        CHECK (credential_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT connector_link_credential_connection_fkey
        FOREIGN KEY (connection_id, organization_id)
        REFERENCES integration_connections (id, organization_id) ON DELETE CASCADE
);

-- One live credential for each connection.
CREATE UNIQUE INDEX IF NOT EXISTS connector_link_credential_one_live
    ON connector_link_credential (connection_id) WHERE revoked_at IS NULL;

-- The cascade of an org delete.
CREATE INDEX IF NOT EXISTS idx_connector_link_credential_org
    ON connector_link_credential (organization_id);

COMMENT ON TABLE connector_link_credential IS
    'The link credentials of local connectors (integrations_console.md 3.8.4, '
    'LNK-2). RLS-EXEMPT: the door looks a row up by hash before the tenant is '
    'known. Holds the SHA-256 of each credential, never the credential.';

REVOKE ALL ON TABLE connector_pairing FROM PUBLIC;
REVOKE ALL ON TABLE connector_link_credential FROM PUBLIC;

DO $$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new table to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON TABLE connector_pairing FROM %I', r);
            EXECUTE format('REVOKE ALL ON TABLE connector_link_credential FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE connector_pairing TO acb_app;
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE connector_link_credential TO acb_app;
    END IF;
END
$$;
