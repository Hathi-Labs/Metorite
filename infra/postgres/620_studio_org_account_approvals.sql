-- ============================================================================
-- 620_studio_org_account_approvals.sql — the org ACCOUNT that an admin
-- approved for one version of a Studio app (WS-STU I9b-2, task 3357).
--
-- What: one new table, one new column and one new index.
--       1. `integration_connections.consent_id` (UUID). Each connect of a
--          row writes a new value. A token refresh and a status change keep
--          it. gateway/connections/store.py is the one writer.
--       2. The unique index `app_versions_org_app_version_key` on
--          `app_versions (organization_id, app_id, version)`, the target of
--          the version key of the new table.
--       3. `studio_org_account_approvals` holds one row for each org, app,
--          version and provider: the org row (`connection_id`) and its
--          consent (`consent_id`) that an admin approved, the scopes of the
--          row at that time, who approved it and when.
--          gateway/studio/account_approvals.py is the one module that runs
--          SQL on it.
-- Why:  ai_studio_rows/I9b-2.md. I9b-1 checks the scopes of an org row. It
--       did not record WHICH account an admin approved. So a second org
--       row, or a connect of another account, met an approved need. Now an
--       org need is met only when the connected org row of now has the
--       `connection_id` and the `consent_id` of the approval.
-- Depends on: 114_custom_apps.sql (app_versions), 130_org_access_control.sql
--             (organization), 245_integration_connections.sql, and the key
--             `integration_connections_org_id_uq` that 331 adds.
--
-- THE CONSENT ID (expand only, R6). The column goes in nullable with no
-- default, so the ADD changes no row and does not rewrite the table. The
-- file then sets the default `gen_random_uuid()`, so each new row gets a
-- value, the rows of the old code included. Then a block binds each org in
-- turn and gives each old row a value. The old code never names the column,
-- so it meets the new schema with no change. A connect of the SAME account writes a new value
-- too, so it asks the admin again. That fails closed, and it is a known
-- limit of the row.
--
-- THE VERSION KEY. `app_versions` holds UNIQUE (app_id, version) (114), so
-- (organization_id, app_id, version) is unique already, and the index build
-- cannot fail. On a fresh ladder the generated phases add
-- `app_versions.organization_id` after the numbered files, so block 2 adds
-- it first where it is missing, then sets the default of
-- generated/01_add_columns.sql. The ADD has no default on purpose. A
-- set_config that is local to a transaction leaves the setting as '' in
-- the session, and an ADD with the default would cast '' to uuid and fail.
-- Production has the column, and the IF NOT EXISTS guard skips it there.
-- The SET DEFAULT writes the same default again, so it changes nothing.
-- Where the ADD runs (a fresh ladder), the column cascades to `organization`
-- at once, so the purge reaches it before the generated phases add
-- `app_versions_org_fk` (tests/unit/test_org_purge_tenant.py). Production
-- has the column and that key, so the ADD and its key do not run there.
--
-- THE KEYS OF THE NEW TABLE. Each foreign key is a pair that starts with
-- `organization_id`, because a foreign key check skips RLS. So an approval
-- cannot name a version or a connection of another org. Both keys cascade:
-- a package delete takes the versions and their approvals, and a delete of
-- the org row takes the approvals that pin it.
--
-- Locks. The two foreign keys take a SHARE ROW EXCLUSIVE lock on
-- `app_versions` and on `integration_connections` until COMMIT, and the
-- ALTER TABLE statements take an ACCESS EXCLUSIVE lock for a moment. So the
-- file sets `lock_timeout` first. Both tables are small.
--
-- Expand only (R6): no rename, no drop, and no change of an old column.
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE ... IF NOT EXISTS, and an RLS
-- block guarded on relforcerowsecurity. The UPDATE fills NULL only.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level
-- security, and one policy with USING and WITH CHECK, in the NULLIF form of
-- 608. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- The org of a new row comes from the DEFAULT, the bound tenant. The writer
-- never names it.
--
-- The member purge keeps the rows: an approval is a record of the org, as
-- `studio_mcp_tool_approvals` is.
--
-- The number is taken at build time (R1): 620 was booked for this task.
-- Check it again at merge. Pinned by
-- tests/unit/test_studio_account_approval_r8.py and
-- tests/unit/test_studio_account_approval.py, which find this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The consent id of a connection ───────────────────────────────────────
ALTER TABLE integration_connections ADD COLUMN IF NOT EXISTS consent_id UUID;
ALTER TABLE integration_connections ALTER COLUMN consent_id SET DEFAULT gen_random_uuid();

