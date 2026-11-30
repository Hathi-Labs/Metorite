-- ============================================================================
-- 550_acb_definer_lookups.sql — the cross-tenant lookups work when no role
-- has BYPASSRLS (Cloud SQL).
--
-- What: one NOLOGIN role, `acb_definer`, owns the 9 SECURITY DEFINER lookups
--       that must see every tenant. One permissive SELECT policy `TO
--       acb_definer USING (true)` on each table that they read. Each guard
--       also accepts that policy.
-- Why:  Metorite task 4416 (AROH-1c, epic 4236). Found by AROH-1 (task 4238).
--
-- ── The defect ──────────────────────────────────────────────────────────────
--
-- FORCE RLS binds the table OWNER too, unless it is a superuser or BYPASSRLS.
-- On Supabase the owner has BYPASSRLS, so these lookups see every tenant. On
-- Cloud SQL (PG16) no role has it, and `cloudsqlsuperuser` cannot grant it. So
-- each lookup found its guard false, logged a WARNING and returned NULL or no
-- row: WhatsApp routing, the GitHub webhook, the Google grant checks, the
-- meeting bot, the chat id check and the failure band all stopped.
--
-- ── The 9 lookups (each one reads across tenants by design) ────────────────
--
--   chat_session_exists(text)                 222   chat_session
--   wa_account_for_phone_number_id(text)      230   wa_accounts
--   whatsapp_member_links_for_phone(text)     236   whatsapp_member_links
--   whatsapp_member_link_for_code(text,text)  236   whatsapp_member_links
--   github_installation_org(bigint)           282   integration_connections
--   email_gmail_grant_shared(text,uuid)       425   email_accounts, integration_connections
--   kb_google_drive_grant_shared(text,uuid)   425   integration_connections
--   notes_meeting_org(uuid)                   540   meeting
--   failure_org_band(text)                    466   failure_org_days (and failure_config)
--
-- The other SECURITY DEFINER functions do not change:
--   * record_detached_purges and failure_tally raise unless app.tenant_id is
--     bound, and they touch only rows of the bound org. The tenant policy
--     already admits those rows for the owner.
--   * claim_detached_purge, settle_detached_purge, failure_due,
--     failure_due_v2, failure_set and failure_prune_daily read tables with
--     no RLS.
--
-- ── Why this is safe ────────────────────────────────────────────────────────
--
--   * `acb_definer` has NOLOGIN, and no SUPERUSER, BYPASSRLS, REPLICATION,
--     CREATEDB or CREATEROLE. Only these 9 bodies run as it. Each body is
--     fixed SQL with `SET search_path = pg_catalog, pg_temp`.
--   * The owner joins it WITH SET and WITHOUT INHERIT (PG16+). ALTER OWNER
--     needs SET. Without INHERIT, a session of the owner does not get the
--     `TO acb_definer` policies, so FORCE RLS still binds the owner. The file
--     RAISES when an owner without bypass would inherit the role.
--   * The app role never joins it. `acb_app` is not changed.
--   * `USING (true)` is a constant. The planner folds `tenant_qual OR true`
--     to true, so an empty `app.tenant_id` ('') never reaches the `::uuid`
--     cast of the tenant policy inside these lookups.
--   * The policies are FOR SELECT, and the role gets SELECT only.
--   * A guard still answers NULL and logs a WARNING when its policy is gone.
--     "I cannot see" never becomes "no such row".
--
-- ── Supabase production ─────────────────────────────────────────────────────
--
-- The results do not change. Before: the owner sees every row (BYPASSRLS).
-- After: acb_definer sees every row (USING (true)). The bodies are the same
-- except one term of the guard. The EXECUTE grants stay (CREATE OR REPLACE
-- and ALTER OWNER keep the ACL). ALTER OWNER moves the implicit EXECUTE of
-- the old owner, so this file grants EXECUTE on the 9 back to it.
-- ⚠️ This is the first migration that creates a database role. The role is
-- cluster-wide, so the CREATE catches a parallel ladder build.
--
-- ── Rules for a later migration (fence: tests/unit/test_definer_lookups.py) ─
--
--   * Do NOT edit 222, 230, 236, 263, 282, 300, 425, 466 or 540. The runner
--     re-applies an edited file. Its old CREATE OR REPLACE puts back the old
--     guard: NULL everywhere, and "must be owner" on Cloud SQL.
--   * To change one of the 9, write a new file. Grant CREATE on the schema to
--     acb_definer, `SET ROLE acb_definer`, CREATE OR REPLACE, `RESET ROLE`,
--     revoke CREATE. Keep the pg_policy term in the guard.
--   * A new cross-tenant lookup: the same steps, plus a policy below.
--   * After a restore with `--no-owner --no-acl`, apply this file again by
--     hand. It is idempotent.
--   * On PG16+ the owner holds acb_definer without INHERIT, so it is not the
--     owner of the 9. It keeps EXECUTE WITH GRANT OPTION, so GRANT EXECUTE on
--     them works. ALTER FUNCTION on them needs `SET ROLE acb_definer`.
--   * One server, two owners (Cloud SQL: `postgres` and the stack's `acb`):
--     the owner that runs this file first makes the role. A second owner then
--     needs `GRANT acb_definer TO <it> WITH INHERIT FALSE, SET TRUE` from the
--     first one. Step 3 stops with that statement.
--
-- Fences: tests/unit/test_definer_lookups.py (hermetic) and
--         tests/unit/test_definer_lookups_r8.py (R8: a Cloud SQL owner emulated
--         on any Postgres, and the catalog fence).
-- Idempotent: every step checks or replaces. A second run changes nothing.
-- Steps 6 to 9 run in one transaction. The runner sends a file to psql
-- statement by statement, and between ALTER OWNER (step 6) and the new bodies
-- (step 7) each lookup would answer NULL. So no session sees the lookups half
-- moved, and a failure there leaves nothing behind (not the CREATE on the
-- schema either). Steps 1 to 5 run before it, one statement at a time: they
-- change no answer until the owners move, and so each policy takes its
-- ACCESS EXCLUSIVE lock on a busy table for one statement only.
-- ============================================================================

-- 1. The role. A parallel ladder build on the same cluster can race the
--    check, so the CREATE catches the duplicate.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_definer') THEN
        CREATE ROLE acb_definer NOLOGIN NOINHERIT;
    END IF;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;
END
$$;

-- 2. The role must have no power of its own.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles
                WHERE rolname = 'acb_definer'
                  AND (rolsuper OR rolbypassrls OR rolreplication OR rolcanlogin
                       OR rolcreatedb OR rolcreaterole)) THEN
        RAISE EXCEPTION '550: acb_definer has a power it must not have '
                        '(SUPERUSER, BYPASSRLS, REPLICATION, LOGIN, CREATEDB '
                        'or CREATEROLE). Stop.'
            USING ERRCODE = '42501';
    END IF;
