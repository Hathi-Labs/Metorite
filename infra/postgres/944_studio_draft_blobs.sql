-- ============================================================================
-- 944_studio_draft_blobs.sql: the draft history of a Studio app stores each
-- file text one time (WS-STU STU-CAP-3 slice A, task 7361).
--
-- What: one new table, one new column and one CHECK.
--       `studio_draft_blobs` holds one file text of the drafts of one app,
--       under the SHA-256 of its UTF-8 bytes.
--       `studio_draft_revisions.files_map` holds the map of path to SHA-256.
--       gateway/studio/revision_files.py is the one writer of the table.
-- Why:  project-docs/specs/ai_studio_rows/STU-CAP-3.md. Each save copied every
--       file of the app. 200 saves of a 5 MiB app held about 395 MiB.
-- Depends on: 130 (organization), 323 (the key apps_org_id_key), 596 and 600
--             (the revisions and their files).
--
-- The three forms of a revision:
-- * `files_map` NULL and `files` NULL: from before 600. The files are not known.
-- * `files_map` NULL and `files` an object: a full row, as before this file.
-- * `files_map` an object and `files` the marker {"#stored-apart": "1"}: a
--   reference row. `files_sha256` is the hash of the REAL files.
--
-- The marker is the R6 answer. Old code reads `files` only. The marker is a
-- path that `studio_paths.check_file_paths` refuses, so an undo in old code
-- stops and writes nothing. A NULL or an empty object there would clear the
-- draft or report a success that is not true.
--
-- Expand only (R6): one new table, and one nullable column with no default. No
-- old CHECK, no row and no trigger changes. Old code names no new column, and
-- its INSERT leaves `files_map` NULL. Idempotent.
--
-- No foreign key goes from a map to a text, because the map is JSON. The
-- writer holds the package row `FOR UPDATE`, and the reader proves
-- `files_sha256` on the files that it builds.
--
-- Tenant-scoped (R5): `organization_id` with the bound tenant as its DEFAULT,
-- ENABLE and FORCE row level security, and one policy in the NULLIF form of
-- 608. The key to the package is the pair (organization_id, app_id), because
-- a foreign key check skips RLS. Both keys cascade. No text is shared between
-- two apps, so no member can learn that another app holds a text.
-- A text is a part of the app, as a revision is. It names no person.
--
-- The new CHECK goes in NOT VALID, which reads no row under ACCESS EXCLUSIVE.
-- VALIDATE runs after the COMMIT under a lock that lets reads and writes go on,
-- as in 900. The file sets lock_timeout first, and the runner tries the whole
-- file again on a lock timeout.
--
-- The number is taken at build time (R1). Check it again at merge. Pinned by
-- tests/unit/test_studio_draft_blobs_r8.py, which finds this file by CONTENT,
-- never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The texts ───────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS studio_draft_blobs (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The package: an `apps` row of the same org.
    app_id           UUID NOT NULL,
    -- The SHA-256 of the UTF-8 bytes of `body`. The store computes it.
    sha256           TEXT NOT NULL,
    body             TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, app_id, sha256),
    CONSTRAINT studio_draft_blobs_package_fk FOREIGN KEY (organization_id, app_id)
        REFERENCES apps (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_draft_blobs_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    -- The cap of all the files of one app (900), so no legal text is refused.
    CONSTRAINT studio_draft_blobs_body_size CHECK (octet_length(body) <= 5242880)
);

CREATE INDEX IF NOT EXISTS studio_draft_blobs_org_idx ON studio_draft_blobs (organization_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_draft_blobs')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_draft_blobs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_draft_blobs FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_draft_blobs_tenant_isolation ON studio_draft_blobs;
        CREATE POLICY studio_draft_blobs_tenant_isolation ON studio_draft_blobs
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

-- ── 2. The map of a revision ───────────────────────────────────────────────
ALTER TABLE studio_draft_revisions ADD COLUMN IF NOT EXISTS files_map JSONB NULL;

DO $studio_draft_revisions_files_map$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'studio_draft_revisions'::regclass
           AND conname = 'studio_draft_revisions_files_map'
    ) THEN
        -- IS NOT DISTINCT FROM, because a CHECK passes on NULL.
        ALTER TABLE studio_draft_revisions ADD CONSTRAINT studio_draft_revisions_files_map CHECK (
            files_map IS NULL
            OR (jsonb_typeof(files_map) = 'object'
                AND files IS NOT DISTINCT FROM '{"#stored-apart": "1"}'::jsonb
                AND files_sha256 IS NOT NULL)) NOT VALID;
    END IF;
END
$studio_draft_revisions_files_map$;

COMMENT ON TABLE studio_draft_blobs IS
    'One file text of the drafts of one Studio package, under its SHA-256 (WS-STU STU-CAP-3). '
    'Only gateway/studio/revision_files.py writes it. ai_studio_rows/STU-CAP-3.md.';
COMMENT ON COLUMN studio_draft_revisions.files_map IS
    'The map of path to the SHA-256 of the text in studio_draft_blobs (WS-STU STU-CAP-3). NULL '
    'for a full row and for a revision from before G17b. With a map, files holds a marker.';

COMMIT;

ALTER TABLE studio_draft_revisions VALIDATE CONSTRAINT studio_draft_revisions_files_map;
