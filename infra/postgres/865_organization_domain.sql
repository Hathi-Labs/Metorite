-- ============================================================================
-- 865_organization_domain.sql: the mail domains that a company claimed, for
-- the join by domain (WS-SGN SGN-3, Metorite task 6616).
--
-- What: one new table. A row says that one company claimed one domain, if the
--       join is on, how the domain was proved, and when the row was set. It
--       holds NO address of a person: the audit row holds who set it.
-- Why:  project-docs/specs/signin_and_joining.md §4.2.
-- Depends on: 130 (organization).
--
-- Expand only (R6): one new table. No old object changes, and the file writes
-- NO row. So no company that exists gets a claim: its owner turns the join on
-- in Settings. `organization.domain` stays, and `_organization_for_email`
-- reads both. A second run changes nothing.
--
-- Tenant-scoped (R5), with an open SELECT. A person who proved an address has
-- no company yet, so the sign-in reads the claims before a tenant is bound.
-- Two policies, and Postgres ORs them:
--   * `_tenant_isolation`: each command, for the rows of the bound tenant only,
--     in the NULLIF form of 608.
--   * `_open_read`: SELECT alone, for each row.
-- So an INSERT, an UPDATE and a DELETE pass for the bound tenant only, and a
-- session with no tenant writes nothing. `scripts/gen_tenant_migration.py`
-- names the table in `OPEN_READ`, with the reason. There is no SECURITY
-- DEFINER function (D264).
--
-- A domain of a `founder_address` claim is NOT unique: two companies can hold
-- it (§3.6). A domain of a `dns` claim is unique, for rung 6.
--
-- Grants: the shape of 582. The policy opens SELECT to each role, so the file
-- revokes every privilege from PUBLIC and from the three Supabase roles.
--
-- The number was booked at build time (R1). Check it again at the merge.
-- Fences: tests/unit/test_organization_domain_r8.py (R8), which finds this
-- file by content, and tests/unit/test_organization_domain_source.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS organization_domain (
    organization_id  UUID NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    -- Lower case, with no dot at the end. The match is exact.
    domain           TEXT NOT NULL,
    join_mode        TEXT NOT NULL,
    proof            TEXT NOT NULL,
    set_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, domain),
    CONSTRAINT organization_domain_shape
        CHECK (char_length(domain) BETWEEN 4 AND 253
               AND domain ~ '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z0-9-]*[a-z0-9]$'),
    CONSTRAINT organization_domain_join_mode_known CHECK (join_mode IN ('on', 'off')),
    CONSTRAINT organization_domain_proof_known CHECK (proof IN ('founder_address', 'dns'))
);

-- One company for a domain that DNS proved.
CREATE UNIQUE INDEX IF NOT EXISTS organization_domain_dns_key
    ON organization_domain (domain) WHERE proof = 'dns';

-- The two readers find the claims of one domain.
CREATE INDEX IF NOT EXISTS idx_organization_domain_domain
    ON organization_domain (domain);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_class
         WHERE oid = to_regclass('organization_domain')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE organization_domain ENABLE ROW LEVEL SECURITY;
        ALTER TABLE organization_domain FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS organization_domain_tenant_isolation ON organization_domain;
        CREATE POLICY organization_domain_tenant_isolation ON organization_domain
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
        DROP POLICY IF EXISTS organization_domain_open_read ON organization_domain;
        CREATE POLICY organization_domain_open_read ON organization_domain FOR SELECT USING (true);
    END IF;
END
$rls$;

COMMENT ON TABLE organization_domain IS
    'The mail domains that a company claimed, for the join by domain (signin_and_joining.md 4.2, '
    'SGN-3). Any session reads it, and only the bound tenant writes its own rows. It holds no '
    'address of a person. Only acb_auth/access.py names it.';

REVOKE ALL ON TABLE organization_domain FROM PUBLIC;

DO $grants$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new table to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON TABLE organization_domain FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE organization_domain TO acb_app;
    END IF;
END
$grants$;

COMMIT;