END
$$;

-- 3. The owner joins it with SET and without INHERIT. Only a superuser or a
--    role with ADMIN on acb_definer may grant it (Cloud SQL also lets a
--    cloudsqlsuperuser member grant a role that it made). On a server with
--    two owners, another owner may have made it. Then the GRANT fails, and
--    the file names the GRANT that its maker must run, and stops.
DO $$
DECLARE
    v_me     oid := (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user);
    v_role   oid := (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = 'acb_definer');
    v_bypass boolean := (SELECT rolsuper OR rolbypassrls
                           FROM pg_catalog.pg_roles WHERE oid = v_me);
    v_admins text;
    v_heirs  text;
BEGIN
    IF pg_catalog.current_setting('server_version_num')::int >= 160000 THEN
        IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_auth_members m
                        WHERE m.roleid = v_role AND m.member = v_me AND m.set_option) THEN
            -- Try the grant. The catalog cannot say beforehand who may grant:
            -- Cloud SQL lets a cloudsqlsuperuser member grant a role that it
            -- made with no ADMIN row (measured on aroh-sql-test, task 4416).
            BEGIN
                EXECUTE 'GRANT acb_definer TO CURRENT_USER WITH INHERIT FALSE, SET TRUE';
            EXCEPTION WHEN insufficient_privilege THEN
                SELECT pg_catalog.string_agg(DISTINCT pg_catalog.pg_get_userbyid(m.member), ', ')
                  INTO v_admins
                  FROM pg_catalog.pg_auth_members m
                 WHERE m.roleid = v_role AND m.admin_option;
                RAISE EXCEPTION '550: % cannot join acb_definer, which another role made '
                                '(ADMIN: %). As that role, run: GRANT acb_definer TO % '
                                'WITH INHERIT FALSE, SET TRUE; then apply 550 again.',
                                current_user, COALESCE(v_admins, 'its maker or a superuser'),
                                current_user
                    USING ERRCODE = '42501';
            END;
        END IF;
    ELSIF NOT pg_catalog.pg_has_role(v_me, v_role, 'MEMBER') THEN
        -- Before PG16 a member inherits when its role has INHERIT. Only an
        -- owner with bypass may take that path: it sees every row already.
        IF NOT v_bypass THEN
            RAISE EXCEPTION '550: PG < 16 and the owner % has no bypass, so it '
                            'would inherit the acb_definer policies. Stop.', current_user
                USING ERRCODE = '42501';
        END IF;
        EXECUTE 'GRANT acb_definer TO CURRENT_USER';
    END IF;

    -- No role without bypass may hold the privileges of acb_definer, directly
    -- or through another role. Such a role gets the USING (true) policies in
    -- its own sessions.
    SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
      INTO v_heirs
      FROM pg_catalog.pg_roles r
     WHERE r.oid <> v_role
       AND NOT (r.rolsuper OR r.rolbypassrls)
       AND pg_catalog.pg_has_role(r.oid, v_role, 'USAGE');
    IF v_heirs IS NOT NULL THEN
        RAISE EXCEPTION '550: roles without bypass inherit acb_definer: %. They would '
                        'read every tenant of the definer tables. Stop.', v_heirs
            USING ERRCODE = '42501';
    END IF;
