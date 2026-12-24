-- ============================================================================
-- 619_studio_code_favourites.sql — the favourite codes of each member for a
-- code list (WS-STU C23c, task 3349).
--
-- What: one new table, `studio_code_favourites`. A row says that one member
--       of the org marked one code of one list. A search by that member shows
--       the marked codes first. gateway/studio/code_lists_store.py is the one
--       module that runs SQL on it. No route and no screen reads it yet, so
--       the store is dark.
-- Why:  ai_studio_rows/C23c.md. It is member data: the store takes the
--       address from the session, never from a request.
-- Depends on: 130_org_access_control.sql (organization) and
--       616_studio_code_lists.sql (studio_code_lists).
--
-- The checks:
--   * `member_email` follows tool_gaps_email (504): not empty, lower case,
--     at most 320 characters.
--   * `code` follows studio_codes_code (616): 1 to 64 characters, no control
--     character (U+0001 to U+001F or U+007F, named by code point) and no
--     space at either end.
--   * The cap of 200 favourites of a member in one list is in the store,
--     under an advisory lock (code_lists_store.MAX_FAVOURITES). A CHECK
--     cannot count rows.
--
-- The keys:
--   * The key (organization_id, list_id, member_email, code) is unique. Its
--     index serves the favourites of one member in one list, with leakproof
--     comparisons only, so the app role reads it under FORCE RLS
--     (docs/rls_and_indexes.md).
--   * The composite foreign key (organization_id, list_id) names
--     studio_code_lists and cascades, so a deleted list takes its favourites.
--   * NO foreign key to studio_codes. A second import deletes the codes of a
--     list and inserts them again, so a key would delete each favourite. A
--     favourite whose code left the list stays, and the search does not show
--     it (an inner join to studio_codes).
--
-- Expand only (R6): one new table. No rename, no drop, and no change of an
-- old object. Idempotent: CREATE TABLE IF NOT EXISTS and an RLS block guarded
-- on relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level
-- security, and one policy with USING and WITH CHECK in the NULLIF form of
-- 608. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- RLS checks the org only. Each statement of the store names the member too.
--
-- The member purge deletes the favourites of the member in the bound org
-- (routes/admin/members.py, key `studio_code_favourites`).
--
-- The number is taken at build time (R1): 619 was booked for this task.
-- Check it again at merge. Pinned by tests/unit/test_studio_code_lists.py and
-- tests/unit/test_studio_code_favourites_r8.py, which find this file by
-- CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS studio_code_favourites (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    list_id          UUID NOT NULL,
    -- The address of the member, in lower case, from the session.
    member_email     TEXT NOT NULL,
    code             TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT studio_code_favourites_pkey
        PRIMARY KEY (organization_id, list_id, member_email, code),
    CONSTRAINT studio_code_favourites_list_fk FOREIGN KEY (organization_id, list_id)
        REFERENCES studio_code_lists (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_code_favourites_email CHECK (
        member_email <> '' AND member_email = lower(member_email)
        AND length(member_email) <= 320),
    CONSTRAINT studio_code_favourites_code CHECK (
        char_length(code) BETWEEN 1 AND 64
        AND code !~ '[\x01-\x1f\x7f]'
        AND code = btrim(code))
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_code_favourites')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_code_favourites ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_code_favourites FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_code_favourites_tenant_isolation ON studio_code_favourites;
        CREATE POLICY studio_code_favourites_tenant_isolation ON studio_code_favourites
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_code_favourites IS
    'WS-STU C23c (task 3349): the favourite codes of one member for a code list. '
    'Only gateway/studio/code_lists_store.py runs SQL on it. RLS covers the org, '
    'and each statement names the member.';

COMMIT;
