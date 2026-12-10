-- ============================================================================
-- 672_studio_package_logos.sql -- the logo of a Studio app (WS-STU STU-LOGO,
-- task 5588).
--
-- What: one new table. `studio_package_logos` holds the logo of one package as
--       two PNG sizes, 256 px and 64 px, and the stamp that the manifest key
--       `logo` carries. gateway/studio/logo_store.py is the one module that
--       runs SQL on it.
--       And one partial index on `app_audit`, `app_audit_logo_generates`, for
--       the daily cap of a logo generate (PR 4187 re-review P2-1).
-- Why:  `studio_record_files` cannot hold a logo. Its key names a record of an
--       object, and a logo belongs to the package. The manifest holds the
--       12-digit stamp only, so a version snapshot never carries image bytes.
-- Depends on: 130_org_access_control.sql (organization) and the key
--             `apps_org_id_key` on `apps`, which 324 adds.
--
-- Expand only (R6): one new table and one new index. No rename, no drop, no
-- change of an old column, CHECK or row. Idempotent: CREATE TABLE IF NOT
-- EXISTS, an RLS block guarded on relforcerowsecurity, and CREATE INDEX IF
-- NOT EXISTS.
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
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_package_logos')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_package_logos ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_package_logos FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_package_logos_tenant_isolation ON studio_package_logos;
        CREATE POLICY studio_package_logos_tenant_isolation ON studio_package_logos
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_package_logos IS
    'The logo of a Studio app in two PNG sizes (WS-STU STU-LOGO). RLS covers the org.';

-- The daily cap of a logo generate (PR 4187 re-review P2-1). The route counts
-- the `app_audit` rows of one member in the bound org with the op
-- `package.logo.generate` in the last 24 h (logo_store._GENERATES_SQL). With
-- no index the count reads each audit row of the org: 60,000 rows took 20 ms
-- on the R8 ladder, and the table grows with each bridge call. This partial
-- index holds the generate rows only, and the same count took under 1 ms,
-- in a generic plan too. The key is `at` alone, for two reasons:
-- - A numbered migration adds no `organization_id` to app_audit. Only the
--   generated MT-1b phases add it, so a key with it fails on the ladder that
--   the deploy replays (measured on the dev_db ladder).
-- - Under FORCE RLS only a leakproof clause is an index condition, and lower()
--   is not one. The org and the member are filters on the few generate rows of
--   the last 24 h, of every org, that the index gives.
--
-- The build reads app_audit once and takes a SHARE lock, so audit writes wait
-- for it. The runner sets lock_timeout first, so the build never queues
-- behind a long session (apply_migrations.sh). A plain build that fails leaves
-- no index, and the next run builds it again. The index grants nothing: no
-- check of access or tenancy reads it. app_audit keeps FORCE RLS and its
-- policy, which an index does not change.
CREATE INDEX IF NOT EXISTS app_audit_logo_generates
    ON app_audit (at)
    WHERE detail->>'op' = 'package.logo.generate';

COMMIT;