END
$$;

-- 4. Read access: the tables that the 9 lookups read, and nothing more.
--    Table level, because generated/01_add_columns.sql adds organization_id
--    to meeting and wa_accounts AFTER the ladder: a column grant here would
--    fail on a fresh database, and miss the column later.
GRANT USAGE ON SCHEMA public TO acb_definer;
GRANT SELECT ON TABLE public.chat_session,
                      public.wa_accounts,
                      public.whatsapp_member_links,
                      public.integration_connections,
                      public.email_accounts,
                      public.meeting,
                      public.failure_org_days,
                      public.failure_config
    TO acb_definer;

-- 5. One SELECT policy for acb_definer on each table with tenant rows. It is
--    inert while a table has RLS off. generated/04_policies.sql drops only
--    `<table>_tenant_isolation`, so it never removes these.
DROP POLICY IF EXISTS chat_session_definer_read ON public.chat_session;
CREATE POLICY chat_session_definer_read ON public.chat_session
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS wa_accounts_definer_read ON public.wa_accounts;
CREATE POLICY wa_accounts_definer_read ON public.wa_accounts
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS whatsapp_member_links_definer_read ON public.whatsapp_member_links;
CREATE POLICY whatsapp_member_links_definer_read ON public.whatsapp_member_links
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS integration_connections_definer_read ON public.integration_connections;
CREATE POLICY integration_connections_definer_read ON public.integration_connections
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS email_accounts_definer_read ON public.email_accounts;
CREATE POLICY email_accounts_definer_read ON public.email_accounts
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS meeting_definer_read ON public.meeting;
CREATE POLICY meeting_definer_read ON public.meeting
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

DROP POLICY IF EXISTS failure_org_days_definer_read ON public.failure_org_days;
CREATE POLICY failure_org_days_definer_read ON public.failure_org_days
    AS PERMISSIVE FOR SELECT TO acb_definer USING (true);

BEGIN;

-- 6. Keep the owner's name, then move the 9 lookups to acb_definer. ALTER
--    OWNER needs CREATE on the schema for the new owner. Step 9 revokes it.
--    A second run of ALTER OWNER to the same owner does nothing.
SELECT pg_catalog.set_config('acb.m550_owner', current_user, false);
GRANT CREATE ON SCHEMA public TO acb_definer;

