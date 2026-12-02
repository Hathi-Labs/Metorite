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
--       not read these tables as `anon`. So nothing needs these grants.
--
-- WHAT IT DOES NOT TOUCH.
--   * `service_role`. It bypasses RLS by design and Supabase owns that.
--   * The grants of PUBLIC. A function still has EXECUTE for PUBLIC by default.
--     The files 222, 230, 236, 263, 282, 300, 466 and 540 revoke it by name.
--   * The grants of `acb_app`, `acb_definer` and the owner.
--   * Schema USAGE. It lets a role see names only, and it is not a data grant.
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
BEGIN
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            RAISE NOTICE 'SEC-ANON: role % does not exist, skipped', r;
            CONTINUE;
        END IF;

        EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
        EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
        EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);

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

COMMIT;
