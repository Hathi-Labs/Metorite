-- ============================================================================
-- 600_public_doors.sql — the one public door (STU-O1, task 1506): the token
-- table and the cross-tenant lookup of a token.
--
-- What:
--   1. `public_doors`: one row for each public surface of an org, such as a
--      CRM form. A row holds the kind of the surface, the id of its record,
--      the SHA-256 of the token, the state and the allowed origins. The table
--      has the tenant `organization_id` and FORCE RLS.
--   2. `public_door_for_token(text)`: a SECURITY DEFINER lookup. It takes the
--      SHA-256 of a token (64 hex characters) and returns the door id, the
--      org, the kind, the record id, the allowed origins and the state of the
--      ONE live row of that hash, across every tenant. Any other input gives
--      no row.
-- Why:  WS CRM-FORMS slice S1 (task 1506, epic 4933). Spec
--       project-docs/specs/crm_conversational.md "CRM-M10. Forms", "The door",
--       and project-docs/specs/ai_studio_rows/O1.md.
--
-- ── The token ──────────────────────────────────────────────────────────────
--
--   * The gateway makes a token of 256 random bits, and stores only its
--     SHA-256 (`token_hash`). The token itself never reaches the database.
--   * `token_hash` is UNIQUE across every tenant, because the lookup finds a
--     row by the hash alone. The browser never names the org.
--   * One row for each surface: UNIQUE (organization_id, kind, ref_id). A
--     rotate writes a new hash on the same row and sets `rotated_at`. A close
--     sets `status = 'closed'` and `closed_at`. The lookup returns only a
--     row with `status = 'live'`, so the old token of a rotate or a close
--     gives no row at once.
--
-- ── The lookup (step 2) ────────────────────────────────────────────────────
--
-- A public request has no session and no tenant, so it cannot read
-- `public_doors` bound. This lookup gives the org, and the gateway then binds
-- it with `tenant_session(org)` (R5(e), R11).
--
--   * It follows the rules of 550 (`550_acb_definer_lookups.sql`): `acb_definer`
--     owns it, the guard holds the policy term of 550, the search path is
--     fixed and every name is qualified.
--   * `public_doors` is a new table, so this file gives `acb_definer` SELECT
--     on it and adds the policy `public_doors_definer_read` (FOR SELECT TO
--     acb_definer USING (true)), as 550 step 4 and step 5 do for the 9.
--   * EXECUTE goes to `acb_app`, and to the role that runs this file WITH
--     GRANT OPTION (550 step 8). It is revoked from PUBLIC and from the three
--     Supabase roles.
--   * plpgsql, not LANGUAGE sql, as 566 does.
--   * The input must be 64 lower-case hex characters. Any other text gives no
--     row before the read.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * A new table and a new function. No old code reads or writes them.
--   * Each NOT NULL column has a default or a value that the one writer
--     (`gateway/public_door.py`) always gives.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, the
--   RLS block only while FORCE is off, DROP POLICY IF EXISTS before each
--   CREATE POLICY, CREATE OR REPLACE FUNCTION, and an ALTER OWNER only when
--   another role owns the function. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 130_org_access_control.sql (`organization`),
--   550_acb_definer_lookups.sql (`acb_definer`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_public_door.py, tests/unit/test_public_door_r8.py
--   (R8, finds this file by CONTENT), tests/unit/test_definer_lookups.py and
--   tests/unit/test_definer_lookups_r8.py (the rules of 550),
--   tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The table ────────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS public_doors (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The kind of the surface, such as `crm_form`. The gateway registry of
    -- surface handlers holds the list, so the CHECK holds the shape only.
    kind             TEXT NOT NULL,
    -- The id of the record of the surface (a form id). No foreign key: the
    -- record lives in the table of its kind.
    ref_id           UUID NOT NULL,
    -- The SHA-256 of the token, as 64 lower-case hex characters.
    token_hash       TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'live',
    -- The origins that may post to the door (`https://host[:port]`). Empty
    -- means any origin.
    allowed_origins  TEXT[] NOT NULL DEFAULT '{}',
    created_by       TEXT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    rotated_at       TIMESTAMPTZ NULL,
    closed_at        TIMESTAMPTZ NULL,
    CONSTRAINT public_doors_kind CHECK (kind ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT public_doors_token_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT public_doors_status CHECK (status IN ('live', 'closed')),
    CONSTRAINT public_doors_closed CHECK ((status = 'closed') = (closed_at IS NOT NULL)),
    CONSTRAINT public_doors_origins CHECK (cardinality(allowed_origins) <= 32),
    CONSTRAINT public_doors_created_by CHECK (created_by IS NULL OR created_by = lower(created_by))
);

CREATE UNIQUE INDEX IF NOT EXISTS public_doors_token_hash_key
    ON public_doors (token_hash);

CREATE UNIQUE INDEX IF NOT EXISTS public_doors_surface_key
    ON public_doors (organization_id, kind, ref_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('public_doors')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE public_doors ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public_doors FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS public_doors_tenant_isolation ON public_doors;
        CREATE POLICY public_doors_tenant_isolation ON public_doors
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE public_doors IS
    'STU-O1 (task 1506): one public surface of an org (a CRM form, later a '
    'report page or a Studio surface). Only the SHA-256 of the token is kept. '
    'Only gateway/public_door.py writes it. The SECURITY DEFINER '
    'public_door_for_token reads it across tenants. crm_conversational.md CRM-M10.';

COMMIT;

-- ── 2. The definer read, in the steps of 550 ────────────────────────────────
--
-- One statement each, before the transaction of step 3, as 550 step 4 and
-- step 5 do. The policy is inert for every role except acb_definer.

GRANT SELECT ON TABLE public.public_doors TO acb_definer;

DROP POLICY IF EXISTS public_doors_definer_read ON public.public_doors;
CREATE POLICY public_doors_definer_read ON public.public_doors
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

-- ── 3. The lookup, in the steps of 550 ──────────────────────────────────────

BEGIN;

GRANT CREATE ON SCHEMA public TO acb_definer;

-- A restore with `--no-owner` gives the function to the role that restores.
-- The CREATE OR REPLACE below runs as acb_definer, so acb_definer must own it.
DO $owner$
BEGIN
    IF pg_catalog.to_regprocedure('public.public_door_for_token(text)') IS NOT NULL
       AND (SELECT pg_catalog.pg_get_userbyid(p.proowner) FROM pg_catalog.pg_proc p
             WHERE p.oid = pg_catalog.to_regprocedure(
                     'public.public_door_for_token(text)')) <> 'acb_definer' THEN
        ALTER FUNCTION public.public_door_for_token(text) OWNER TO acb_definer;
    END IF;
END
$owner$;

SELECT pg_catalog.set_config('acb.m600_owner', current_user, true);

SET ROLE acb_definer;

CREATE OR REPLACE FUNCTION public.public_door_for_token(p_token_hash text)
 RETURNS TABLE(door_id uuid, organization_id uuid, kind text, ref_id uuid,
               allowed_origins text[], status text)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
        RETURN;
    END IF;

    -- current_user is the OWNER inside a DEFINER function. A table with no
    -- RLS shows every row to it. A table with RLS shows every row only to a
    -- superuser or a BYPASSRLS owner.
    SELECT r.rolsuper OR r.rolbypassrls
            OR NOT (c.relrowsecurity OR c.relforcerowsecurity)
            -- 550 (AROH-1c): or a permissive SELECT policy USING (true) for
            -- this owner on this table (acb_definer, with no bypass).
            OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy p
                        WHERE p.polrelid = c.oid
                          AND p.polpermissive
                          AND p.polcmd IN ('r', '*')
                          AND r.oid = ANY (p.polroles)
                          AND pg_catalog.pg_get_expr(p.polqual, p.polrelid) = 'true')
      INTO sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid = 'public.public_doors'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'public_door_for_token: the owner % cannot see through '
            'row level security on public_doors, so no token resolves',
            current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT d.id, d.organization_id, d.kind, d.ref_id, d.allowed_origins, d.status
          FROM public.public_doors d
         WHERE d.token_hash = p_token_hash
           AND d.status = 'live';
END
$function$;

COMMENT ON FUNCTION public.public_door_for_token(text) IS
    'STU-O1 (task 1506): the live public door of a token hash, across every '
    'tenant. A closed row, an unknown hash and a bad input give no row. No '
    'row when the owner cannot see through RLS. crm_conversational.md CRM-M10.';

REVOKE ALL ON FUNCTION public.public_door_for_token(text) FROM PUBLIC;

DO $grants$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new function to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format(
                'REVOKE ALL ON FUNCTION public.public_door_for_token(text) FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT EXECUTE ON FUNCTION public.public_door_for_token(text) TO acb_app;
    END IF;
    -- The role that runs the ladder may grant it on, as 550 step 8 allows.
    EXECUTE pg_catalog.format(
        'GRANT EXECUTE ON FUNCTION public.public_door_for_token(text) '
        'TO %I WITH GRANT OPTION',
        pg_catalog.current_setting('acb.m600_owner'));
END
$grants$;

RESET ROLE;

-- acb_definer keeps no CREATE on the schema.
REVOKE CREATE ON SCHEMA public FROM acb_definer;

COMMIT;
