-- ============================================================================
-- 633_mail_suppressions.sql — the suppression list and the opt-out links
-- (CRM-FORMS slice S13a, task 5348, CRM-M11 items 3 and 4).
--
-- What:
--   1. `mail_suppressions`: one row for each address that an org must not
--      mail without a person. A row keeps a hash of the address, never the
--      address (FX-70).
--   2. `mail_optout_links`: one row for each opt-out link. A row keeps the
--      SHA-256 of the random value `u` of the link and the hash of the
--      address that the link names. The later send job (S13b, S13c) mints
--      one row for each mail through `gateway/mail_suppression.py`.
--   3. `public_doors.public_token`: the plain token of a standing door. Only
--      a door of the kind `mail_optout` may hold one. Every mail of the org
--      prints that token, so it is not a secret. The send job needs it again
--      for each mail, and the hash alone cannot give it back.
-- Why:  WS CRM-FORMS slice S13a (task 5348, epic 4933). Spec
--       project-docs/specs/crm_conversational.md "S13 build notes" B5, B6, B7
--       and CRM-M11.
--
-- ── The hash ───────────────────────────────────────────────────────────────
--
--   * `address_hash` is the SHA-256 of `mail-suppression:v1:<org>:<address>`,
--     with the address trimmed and in lower case. The org is in the hash, so
--     one address gives a different hash in each org. Only
--     `gateway/mail_suppression.py` computes it.
--
-- ── Survives a CRM reset and a member purge (B5) ───────────────────────────
--
--   * No name starts with `crm_`, so the CRM start over never lists either
--     table. No column names a member, so the member purge never reads them.
--     Only the cascade of an org purge removes a row (later UX-7 too).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables and one nullable column. No old code reads or writes
--     them. The CHECK on the new column holds for every old row, because
--     each old value is NULL.
--   * Each new table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 622, with NULLIF in USING and WITH CHECK.
--     The generated phases carry both.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS,
--   ADD COLUMN IF NOT EXISTS, the CHECK only when it is missing, and the RLS
--   block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ADD
--   COLUMN on `public_doors` takes a short ACCESS EXCLUSIVE lock. The table
--   is small and dark, and the column has no default, so no row is written.
-- Depends on: 130_org_access_control.sql (`organization`),
--   607_public_doors.sql (`public_doors`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_suppression.py (R8, finds this file by
--   CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The suppression list ────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS mail_suppressions (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The SHA-256 of the address, as 64 lower-case hex characters.
    address_hash     TEXT NOT NULL,
    -- Where the row came from, such as `unsubscribe`.
    source           TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT mail_suppressions_address_hash CHECK (address_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT mail_suppressions_source CHECK (source ~ '^[a-z][a-z0-9_]{0,39}$')
);

-- One row for each address in each org. A second opt-out changes nothing.
CREATE UNIQUE INDEX IF NOT EXISTS mail_suppressions_address_key
    ON mail_suppressions (organization_id, address_hash);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('mail_suppressions')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE mail_suppressions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE mail_suppressions FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS mail_suppressions_tenant_isolation ON mail_suppressions;
        CREATE POLICY mail_suppressions_tenant_isolation ON mail_suppressions
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE mail_suppressions IS
    'CRM-FORMS S13a (task 5348): an address that the org must not mail without a '
    'person. Only a hash of the address is kept (FX-70). Only '
    'gateway/mail_suppression.py reads or writes it. A CRM reset and a member '
    'purge keep it. crm_conversational.md S13 build notes B5.';

COMMIT;

-- ── 2. The opt-out links ───────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS mail_optout_links (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The SHA-256 of the value `u` of the link. The value itself is only in
    -- the mail.
    u_hash           TEXT NOT NULL,
    -- The hash of the address, as in `mail_suppressions`.
    address_hash     TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT mail_optout_links_u_hash CHECK (u_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT mail_optout_links_address_hash CHECK (address_hash ~ '^[0-9a-f]{64}$')
);

CREATE UNIQUE INDEX IF NOT EXISTS mail_optout_links_u_key
    ON mail_optout_links (organization_id, u_hash);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('mail_optout_links')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE mail_optout_links ENABLE ROW LEVEL SECURITY;
        ALTER TABLE mail_optout_links FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS mail_optout_links_tenant_isolation ON mail_optout_links;
        CREATE POLICY mail_optout_links_tenant_isolation ON mail_optout_links
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE mail_optout_links IS
    'CRM-FORMS S13a (task 5348): one opt-out link of one mail. It keeps the '
    'SHA-256 of u and the address hash. Only gateway/mail_suppression.py '
    'reads or writes it. crm_conversational.md S13 build notes B6.';

COMMIT;

-- ── 3. The token of a standing door ────────────────────────────────────────

BEGIN;

ALTER TABLE public_doors ADD COLUMN IF NOT EXISTS public_token TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('public_doors')
           AND conname = 'public_doors_public_token'
    ) THEN
        ALTER TABLE public_doors ADD CONSTRAINT public_doors_public_token CHECK (
            public_token IS NULL
            OR (kind = 'mail_optout' AND public_token ~ '^[A-Za-z0-9_-]{43}$'));
    END IF;
END
$check$;

COMMENT ON COLUMN public_doors.public_token IS
    'CRM-FORMS S13a (task 5348): the plain token of a mail_optout door. Each '
    'mail of the org prints it, so it is not a secret. NULL for every other kind.';

COMMIT;
