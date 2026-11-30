-- ============================================================================
-- 540_notes_meeting_org.sql — the read that tells the bot route which tenant
-- owns a meeting.
--
-- What: one SECURITY DEFINER function, `notes_meeting_org(p_meeting_id uuid)`.
--       It returns the `organization_id` of the `meeting` row with that id,
--       across every tenant, and nothing else. It writes nothing.
-- Why:  Metorite task 4126 · spec `project-docs/specs/note_taker_app.md`.
--
-- **The defect.** The meeting-bot worker asks `GET /notes/meetings/{id}/
-- live/wanted` whether it may stream a meeting. The worker holds only
-- `MEETING_BOT_TOKEN`, so no member and no tenant is bound. Production runs
-- `meeting`, `copilot_config` and `live_session` with FORCE RLS. An unbound
-- read sees no row, and the answer is never the setting of the meeting. So
-- the worker streamed each bot meeting, also with the setting `never`, and
-- each minute cost money. The route cannot bind the tenant first, because the
-- tenant is the answer to this read. This function gives that answer, and the
-- route then reads the setting in `tenant_session(org)`.
--
-- ── Why SECURITY DEFINER, and why it is safe here ───────────────────────────
--
-- It has the shape of 230 (`wa_account_for_phone_number_id`):
--
--   * It returns an ORGANIZATION ID. The gateway can already bind any tenant
--     (`bind_tenant`), so the org id gives the gateway nothing that it could
--     not take. The caller is the gateway alone. The route checks the bot
--     token before it calls this function, and it never returns the org id
--     to the worker. It returns no column of the meeting.
--   * `SET search_path = pg_catalog, pg_temp`, and every name is qualified
--     with `public.` or `pg_catalog.`. So a caller cannot plant a `meeting`
--     of its own in a schema that it controls.
--   * FORCE RLS binds the OWNER too, unless it is a superuser or BYPASSRLS
--     (see 221, 222 and 230). An owner that cannot see through RLS would
--     answer "no such meeting" for every tenant but its own. So the function
--     then returns no row and raises a WARNING into the server log.
--   * EXECUTE goes to `acb_app` only. Supabase gives a new function to
--     `anon`, `authenticated` and `service_role` by default privileges, and
--     PostgREST publishes it as an RPC. So the file revokes it from PUBLIC
--     and from those three by name.
--
-- **plpgsql, not LANGUAGE sql.** The ladder never applies `generated/`, so
-- `meeting.organization_id` does not exist on a fresh ladder database. A
-- LANGUAGE sql body is checked when the function is created, and it fails
-- there. A plpgsql body resolves its names when it runs. On the ladder shape
-- a call raises `undefined_column`. That is loud, and the ladder shape has no
-- tenant to bind in any case.
--
-- Depends on: 01_schema.sql (`meeting`). Works on the ladder shape and on the
--       tenancy shape (generated/01..04). Expand only and idempotent: CREATE
--       OR REPLACE FUNCTION, and no table, column or index.
--
-- Fences: `tests/unit/test_notes_live_wanted_r8.py` (FORCE RLS, as a role
-- that is not a superuser, not the owner and not BYPASSRLS), which finds this
-- file by content and never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE OR REPLACE FUNCTION public.notes_meeting_org(p_meeting_id uuid)
RETURNS TABLE (organization_id uuid)
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $notes_meeting_org$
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
$notes_meeting_org$;

COMMENT ON FUNCTION public.notes_meeting_org(uuid) IS
    'The tenant of one meeting, across every tenant. No row when the owner '
    'cannot see through RLS. Only acb_app may run it. Task 4126, '
    'note_taker_app.md (the /live/wanted bot route).';

REVOKE ALL ON FUNCTION public.notes_meeting_org(uuid) FROM PUBLIC;

DO $grants$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new function to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE format(
                'REVOKE ALL ON FUNCTION public.notes_meeting_org(uuid) FROM %I',
                r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT EXECUTE ON FUNCTION public.notes_meeting_org(uuid) TO acb_app;
    END IF;
END
$grants$;

COMMIT;