ALTER FUNCTION public.chat_session_exists(text) OWNER TO acb_definer;
ALTER FUNCTION public.wa_account_for_phone_number_id(text) OWNER TO acb_definer;
ALTER FUNCTION public.whatsapp_member_links_for_phone(text) OWNER TO acb_definer;
ALTER FUNCTION public.whatsapp_member_link_for_code(text, text) OWNER TO acb_definer;
ALTER FUNCTION public.github_installation_org(bigint) OWNER TO acb_definer;
ALTER FUNCTION public.email_gmail_grant_shared(text, uuid) OWNER TO acb_definer;
ALTER FUNCTION public.kb_google_drive_grant_shared(text, uuid) OWNER TO acb_definer;
ALTER FUNCTION public.notes_meeting_org(uuid) OWNER TO acb_definer;
ALTER FUNCTION public.failure_org_band(text) OWNER TO acb_definer;

-- 7. As acb_definer (the owner of the 9 now), replace each body. The body is
--    the one that the ladder installed, with one more term in the guard: a
--    permissive SELECT policy USING (true) for current_user on the table.
SET ROLE acb_definer;

-- chat_session_exists(text)
CREATE OR REPLACE FUNCTION public.chat_session_exists(p_id text)
 RETURNS boolean
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    sees_all boolean;
BEGIN
    IF p_id IS NULL OR p_id = '' THEN
        RETURN false;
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
       AND c.oid = 'public.chat_session'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RETURN NULL;   -- cannot tell; the caller denies
    END IF;

    RETURN EXISTS (SELECT 1 FROM public.chat_session WHERE id = p_id);
END
$function$;

-- wa_account_for_phone_number_id(text)
CREATE OR REPLACE FUNCTION public.wa_account_for_phone_number_id(p_phone_number_id text)
 RETURNS TABLE(account_id uuid, organization_id uuid)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_phone_number_id IS NULL OR p_phone_number_id = '' THEN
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
       AND c.oid = 'public.wa_accounts'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'wa_account_for_phone_number_id: the owner % cannot see through '
            'row level security on wa_accounts, so no number resolves',
            current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT a.id, a.organization_id
          FROM public.wa_accounts a
         WHERE a.phone_number_id = p_phone_number_id
           AND a.provider = 'cloud_api';
END
$function$;

-- whatsapp_member_links_for_phone(text)
CREATE OR REPLACE FUNCTION public.whatsapp_member_links_for_phone(p_wa_id text)
 RETURNS TABLE(organization_id uuid, member_email text, is_current boolean)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_wa_id IS NULL OR p_wa_id = '' THEN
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
       AND c.oid = 'public.whatsapp_member_links'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'whatsapp_member_links_for_phone: the owner % cannot see through '
            'row level security on whatsapp_member_links, so no phone resolves',
            current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT l.organization_id, l.member_email, l.is_current
          FROM public.whatsapp_member_links l
         WHERE l.wa_id = p_wa_id
           AND l.status = 'active'
         ORDER BY l.is_current DESC, l.linked_at;
END
$function$;

-- whatsapp_member_link_for_code(text,text)
CREATE OR REPLACE FUNCTION public.whatsapp_member_link_for_code(p_code_hash text, p_wa_id text)
 RETURNS TABLE(id uuid, organization_id uuid, member_email text, status text, code_expires_at timestamp with time zone)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_code_hash IS NULL OR p_code_hash = ''
       OR p_wa_id IS NULL OR p_wa_id = '' THEN
        RETURN;
    END IF;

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
       AND c.oid = 'public.whatsapp_member_links'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'whatsapp_member_link_for_code: the owner % cannot see through '
            'row level security on whatsapp_member_links, so no code resolves',
            current_user;
        RETURN;
    END IF;

    -- A pending row: the code is live. An active row: the same phone sent
    -- the same code again, so the caller answers success and changes
    -- nothing. Any other row, and an active row of another phone, is no row.
    RETURN QUERY
        SELECT l.id, l.organization_id, l.member_email, l.status,
               l.code_expires_at
          FROM public.whatsapp_member_links l
         WHERE l.code_hash = p_code_hash
           AND (   (l.status = 'pending' AND l.code_expires_at > pg_catalog.now())
                OR (l.status = 'active' AND l.wa_id = p_wa_id));
