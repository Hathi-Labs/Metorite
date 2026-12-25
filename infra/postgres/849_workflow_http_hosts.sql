-- ============================================================================
-- 849_workflow_http_hosts.sql — the allowed hosts of `http.request`
-- FO-62a, task 4476 (D241.10). Spec: workflows_app.md §16.6.
--
-- What: `workflow_http_hosts`, one row for each host that a workflow step of
--         the org may call. A host is a lower-case DNS name in its punycode
--         form, with no port and no wildcard. The writer refuses an IP address.
-- Why:  Today a step can send company data to any public host.
-- Depends on: 130 (organization).
--
-- Expand only (R6): one new table, and no old code reads it. A second run
-- changes nothing. Tenant-scoped (R5) with FORCE row level security.
-- `added_by` is a member email, or NULL. It has no key to `app_user`, so a host
-- stays when the member goes. Writer: routes/workflows/http_hosts.py.
--
-- The number (R1) was free on 2026-12-25. Check it again at merge. The tests
-- find this file by its name and not by its number.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS workflow_http_hosts (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    host             TEXT NOT NULL,
    added_by         TEXT NULL,
    added_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT workflow_http_hosts_pkey PRIMARY KEY (organization_id, host),
    CONSTRAINT workflow_http_hosts_host
        CHECK (host = lower(host) AND char_length(host) BETWEEN 1 AND 253),
    CONSTRAINT workflow_http_hosts_added_by
        CHECK (added_by = lower(added_by) AND char_length(added_by) BETWEEN 1 AND 320)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('workflow_http_hosts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE workflow_http_hosts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workflow_http_hosts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS workflow_http_hosts_tenant_isolation ON workflow_http_hosts;
        CREATE POLICY workflow_http_hosts_tenant_isolation ON workflow_http_hosts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE workflow_http_hosts IS
    'FO-62 (task 4476): the hosts that http.request may call for an org. '
    'Only routes/workflows/http_hosts.py writes it. workflows_app.md §16.6.';

COMMIT;
