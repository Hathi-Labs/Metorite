-- ============================================================================
-- 689_team_chats.sql: the messages of a team chat, who reads them, and the
-- files that they came from (TC-2a, task 6036).
--
-- What:
--   1. `team_channels.keep_days`: how long the org keeps the messages of one
--      channel. NULL means "until I remove the group". Each row of 647 that
--      exists already reads NULL.
--   2. `team_channel_messages`: one message of one channel.
--   3. `team_channel_readers`: one person whom an admin named for one channel.
--   4. `team_channel_imports`: one file that a person imported.
-- Why:  D271. project-docs/specs/team_chats.md §3 and §7.1.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 647. The generated phase 4 carries each.
--   * Each row names its channel by `(organization_id, channel_id)`, so it
--     can name a channel of its own org only. A foreign key check skips RLS,
--     and this key closes that gap (as in 647). The target is the unique
--     index `team_channels_org_id_key` of 647.
--   * One message key is in a channel once for each source. The unique index
--     holds the org first, so two orgs can hold the same key.
--   * A reader is a PERSON, never a group (D-TCH-3). `user_id` goes with the
--     member row, because a purge deletes that row. A foreign key to
--     `app_user` does not name the org, so the one read of
--     `gateway/team_channels/chat_read.py` joins the member in the bound org.
--   * A message holds no member address and no link to a member. The member
--     is found at read time.
--   * `seq` is the order in which the messages came in. An Android export has
--     no seconds, `id` is random, and `created_at` is one value for a whole
--     import. So only `seq` keeps the order inside one minute, and each read
--     orders by `sent_at DESC, seq DESC`. An identity column needs no grant
--     on its sequence, as `pm_agent_runs.seq` (267).
--   * The index `idx_team_channel_messages_newest` gives that order for one
--     channel, with no sort. `uuid` and `timestamptz` compare with a leakproof
--     function, so the app role gets it under FORCE RLS
--     (docs/rls_and_indexes.md).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Three new tables and one nullable column. No old code reads or writes
--     them.
--   * Each NOT NULL column has a default, or a value that the one writer
--     (`gateway/team_channels/`) always gives.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE TABLE IF NOT EXISTS, CREATE
--   INDEX IF NOT EXISTS, and the RLS block only while FORCE is off. A second
--   run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 647_team_channels.sql (`team_channels`) and 09_app_user.sql.
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_chats_r8.py (R8 and hermetic, finds this file
--   by CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_admin_member_purge.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The period of a channel ──────────────────────────────────────────────

BEGIN;

ALTER TABLE team_channels
    ADD COLUMN IF NOT EXISTS keep_days INTEGER NULL
    CONSTRAINT team_channels_keep_days
        CHECK (keep_days IS NULL OR keep_days BETWEEN 1 AND 3650);

COMMENT ON COLUMN team_channels.keep_days IS
    'TC-2a (task 6036): how many days the org keeps the messages of the '
    'channel. NULL means until a person removes the group. team_chats.md §3.';

COMMIT;

-- ── 2. The messages ─────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_messages (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    -- `export`: a file that a person exported. `trial`: the live trial SIM.
    source           TEXT NOT NULL,
    -- The key of the parser, or the message id of the provider.
    source_key       TEXT NOT NULL,
    sent_at          TIMESTAMPTZ NOT NULL,
    kind             TEXT NOT NULL,
    -- The name that the source shows. It is no member address.
    sender_label     TEXT NULL,
    -- The digits of the phone, when the source gives them.
    sender_address   TEXT NULL,
    -- The id of the sender at the provider. The live source gives it.
    sender_id        TEXT NULL,
    body             TEXT NOT NULL DEFAULT '',
    -- The name only. This store keeps no file.
    media_name       TEXT NULL,
    edited           BOOLEAN NOT NULL DEFAULT false,
    from_bot         BOOLEAN NOT NULL DEFAULT false,
    reply_to_key     TEXT NULL,
    -- The import that brought the row. It has no key, because the row of the
    -- import is written after its messages.
    import_id        UUID NULL,
    -- The order in which the messages came in. A source gives them in order.
    seq              BIGINT GENERATED ALWAYS AS IDENTITY,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_messages_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_messages_source
        CHECK (source IN ('export', 'trial')),
    CONSTRAINT team_channel_messages_source_key
        CHECK (char_length(source_key) BETWEEN 1 AND 255),
    CONSTRAINT team_channel_messages_kind
        CHECK (kind IN ('text', 'media', 'voice', 'system', 'deleted')),
    CONSTRAINT team_channel_messages_sender_label
        CHECK (char_length(sender_label) <= 200),
    CONSTRAINT team_channel_messages_sender_address
        CHECK (sender_address ~ '^[0-9]{1,20}$'),
    CONSTRAINT team_channel_messages_sender_id
        CHECK (char_length(sender_id) BETWEEN 1 AND 255),
    CONSTRAINT team_channel_messages_body
        CHECK (char_length(body) <= 65536),
    CONSTRAINT team_channel_messages_media_name
        CHECK (char_length(media_name) <= 255),
    CONSTRAINT team_channel_messages_reply_to_key
        CHECK (char_length(reply_to_key) BETWEEN 1 AND 255)
);

-- One message key is in a channel once for each source, in each org.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_messages_source_key
    ON team_channel_messages (organization_id, channel_id, source, source_key);

-- The newest messages of one channel, in order (D-TCH-7).
CREATE INDEX IF NOT EXISTS idx_team_channel_messages_newest
    ON team_channel_messages (organization_id, channel_id, sent_at DESC, seq DESC);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_messages')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_messages ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_messages FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_messages_tenant_isolation ON team_channel_messages;
        CREATE POLICY team_channel_messages_tenant_isolation ON team_channel_messages
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_messages IS
    'TC-2a (task 6036): one message of one team chat. Only '
    'gateway/team_channels/ingest.py adds a row. Only a named reader reads '
    'one (chat_read.py). team_chats.md §3.';

COMMENT ON COLUMN team_channel_messages.sender_id IS
    'TC-2a (task 6036): the id of the sender at the provider, such as a '
    'WhatsApp LID or a Slack user id. A LID is never a phone, so its digits '
    'never go to sender_address and they match no member.';

COMMENT ON COLUMN team_channel_messages.seq IS
    'TC-2a (task 6036): the order in which the messages came in. It orders '
    'the messages of one minute. Each read uses sent_at DESC, seq DESC.';

COMMIT;

-- ── 3. The readers ──────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_readers (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    added_by         TEXT NOT NULL,
    added_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_readers_pkey
        PRIMARY KEY (organization_id, channel_id, user_id),
    CONSTRAINT team_channel_readers_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_readers_added_by
        CHECK (added_by = lower(added_by) AND char_length(added_by) BETWEEN 3 AND 254)
);

-- The reads of one member, and the cascade of a member row.
CREATE INDEX IF NOT EXISTS idx_team_channel_readers_user
    ON team_channel_readers (user_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_readers')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_readers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_readers FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_readers_tenant_isolation ON team_channel_readers;
        CREATE POLICY team_channel_readers_tenant_isolation ON team_channel_readers
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_readers IS
    'TC-2a (task 6036): one person whom an admin named for one team chat. '
    'A person, never a group. Only a row here opens the history (D-TCH-3). '
    'team_chats.md §3 and §4.';

COMMIT;

-- ── 4. The imports ──────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_imports (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    -- The member who gave the file. A purge of the member clears it.
    imported_by      TEXT NULL,
    -- The time zone that the import read the file in.
    tz               TEXT NOT NULL,
    -- read = added + skipped + too_old.
    read             INTEGER NOT NULL DEFAULT 0,
    added            INTEGER NOT NULL DEFAULT 0,
    skipped          INTEGER NOT NULL DEFAULT 0,
    too_old          INTEGER NOT NULL DEFAULT 0,
    -- The first and the last message of the file that the store holds.
    first_sent_at    TIMESTAMPTZ NULL,
    last_sent_at     TIMESTAMPTZ NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_imports_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_imports_imported_by
        CHECK (imported_by IS NULL
               OR (imported_by = lower(imported_by)
                   AND char_length(imported_by) BETWEEN 3 AND 254)),
    CONSTRAINT team_channel_imports_tz
        CHECK (char_length(tz) BETWEEN 1 AND 64),
    CONSTRAINT team_channel_imports_counts
        CHECK (read >= 0 AND added >= 0 AND skipped >= 0 AND too_old >= 0)
);

-- The composite foreign key, and the newest import of one channel.
CREATE INDEX IF NOT EXISTS idx_team_channel_imports_channel
    ON team_channel_imports (organization_id, channel_id, created_at DESC);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_imports')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_imports ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_imports FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_imports_tenant_isolation ON team_channel_imports;
        CREATE POLICY team_channel_imports_tenant_isolation ON team_channel_imports
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_imports IS
    'TC-2a (task 6036): one file that a person imported into a team chat, '
    'with its counts. team_chats.md §3.';

COMMIT;