END
$function$;

-- github_installation_org(bigint)
CREATE OR REPLACE FUNCTION public.github_installation_org(p_installation_id bigint)
 RETURNS TABLE(organization_id uuid)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_installation_id IS NULL OR p_installation_id <= 0 THEN
        RETURN;
    END IF;

    -- current_user is the OWNER inside a DEFINER function. A table with RLS
    -- shows every row only to a superuser or a BYPASSRLS owner.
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
       AND c.oid = 'public.integration_connections'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'github_installation_org: the owner % cannot see through row '
            'level security on integration_connections, so no installation '
            'resolves', current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT c.organization_id
          FROM public.integration_connections c
         WHERE c.provider = 'github'
           AND c.provider_meta ? 'installation_id'
           AND c.status <> 'disconnected'
           AND c.provider_meta->>'installation_id' = p_installation_id::text;
END
$function$;

-- email_gmail_grant_shared(text,uuid)
CREATE OR REPLACE FUNCTION public.email_gmail_grant_shared(p_email text, p_exclude uuid)
 RETURNS boolean
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    sees_all boolean;
BEGIN
    IF p_email IS NULL OR pg_catalog.btrim(p_email) = '' THEN
        RETURN NULL;   -- cannot tell; the caller skips the revoke
    END IF;

    -- current_user is the OWNER inside a DEFINER function. A table with no
    -- RLS shows every row to it. A table with RLS shows every row only to a
    -- superuser or a BYPASSRLS owner. Both tables must show every row.
    SELECT pg_catalog.bool_and(r.rolsuper OR r.rolbypassrls
            OR NOT (c.relrowsecurity OR c.relforcerowsecurity)
            -- 550 (AROH-1c): or a permissive SELECT policy USING (true) for
            -- this owner on this table (acb_definer, with no bypass).
            OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy p
                        WHERE p.polrelid = c.oid
                          AND p.polpermissive
                          AND p.polcmd IN ('r', '*')
                          AND r.oid = ANY (p.polroles)
                          AND pg_catalog.pg_get_expr(p.polqual, p.polrelid) = 'true'))
      INTO sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid IN ('public.email_accounts'::pg_catalog.regclass,
                     'public.integration_connections'::pg_catalog.regclass);

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'email_gmail_grant_shared: the owner % cannot see through '
            'row level security on email_accounts or integration_connections, '
            'so no revoke runs',
            current_user;
        RETURN NULL;   -- cannot tell; the caller skips the revoke
    END IF;

    RETURN EXISTS (
        SELECT 1 FROM public.email_accounts a
         WHERE a.provider = 'gmail'
           AND pg_catalog.lower(a.email_address) = pg_catalog.lower(p_email)
           AND (p_exclude IS NULL OR a.id <> p_exclude)
    ) OR EXISTS (
        -- WS-61 KC-1a: a live Drive connection of the same Google account
        -- holds the same grant. A Gmail disconnect must not end it.
        SELECT 1 FROM public.integration_connections ic
         WHERE ic.provider IN ('google_drive', 'google_calendar')
           AND ic.status <> 'disconnected'
           AND pg_catalog.lower(ic.provider_meta ->> 'account_email')
               = pg_catalog.lower(pg_catalog.btrim(p_email))
           AND (p_exclude IS NULL OR ic.id <> p_exclude)
    );
END
$function$;

