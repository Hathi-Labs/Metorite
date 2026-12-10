-- ============================================================================
-- 591_api_org_templates.sql — the API templates that an org approved
--
-- What: one new table, `api_org_templates`. Each row is one API template that
--       an admin of the org approved through "Connect an API": the template
--       id, the version, the body (JSON of the approved draft only), the
--       hash of the approved ops (`ops_hash`), the hash of the id, the host
--       and the body (`body_hash`), the source, the confirmed bare host and
--       who approved it. The key of the API is NOT here. It is sealed in
--       `integration_connections`, the row of provider `api:<template_id>`.
-- Why:  API-8a S3b (task 4833), spec project-docs/specs/api_connections.md
--       §2.14. A T1 template is a file in the repository. A template of one
--       org needs a store, and each reader loads it through
--       `gateway/connections/api_org_templates.py`.
-- Depends on: 130_org_access_control.sql (organization).
--
-- Expand only (R6): one new table and one guarded RLS block. No rename, no
-- drop, and no change to an existing table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS and an
-- RLS block guarded on relforcerowsecurity. A second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK.
-- `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The number is booked for task 4833 (R1). Check it again at merge.
-- Pinned by tests/unit/test_api_org_templates_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS api_org_templates (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The id of `template.TEMPLATE_ID_PATTERN`. The connection row is
    -- provider `api:<template_id>`.
    template_id      TEXT NOT NULL,
    -- 1 for a new row, and the old value plus 1 at each connect.
    version          INTEGER NOT NULL DEFAULT 1,
    -- The approved draft only: the label, the summary, the sign-in and the
    -- ops by preset names. No limits, version, id, hosts or pattern.
    body             JSONB NOT NULL,
    ops_hash         TEXT NOT NULL,
    body_hash        TEXT NOT NULL,
    source           TEXT NOT NULL,
    source_url       TEXT NULL,
    -- The confirmed bare host. The origin is `https://` plus this host.
    host             TEXT NOT NULL,
    approved_by      TEXT NULL,
    approved_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, template_id),
    CONSTRAINT api_org_templates_id CHECK (template_id ~ '^[a-z][a-z0-9_]{0,31}$'),
    CONSTRAINT api_org_templates_version CHECK (version > 0),
    CONSTRAINT api_org_templates_source CHECK (source IN ('openapi', 'ai')),
    CONSTRAINT api_org_templates_source_url
        CHECK (source_url IS NULL OR (source_url LIKE 'https://%' AND length(source_url) <= 500)),
    CONSTRAINT api_org_templates_host CHECK (length(host) BETWEEN 3 AND 253),
    CONSTRAINT api_org_templates_body_size CHECK (octet_length(body::text) <= 65536),
    CONSTRAINT api_org_templates_approved_by
        CHECK (approved_by IS NULL OR approved_by = lower(approved_by))
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('api_org_templates')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE api_org_templates ENABLE ROW LEVEL SECURITY;
        ALTER TABLE api_org_templates FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS api_org_templates_tenant_isolation ON api_org_templates;
        CREATE POLICY api_org_templates_tenant_isolation ON api_org_templates
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE api_org_templates IS
    'API-8a S3b: one row for each API template that an admin of the org '
    'approved. The key is sealed in integration_connections, never here. '
    'Only gateway/connections/api_org_templates.py holds its SQL, and the '
    'connect route and the org disconnect are its only writers. '
    'api_connections.md §2.14.';

COMMIT;
