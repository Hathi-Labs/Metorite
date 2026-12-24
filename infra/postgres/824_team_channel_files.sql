-- ============================================================================
-- 824_team_channel_files.sql: the photos and the files of a linked WhatsApp
-- group (FILES-1a, task 6748).
--
-- What:
--   1. `team_channel_files`: the file that a person shared, or the reason why
--      there is none. At most one row for each message.
--   2. `team_channel_file_drops`: the key of each object whose row went, until
--      the sweep deletes the object.
--   3. A trigger AFTER DELETE on 1 that writes 2.
-- Why:  project-docs/specs/team_chats.md §7.15. A member asks Mira what a
--   photo says, and a name of a file cannot answer that.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE), a
--     default of the bound tenant, and FORCE RLS on the pattern of 780. The
--     generated phase 4 carries each.
--   * A file names its message by `(organization_id, channel_id, message_id)`,
--     ON DELETE CASCADE. So a delete of the message takes the file, by each
--     path: a forgotten sender, the end of `keep_days` and a removed group.
--   * A stored file has exactly one home: `object_key` (the object store) or
--     `content` (a box with no bucket, §7.15.1). Each other state has none.
--   * No code can forget the object of a row that goes. The trigger keeps its
--     key in the same transaction. A delete of the whole org writes no key,
--     because the org row is gone then. The purge door deletes those objects.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables and one new function. No old code reads or writes them.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE OR REPLACE FUNCTION, DROP
--   TRIGGER IF EXISTS, and each RLS block runs only while FORCE is off.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Writer: gateway/team_channels/files.py alone. The trigger writes the drops.
-- Depends on: 693_team_chats.sql and 709_team_chat_insights.sql (the unique
--   index `uq_team_channel_messages_channel_id`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_chats_files_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_staging_minimise_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The files ────────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_files (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    message_id       UUID NOT NULL,
    state            TEXT NOT NULL,
    -- From the bytes, never from the claim of the sender.
    kind             TEXT NULL,
    mime             TEXT NULL,
    -- The name that the source gives. Untrusted text.
    name             TEXT NULL,
    size_bytes       BIGINT NULL,
    sha256           TEXT NULL,
    object_key       TEXT NULL,
    content          BYTEA NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_files_message_key
        UNIQUE (organization_id, channel_id, message_id),
    CONSTRAINT team_channel_files_message
        FOREIGN KEY (organization_id, channel_id, message_id)
        REFERENCES team_channel_messages (organization_id, channel_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_files_state
        CHECK (state IN ('stored', 'too_large', 'org_full', 'failed')),
    CONSTRAINT team_channel_files_kind
        CHECK (kind IN ('image', 'video', 'audio', 'document')),
    CONSTRAINT team_channel_files_text
        CHECK (char_length(name) <= 255 AND char_length(mime) <= 100),
    CONSTRAINT team_channel_files_size
        CHECK (size_bytes BETWEEN 1 AND 16777216),
    CONSTRAINT team_channel_files_sha256
        CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT team_channel_files_object_key
        CHECK (object_key ~ '^[0-9a-f-]{36}/team-chats/[0-9a-f]{32}$'),
    -- num_nonnulls gives a number and never NULL, so this check cannot pass by
    -- an unknown value.
    CONSTRAINT team_channel_files_home
        CHECK (CASE WHEN state = 'stored'
                    THEN num_nonnulls(object_key, content) = 1
                         AND num_nonnulls(kind, mime, size_bytes, sha256) = 4
                    ELSE num_nonnulls(object_key, content, kind, mime, size_bytes, sha256) = 0
               END)
);

-- A photo is compressed already, so Postgres does not try it again.
ALTER TABLE team_channel_files ALTER COLUMN content SET STORAGE EXTERNAL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_files')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_files ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_files FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_files_tenant_isolation ON team_channel_files;
        CREATE POLICY team_channel_files_tenant_isolation ON team_channel_files
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_files IS
    'FILES-1a (task 6748): the file that a person shared in a linked WhatsApp '
    'group, or why there is none. Only gateway/team_channels/files.py writes '
    'it. team_chats.md §7.15.';

COMMIT;

-- ── 2. The objects that must go ─────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_file_drops (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    object_key       TEXT NOT NULL,
    dropped_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (organization_id, object_key)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_file_drops')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_file_drops ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_file_drops FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_file_drops_tenant_isolation ON team_channel_file_drops;
        CREATE POLICY team_channel_file_drops_tenant_isolation ON team_channel_file_drops
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_file_drops IS
    'FILES-1a (task 6748): the key of each object whose row in '
    'team_channel_files went. The sweep deletes the object and then the row '
    'here. A key names no file and no person. team_chats.md §7.15.4.';

CREATE OR REPLACE FUNCTION team_channel_files_keep_key() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    IF OLD.object_key IS NOT NULL
       AND EXISTS (SELECT 1 FROM organization WHERE id = OLD.organization_id) THEN
        INSERT INTO team_channel_file_drops (organization_id, object_key)
        VALUES (OLD.organization_id, OLD.object_key)
        ON CONFLICT DO NOTHING;
    END IF;
    RETURN NULL;
END
$fn$;

DROP TRIGGER IF EXISTS team_channel_files_keep_key ON team_channel_files;
CREATE TRIGGER team_channel_files_keep_key
    AFTER DELETE ON team_channel_files
    FOR EACH ROW EXECUTE FUNCTION team_channel_files_keep_key();

COMMIT;
