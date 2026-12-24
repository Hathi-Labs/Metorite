-- ============================================================================
-- 599_revoke_anon_authenticated_grants.sql — SEC-ANON (task 4935)
--
-- WHAT. Take every table, sequence and function grant in schema `public` away
--       from the Supabase roles `anon` and `authenticated`. Also remove their
--       DEFAULT privileges, so a table made later does not get them back.
--
-- WHY.  The Supabase Data API (PostgREST) serves a table in an exposed schema
--       to `anon` and `authenticated`. The anon key is public by design. On 14
--       tables that RLS does not cover, both roles hold grants. The tables
--       include provider_keys, agent_token, auth_email_otp_token,
--       user_identity, organization, org_membership, mcp_servers and
--       model_config. The Data API answers 503 today (PGRST002), so the risk is
--       latent. A recovery of its schema cache would open it.
--
--       Metorite reaches Postgres as `acb_app` (saas_multitenancy.md §1.9a). No
--       file in this repo imports supabase-js or calls /rest/v1. The only use
--       of the anon key is Supabase Auth (`operator_signin.py`), and Auth does
--       not read these tables as `anon`. So no code of ours needs these grants.
--       One thing to check before the run on a Supabase project: Storage
--       policies on `storage.objects` act as `authenticated` (the backup and
--       the file store sign in with the anon key). Run
--       `select policyname, qual, with_check from pg_policies where
--       schemaname = 'storage'` and confirm that none names `public.`.
--
-- WHAT IT DOES NOT TOUCH.
--   * `service_role`. It bypasses RLS by design and Supabase owns that.
--   * The grants of PUBLIC. A function still has EXECUTE for PUBLIC by default.
--     The files 222, 230, 236, 263, 282, 300, 466 and 540 revoke it by name.
--   * The grants of `acb_app`, `acb_definer` and the owner.
--   * Schema USAGE. It lets a role see names only, and it is not a data grant.
--
-- THE FILE REMOVES THE GRANTS OF THE ROLE THAT RUNS IT. REVOKE removes only a
-- grant that the current role (or a role it acts for) made. A grant made by
-- another grantor stays, with a WARNING that the runner hides. So the last
-- block reads the catalog again. A table, view or column grant that survives
-- makes the file FAIL and name each one, and the transaction rolls back. A
-- sequence or function grant that survives gives a WARNING. The remedy is to
-- run the REVOKE as the grantor, by hand, and then run the file again.
--
-- A database with no `anon` or `authenticated` role (the dev ladder, Cloud SQL
-- with no Supabase) skips each missing role. A default-privilege rule that is
-- held by a role this session may not act for gives a NOTICE and no error.
--
-- Depends on: nothing. Expand only (it removes grants, no table or column) and
--       idempotent: a second run revokes nothing more.
--
-- ROLLBACK (by hand, only on a Supabase project, and only when a feature of
-- Supabase needs it):
--       GRANT ALL ON ALL TABLES IN SCHEMA public TO anon, authenticated;
--       GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO anon, authenticated;
--       GRANT ALL ON ALL FUNCTIONS IN SCHEMA public TO anon, authenticated;
--   Do not run it while RLS is off on a table. That reopens the hole.
--
-- Fence: `tests/unit/test_revoke_anon_grants_r8.py` (R8, a real Postgres). It
-- finds this file by its SEC-ANON marker and never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