-- The backfill. A role that RLS does not bind (a superuser, or BYPASSRLS)
-- fills every row in one UPDATE. Otherwise the block binds each org in turn,
-- as 413 does, because FORCE RLS binds a table owner that is not a
-- superuser, and an unbound UPDATE would change no row and say nothing.
-- The first path sets no `app.tenant_id`. A set_config that is local to a
-- transaction leaves the setting as '' in the session after COMMIT, and
-- the test ladder runs the generated phases on that same session.
DO $consent$
DECLARE
    org uuid;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles
                WHERE rolname = current_user AND (rolsuper OR rolbypassrls)) THEN
        UPDATE integration_connections SET consent_id = gen_random_uuid()
         WHERE consent_id IS NULL;
        RETURN;
    END IF;
    FOR org IN SELECT o.id FROM organization o LOOP
        PERFORM set_config('app.tenant_id', org::text, true);
        EXECUTE $q$
            UPDATE integration_connections SET consent_id = gen_random_uuid()
             WHERE organization_id = $1 AND consent_id IS NULL
        $q$ USING org;
    END LOOP;
    PERFORM set_config('app.tenant_id', '', true);
END
$consent$;

-- ── 2. The version key of `app_versions` ────────────────────────────────────
ALTER TABLE app_versions ADD COLUMN IF NOT EXISTS organization_id UUID
    REFERENCES organization (id) ON DELETE CASCADE;
ALTER TABLE app_versions
    ALTER COLUMN organization_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;

CREATE UNIQUE INDEX IF NOT EXISTS app_versions_org_app_version_key
    ON app_versions (organization_id, app_id, version);

-- ── 3. The approved account of one version ──────────────────────────────────
CREATE TABLE IF NOT EXISTS studio_org_account_approvals (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    app_id           UUID NOT NULL,
    version          INT NOT NULL,
    -- The connection name of the I1a grammar: a provider id, or
    -- `mcp:<server>`. The provider of the org row.
    provider         TEXT NOT NULL,
    -- The org row of `integration_connections` that the admin approved.
    connection_id    UUID NOT NULL,
    -- The `consent_id` of that row at the approval.
    consent_id       UUID NOT NULL,
    -- The scopes of that row at the approval, a record only.
    approved_scopes  TEXT[] NOT NULL DEFAULT '{}',
    -- The member who approved it, in lower case.
    approved_by      TEXT NOT NULL,
    approved_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, app_id, version, provider),
    CONSTRAINT studio_org_account_approvals_version_fk
        FOREIGN KEY (organization_id, app_id, version)
        REFERENCES app_versions (organization_id, app_id, version) ON DELETE CASCADE,
    CONSTRAINT studio_org_account_approvals_connection_fk
        FOREIGN KEY (organization_id, connection_id)
        REFERENCES integration_connections (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_org_account_approvals_provider CHECK (
        char_length(provider) BETWEEN 1 AND 60),
    CONSTRAINT studio_org_account_approvals_scopes CHECK (
        cardinality(approved_scopes) <= 100),
    CONSTRAINT studio_org_account_approvals_by CHECK (
        approved_by <> '' AND approved_by = lower(approved_by))
);

-- The cascade of a deleted org row finds its approvals by this index.
CREATE INDEX IF NOT EXISTS studio_org_account_approvals_connection_idx
    ON studio_org_account_approvals (organization_id, connection_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_org_account_approvals')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_org_account_approvals ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_org_account_approvals FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_org_account_approvals_tenant_isolation
            ON studio_org_account_approvals;
        CREATE POLICY studio_org_account_approvals_tenant_isolation ON studio_org_account_approvals
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_org_account_approvals IS
    'The org account that an admin approved for one version of a Studio app '
    '(WS-STU I9b-2): the org row and its consent id. RLS covers the org.';
COMMENT ON COLUMN integration_connections.consent_id IS
    'A new value at each connect of the row (WS-STU I9b-2). A token refresh keeps it.';

COMMIT;