-- kb_google_drive_grant_shared(text,uuid)
CREATE OR REPLACE FUNCTION public.kb_google_drive_grant_shared(p_email text, p_exclude uuid)
 RETURNS boolean
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    sees_all boolean;
BEGIN
    IF p_email IS NULL OR pg_catalog.btrim(p_email) = '' THEN
        RETURN NULL;   -- cannot tell; the caller skips the revoke
    END IF;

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
       AND c.oid = 'public.integration_connections'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'kb_google_drive_grant_shared: the owner % cannot see through '
            'row level security on integration_connections, so no revoke runs',
            current_user;
        RETURN NULL;   -- cannot tell; the caller skips the revoke
    END IF;

    RETURN EXISTS (
        SELECT 1 FROM public.integration_connections ic
         WHERE ic.provider IN ('google_drive', 'google_calendar')
           AND ic.status <> 'disconnected'
           AND pg_catalog.lower(ic.provider_meta ->> 'account_email')
               = pg_catalog.lower(pg_catalog.btrim(p_email))
           AND (p_exclude IS NULL OR ic.id <> p_exclude)
    );
END
$function$;

-- notes_meeting_org(uuid)
CREATE OR REPLACE FUNCTION public.notes_meeting_org(p_meeting_id uuid)
 RETURNS TABLE(organization_id uuid)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_meeting_id IS NULL THEN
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
       AND c.oid = 'public.meeting'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'notes_meeting_org: the owner % cannot see through row level '
            'security on meeting, so no meeting resolves', current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT m.organization_id
          FROM public.meeting m
         WHERE m.id = p_meeting_id;
END
$function$;

-- failure_org_band(text)
CREATE OR REPLACE FUNCTION public.failure_org_band(p_fp text)
 RETURNS text
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
DECLARE
    v_internal uuid;
    v_sees_all boolean;
    v_count    bigint;
BEGIN
    SELECT c.internal_org INTO v_internal FROM public.failure_config c;
    IF v_internal IS NULL THEN
        RAISE EXCEPTION 'failure_org_band: failure_config has no row' USING ERRCODE = '42501';
    END IF;
    IF NULLIF(pg_catalog.current_setting('app.tenant_id', true), '')::uuid
           IS DISTINCT FROM v_internal THEN
        RAISE EXCEPTION 'failure_org_band: only the internal org runs it'
            USING ERRCODE = '42501';
    END IF;

    -- current_user is the OWNER here. A table with RLS shows every row only
    -- to a superuser or a BYPASSRLS owner. Else: cannot tell.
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
      INTO v_sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid = 'public.failure_org_days'::pg_catalog.regclass;
    IF NOT COALESCE(v_sees_all, false) THEN
        RETURN NULL;
    END IF;

    SELECT pg_catalog.count(DISTINCT o.organization_id) INTO v_count
      FROM public.failure_org_days o
     WHERE o.fingerprint = p_fp
       AND o.day > (pg_catalog.now() AT TIME ZONE 'UTC')::date - 30;
    RETURN CASE WHEN v_count >= 3 THEN v_count::text
                WHEN v_count >= 1 THEN '<3'
                ELSE '0' END;
END
$function$;

-- 8. The implicit EXECUTE of the old owner moved with ALTER OWNER. Give it
--    back WITH GRANT OPTION, so that no caller that ran as the owner loses a
--    lookup, and the owner can still grant EXECUTE on the 9 to an app role.
--    (On PG16+ the owner holds acb_definer without INHERIT, so it is no
--    longer the owner of the 9. ALTER FUNCTION on them needs SET ROLE.)
DO $$
DECLARE
    v_owner text := pg_catalog.current_setting('acb.m550_owner');
    v_fn    text;
BEGIN
    FOREACH v_fn IN ARRAY ARRAY[
        'public.chat_session_exists(text)',
        'public.wa_account_for_phone_number_id(text)',
        'public.whatsapp_member_links_for_phone(text)',
        'public.whatsapp_member_link_for_code(text, text)',
        'public.github_installation_org(bigint)',
        'public.email_gmail_grant_shared(text, uuid)',
        'public.kb_google_drive_grant_shared(text, uuid)',
        'public.notes_meeting_org(uuid)',
        'public.failure_org_band(text)'
    ] LOOP
        EXECUTE pg_catalog.format('GRANT EXECUTE ON FUNCTION %s TO %I WITH GRANT OPTION',
                                  v_fn, v_owner);
    END LOOP;
END
$$;

RESET ROLE;

-- 9. acb_definer keeps no CREATE on the schema.
REVOKE CREATE ON SCHEMA public FROM acb_definer;

COMMIT;
