-- ============================================================================
-- 616_studio_code_lists.sql — the code lists of an org (WS-STU C23b-1,
-- task 3348).
--
-- What: two new tables.
--   1. `studio_code_lists`: one code list of an org, for one code system. It
--      holds the name, the licence note, the address of the importer and the
--      count of codes. One list for each system in an org.
--   2. `studio_codes`: one code of a list and its display text.
--   gateway/studio/code_lists_store.py is the one module that runs SQL on
--   them. No route and no screen reads them yet, so the store is dark.
-- Why:  ai_studio_rows/C23b.md. A `coded` field (C23a) holds
--       {system, code}. A member of the org imports a list of codes from a
--       file, and a search finds a code by its prefix or by a part of its
--       display text. C23b-2 adds the maps of a code (`studio_code_maps`).
-- Depends on: 130_org_access_control.sql (organization).
--
-- NO DATA OF A CODE SYSTEM SHIPS. This file creates empty tables. An admin
-- imports a file that the org is licensed to hold.
--
-- The checks follow C23a (acb_common/studio_fields.py):
--   * `system` is 1 to 32 characters from A-Z a-z 0-9 . _ - (_CODE_SYSTEM_RE).
--   * `code` is 1 to 64 characters, with no control character and no space
--     at either end (MAX_CODED_CHARS). A control character is U+0001 to
--     U+001F or U+007F, the set of `is_code`. The CHECK names that set by
--     code point, because [[:cntrl:]] follows the locale and can also match
--     the C1 set (U+0080 to U+009F), which `is_code` takes. The store checks
--     the exact rule first, and the CHECK is the last wall.
--   * `code_count` is at most 200000 (code_lists_store.MAX_CODES).
--
-- The indexes, and row level security (docs/rls_and_indexes.md):
--   * The key (organization_id, list_id, code) is unique.
--   * Under FORCE RLS, Postgres uses a clause as an index condition only
--     when each function in it is LEAKPROOF. `lower()` and LIKE are not. So
--     an index on lower(code) does not serve the app role. `code_key` holds
--     lower(code) as a stored column in the "C" collation, and a CHECK keeps
--     it equal. The comparisons of text are leakproof. So the prefix search
--     `code_key >= p AND code_key < p || U+10FFFF` uses
--     `studio_codes_prefix_idx` as the app role, and the index gives the
--     order of the answer too.
--   * No index serves the display search. It is a substring match
--     (LIKE '%abc%') over the rows of one list. LIKE is not leakproof, so
--     a trigram index would never serve the app role, and the R8 suite
--     measures the scan on 50,000 codes well under the bound of 300 ms. A
--     later slice can add a trigram index, expand only, if a role that
--     bypasses RLS needs one.
--
-- Expand only (R6): two new tables and their indexes. No rename, no drop, and
-- no change of an old object. Idempotent: CREATE TABLE IF NOT EXISTS,
-- CREATE INDEX IF NOT EXISTS, and an RLS block guarded on
-- relforcerowsecurity.
-- Tenant-scoped (R5): `organization_id`, ENABLE and FORCE row level
-- security, and one policy with USING and WITH CHECK in the NULLIF form of
-- 608. `REFERENCES` comes before `DEFAULT`, because the tenancy ratchet in
-- tests/unit/test_tenancy_boundary.py matches the two with no comma between.
-- A code names its list by (organization_id, list_id), because a foreign key
-- check skips RLS. It cascades, so a deleted list takes its codes.
--
-- The member purge keeps a list. A list is data of the org, and
-- `imported_by` keeps the address, as `pm_tasks.created_by` does (D63).
--
-- The number is taken at build time (R1): 616 was booked for this task.
-- Check it again at merge. Pinned by tests/unit/test_studio_code_lists.py and
-- tests/unit/test_studio_code_lists_r8.py, which find this file by CONTENT,
-- never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS studio_code_lists (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    id               UUID NOT NULL DEFAULT gen_random_uuid(),
    -- The code system, as the `system` of a coded field (C23a).
    system           TEXT NOT NULL,
    name             TEXT NOT NULL,
    -- The licence under which the org holds the list. A load shows it.
    licence_note     TEXT NULL,
    -- The address of the member who imported the list last, in lower case.
    imported_by      TEXT NOT NULL,
    code_count       INTEGER NOT NULL DEFAULT 0,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id),
    CONSTRAINT studio_code_lists_org_id_key UNIQUE (organization_id, id),
    CONSTRAINT studio_code_lists_system_uq UNIQUE (organization_id, system),
    CONSTRAINT studio_code_lists_system CHECK (system ~ '^[A-Za-z0-9._-]{1,32}$'),
    CONSTRAINT studio_code_lists_name CHECK (char_length(name) BETWEEN 1 AND 120),
    CONSTRAINT studio_code_lists_licence CHECK (
        licence_note IS NULL OR char_length(licence_note) BETWEEN 1 AND 2000),
    CONSTRAINT studio_code_lists_importer CHECK (
        imported_by <> '' AND imported_by = lower(imported_by)),
    CONSTRAINT studio_code_lists_count CHECK (code_count BETWEEN 0 AND 200000)
);

CREATE TABLE IF NOT EXISTS studio_codes (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    list_id          UUID NOT NULL,
    code             TEXT NOT NULL,
    -- lower(code), stored for the prefix search (the note above).
    code_key         TEXT COLLATE "C" NOT NULL,
    display          TEXT NOT NULL,
    CONSTRAINT studio_codes_pkey PRIMARY KEY (organization_id, list_id, code),
    CONSTRAINT studio_codes_list_fk FOREIGN KEY (organization_id, list_id)
        REFERENCES studio_code_lists (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_codes_code CHECK (
        char_length(code) BETWEEN 1 AND 64
        AND code !~ '[\x01-\x1f\x7f]'
        AND code = btrim(code)),
    CONSTRAINT studio_codes_code_key CHECK (code_key = lower(code)),
    CONSTRAINT studio_codes_display CHECK (char_length(display) BETWEEN 1 AND 500)
);

-- The prefix search of a code, on the stored key in the "C" collation.
CREATE INDEX IF NOT EXISTS studio_codes_prefix_idx
    ON studio_codes (organization_id, list_id, code_key);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_code_lists')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_code_lists ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_code_lists FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_code_lists_tenant_isolation ON studio_code_lists;
        CREATE POLICY studio_code_lists_tenant_isolation ON studio_code_lists
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_codes')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_codes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_codes FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_codes_tenant_isolation ON studio_codes;
        CREATE POLICY studio_codes_tenant_isolation ON studio_codes
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_code_lists IS
    'WS-STU C23b-1 (task 3348): one code list of an org, for one code system. '
    'Only gateway/studio/code_lists_store.py runs SQL on it. RLS covers the org.';
COMMENT ON TABLE studio_codes IS
    'WS-STU C23b-1 (task 3348): one code of a code list and its display text. '
    'Only gateway/studio/code_lists_store.py runs SQL on it. RLS covers the org.';

COMMIT;
