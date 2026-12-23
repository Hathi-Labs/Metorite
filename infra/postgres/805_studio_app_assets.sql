-- ============================================================================
-- 805_studio_app_assets.sql -- the graphics of a Studio app (WS-STU STU-ART,
-- task 6523).
--
-- What: one new table. `studio_app_assets` holds one row for each distinct
--       picture of a package: the SHA-256 of the bytes, the kind, the WebP
--       bytes and the size. The manifest key `assets` maps a name to a stamp.
--       gateway/studio/assets_store.py is the one module that runs SQL on it.
-- Why:  the draft files are text, at most 256 KiB, so they cannot hold a
--       picture. The logo table holds one logo of a package. A version keeps
--       the manifest, so its names bring the old pictures back.
-- Depends on: 130_org_access_control.sql (organization) and the key
--             `apps_org_id_key` on `apps`, which 324 adds.
--
-- Expand only (R6): one new table. No rename, no drop, no change of an old
-- column, CHECK or row. Idempotent: CREATE TABLE IF NOT EXISTS and an RLS
-- block guarded on relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level security,
-- and one policy with USING and WITH CHECK, in the NULLIF form of 608. The org
-- of a new row comes from the DEFAULT, the bound tenant. The writer never
-- names it. The key to the package starts with `organization_id`, because a
-- foreign key check skips RLS, and it cascades, so a deleted package takes
-- its pictures.
--
-- The number is taken at build time (R1). Check it again at merge. The tests
-- find this file by CONTENT, never by number.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS studio_app_assets (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    package_id       UUID NOT NULL,
    -- The 64 hex digits of the SHA-256 of `data`. The manifest key `assets`.
    stamp            TEXT NOT NULL,
    kind             TEXT NOT NULL,
    mime             TEXT NOT NULL DEFAULT 'image/webp',
    data             BYTEA NOT NULL,
    width            INTEGER NOT NULL,
    height           INTEGER NOT NULL,
    -- 'generated' by Mira or the menu, 'uploaded' by a member.
    source           TEXT NOT NULL,
    -- The member who made the picture, in lower case.
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (package_id, stamp),
    CONSTRAINT studio_app_assets_package_fk FOREIGN KEY (organization_id, package_id)
        REFERENCES apps (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_app_assets_stamp CHECK (stamp ~ '^[0-9a-f]{64}$'),
    CONSTRAINT studio_app_assets_kind CHECK (kind IN ('icon', 'illustration', 'banner', 'cover')),
    CONSTRAINT studio_app_assets_mime CHECK (mime = 'image/webp'),
    CONSTRAINT studio_app_assets_source CHECK (source IN ('generated', 'uploaded')),
    CONSTRAINT studio_app_assets_size CHECK (
        octet_length(data) BETWEEN 1 AND 600000
        AND width BETWEEN 1 AND 2048 AND height BETWEEN 1 AND 2048),
    CONSTRAINT studio_app_assets_created_by CHECK (
        created_by <> '' AND created_by = lower(created_by))
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_app_assets')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_app_assets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_app_assets FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_app_assets_tenant_isolation ON studio_app_assets;
        CREATE POLICY studio_app_assets_tenant_isolation ON studio_app_assets
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_app_assets IS
    'The pictures of a Studio app, one row for each distinct picture (WS-STU STU-ART). RLS covers the org.';

COMMIT;
