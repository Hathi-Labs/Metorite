-- ============================================================================
-- 652_studio_package_logos.sql -- the logo of a Studio app (WS-STU STU-LOGO,
-- task 5588).
--
-- What: one new table. `studio_package_logos` holds the logo of one package as
--       two PNG sizes, 256 px and 64 px, and the stamp that the manifest key
--       `logo` carries. gateway/studio/logo_store.py is the one module that
--       runs SQL on it.
-- Why:  `studio_record_files` cannot hold a logo. Its key names a record of an
--       object, and a logo belongs to the package. The manifest holds the
--       12-digit stamp only, so a version snapshot never carries image bytes.
-- Depends on: 130_org_access_control.sql (organization) and the key
--             `apps_org_id_key` on `apps`, which 324 adds.
--
-- Expand only (R6): one new table. No rename, no drop, no change of an old
-- object. Idempotent: CREATE TABLE IF NOT EXISTS and an RLS block guarded on
-- relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
-- and one policy with USING and WITH CHECK, in the NULLIF form of 608. The org
-- of a new row comes from the DEFAULT, the bound tenant. The writer never
-- names it. The key to the package starts with `organization_id`, because a
-- foreign key check skips RLS, and it cascades, so a deleted package takes
-- its logo.
--
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS studio_package_logos (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The package: an `apps` row of the same org. One logo for each package.
    package_id       UUID NOT NULL,
    -- The first 12 hex digits of the SHA-256 of `png_256`. The manifest key `logo`.
    stamp            TEXT NOT NULL,
    png_256          BYTEA NOT NULL,
    png_64           BYTEA NOT NULL,
    -- 'generated' by Mira or the menu, 'uploaded' by a member.
    source           TEXT NOT NULL,
    -- The member who made the logo, in lower case.
    created_by       TEXT NOT NULL,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (package_id),
    CONSTRAINT studio_package_logos_package_fk FOREIGN KEY (organization_id, package_id)
        REFERENCES apps (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_package_logos_stamp CHECK (stamp ~ '^[0-9a-f]{12}$'),
    CONSTRAINT studio_package_logos_source CHECK (source IN ('generated', 'uploaded')),
    -- 1 MB for each size. A 256 px PNG is far smaller.
    CONSTRAINT studio_package_logos_size CHECK (
        octet_length(png_256) BETWEEN 1 AND 1000000
        AND octet_length(png_64) BETWEEN 1 AND 1000000),
    CONSTRAINT studio_package_logos_created_by CHECK (
        created_by <> '' AND created_by = lower(created_by))
);

DO $rls$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['studio_package_logos'] LOOP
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
                'USING      (organization_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid) '
                'WITH CHECK (organization_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)',
                t || '_tenant_isolation', t);
        END IF;
    END LOOP;
END
$rls$;

COMMENT ON TABLE studio_package_logos IS
    'The logo of a Studio app in two PNG sizes (WS-STU STU-LOGO). RLS covers the org.';

COMMIT;