DO $sec_anon$
DECLARE
    r        text;
    owner_r  text;
    obj      record;
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            RAISE NOTICE 'SEC-ANON: role % does not exist, skipped', r;
            CONTINUE;
        END IF;

        -- The bulk form fails as a whole when the runner holds no privilege on one
        -- object. Then each object gets its own REVOKE, and the check at the end
        -- names the objects that kept a grant.
        BEGIN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL ROUTINES IN SCHEMA public FROM %I', r);
        EXCEPTION WHEN insufficient_privilege THEN
            RAISE NOTICE 'SEC-ANON: bulk REVOKE refused for %, going object by object', r;
            FOR obj IN
                SELECT CASE c.relkind WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END AS kind,
                       c.oid::regclass::text AS name
                  FROM pg_catalog.pg_class c
                 WHERE c.relnamespace = 'public'::regnamespace
                   AND c.relkind IN ('r', 'v', 'm', 'p', 'f', 'S')
                UNION ALL
                SELECT 'ROUTINE', f.oid::regprocedure::text
                  FROM pg_catalog.pg_proc f
                 WHERE f.pronamespace = 'public'::regnamespace
            LOOP
                BEGIN
                    EXECUTE format('REVOKE ALL ON %s %s FROM %I', obj.kind, obj.name, r);
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'SEC-ANON: no right to revoke % on % %', r, obj.kind, obj.name;
                END;
            END LOOP;
        END;

        -- Default privileges belong to the role that creates the object. Supabase
        -- sets them for `postgres` and `supabase_admin`, and ours may sit under
        -- the role that runs the ladder. Clear each one this session can reach.
        FOREACH owner_r IN ARRAY ARRAY[current_user::text, 'postgres', 'supabase_admin']
        LOOP
            IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = owner_r) THEN
                CONTINUE;
            END IF;
            BEGIN
                EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                               'REVOKE ALL ON TABLES FROM %I', owner_r, r);
                EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                               'REVOKE ALL ON SEQUENCES FROM %I', owner_r, r);
                EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                               'REVOKE ALL ON FUNCTIONS FROM %I', owner_r, r);
            EXCEPTION WHEN insufficient_privilege THEN
                RAISE NOTICE 'SEC-ANON: no right to change the default privileges of % for %',
                    owner_r, r;
            END;
        END LOOP;
    END LOOP;
END
$sec_anon$;

-- Verify the result. The REVOKE above fails silently for a grant of another
-- grantor, and a ledger line that says "applied" must not hide that (R8, rule 8).
DO $sec_anon_check$
DECLARE
    rel_left text;
    fn_left  text;
BEGIN
    SELECT string_agg(DISTINCT what, ', ' ORDER BY what) INTO rel_left FROM (
        SELECT g.rolname || ' on ' || c.relname AS what
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
          CROSS JOIN LATERAL pg_catalog.aclexplode(c.relacl) a
          JOIN pg_catalog.pg_roles g ON g.oid = a.grantee
         WHERE n.nspname = 'public' AND g.rolname IN ('anon', 'authenticated')
           AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
        UNION ALL
        SELECT g.rolname || ' on ' || c.relname || '.' || t.attname
          FROM pg_catalog.pg_attribute t
          JOIN pg_catalog.pg_class c ON c.oid = t.attrelid
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
          CROSS JOIN LATERAL pg_catalog.aclexplode(t.attacl) a
          JOIN pg_catalog.pg_roles g ON g.oid = a.grantee
         WHERE n.nspname = 'public' AND g.rolname IN ('anon', 'authenticated')
           AND NOT t.attisdropped
    ) s;
    IF rel_left IS NOT NULL THEN
        RAISE EXCEPTION 'SEC-ANON: grants remain on tables, views or columns (made by another grantor): %',
            rel_left;
    END IF;

    SELECT string_agg(DISTINCT what, ', ' ORDER BY what) INTO fn_left FROM (
        SELECT g.rolname || ' on ' || c.relname AS what
          FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
          CROSS JOIN LATERAL pg_catalog.aclexplode(c.relacl) a
          JOIN pg_catalog.pg_roles g ON g.oid = a.grantee
         WHERE n.nspname = 'public' AND g.rolname IN ('anon', 'authenticated')
           AND c.relkind = 'S'
        UNION ALL
        SELECT g.rolname || ' on ' || f.proname || '()'
          FROM pg_catalog.pg_proc f
          JOIN pg_catalog.pg_namespace n ON n.oid = f.pronamespace
          CROSS JOIN LATERAL pg_catalog.aclexplode(f.proacl) a
          JOIN pg_catalog.pg_roles g ON g.oid = a.grantee
         WHERE n.nspname = 'public' AND g.rolname IN ('anon', 'authenticated')
    ) s;
    IF fn_left IS NOT NULL THEN
        RAISE WARNING 'SEC-ANON: grants remain on sequences or functions (another grantor, or an object this session may not change): %',
            fn_left;
    END IF;
END
$sec_anon_check$;

COMMIT;
