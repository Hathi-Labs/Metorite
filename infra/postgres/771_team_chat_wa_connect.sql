-- ============================================================================
-- 771_team_chat_wa_connect.sql: Connect WhatsApp from the app, for each org
-- (TC-WA-1, task 4485, D272).
--
-- What:
--   1. `team_chat_wa_devices`: the one linked WhatsApp device of an org. It
--      holds the state, the name of the number, the device JID, the time of
--      the last message and who started the pairing.
--   2. `team_chat_wa_links`: one group that an admin linked to a channel,
--      with the time at which the admin confirmed the notice.
--   3. `team_channel_gaps`: one hole in the record of one channel. The live
--      source says that messages may be missing there.
-- Why:  D272. project-docs/specs/team_chats.md §7.10 and §7.12.
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE), a
--     default of the bound tenant, and FORCE RLS on the pattern of 693. The
--     generated phase 4 carries each.
--   * One device for each org: a unique key on `organization_id`.
--   * A link and a gap name their channel by `(organization_id, channel_id)`,
--     so each can name a channel of its own org only.
--   * One group JID has one open link in an org. Two orgs can link the same
--     group JID, because the unique index holds the org first.
--   * `started_by` and `linked_by` name a member row, ON DELETE SET NULL. A
--     member purge clears them first (`team_channels/wa_link.forget_member`).
--   * A gap is written once: the unique index makes a repeat of the same gap
--     change nothing.
--   * No table holds a message text, a QR code or a phone of a person.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Three new tables. No old code reads or writes them.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and each
--   RLS block runs only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 647_team_channels.sql, 693_team_chats.sql and 09_app_user.sql.
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_wa_connect_r8.py and
--   tests/unit/test_wa_trial_ingest_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_staging_minimise_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The device of an org ─────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_chat_wa_devices (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    state            TEXT NOT NULL DEFAULT 'pairing',
    -- The name of the number, as WhatsApp gives it. Untrusted text.
    display_name     TEXT NOT NULL DEFAULT '',
    -- The JID of the linked device. NULL until the service sends `paired`.
    device_jid       TEXT NULL,
    started_by       UUID NULL
                     REFERENCES app_user (id) ON DELETE SET NULL,
    last_message_at  TIMESTAMPTZ NULL,
    state_changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_chat_wa_devices_org_key UNIQUE (organization_id),
    CONSTRAINT team_chat_wa_devices_state
        CHECK (state IN ('pairing', 'connected', 'disconnected', 'logged_out', 'banned')),
    CONSTRAINT team_chat_wa_devices_display_name
        CHECK (char_length(display_name) <= 100),
    CONSTRAINT team_chat_wa_devices_device_jid
        CHECK (char_length(device_jid) BETWEEN 1 AND 255)
);

CREATE INDEX IF NOT EXISTS idx_team_chat_wa_devices_started_by
    ON team_chat_wa_devices (started_by) WHERE started_by IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_chat_wa_devices')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_chat_wa_devices ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_chat_wa_devices FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_chat_wa_devices_tenant_isolation ON team_chat_wa_devices;
        CREATE POLICY team_chat_wa_devices_tenant_isolation ON team_chat_wa_devices
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_chat_wa_devices IS
    'TC-WA-1 (task 4485, D272): the one linked WhatsApp device of an org. '
    'Only gateway/team_channels/wa_link.py writes it. team_chats.md §7.12.1.';

COMMIT;

-- ── 2. The link of a group ──────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_chat_wa_links (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id     UUID NOT NULL
                        REFERENCES organization (id) ON DELETE CASCADE
                        DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id          UUID NOT NULL,
    group_jid           TEXT NOT NULL,
    linked_by           UUID NULL
                        REFERENCES app_user (id) ON DELETE SET NULL,
    notice_confirmed_at TIMESTAMPTZ NOT NULL,
    linked_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    unlinked_at         TIMESTAMPTZ NULL,
    CONSTRAINT team_chat_wa_links_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_chat_wa_links_group_jid
        CHECK (group_jid ~ '^[^@[:space:]]+@g\.us$' AND char_length(group_jid) <= 255)
);

-- One group JID has one open link in an org.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_chat_wa_links_open
    ON team_chat_wa_links (organization_id, group_jid)
    WHERE unlinked_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_team_chat_wa_links_channel
    ON team_chat_wa_links (organization_id, channel_id);

CREATE INDEX IF NOT EXISTS idx_team_chat_wa_links_linked_by
    ON team_chat_wa_links (linked_by) WHERE linked_by IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_chat_wa_links')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_chat_wa_links ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_chat_wa_links FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_chat_wa_links_tenant_isolation ON team_chat_wa_links;
        CREATE POLICY team_chat_wa_links_tenant_isolation ON team_chat_wa_links
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_chat_wa_links IS
    'TC-WA-1 (task 4485, D272): one WhatsApp group that an admin linked to a '
    'team chat. Only gateway/team_channels/wa_link.py writes it. '
    'team_chats.md §7.12.1.';

COMMIT;

-- ── 3. The holes in the record ──────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_gaps (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    reason           TEXT NOT NULL,
    from_at          TIMESTAMPTZ NOT NULL,
    to_at            TIMESTAMPTZ NOT NULL,
    -- The id of the message that did not decrypt. Empty for `offline`.
    message_key      TEXT NOT NULL DEFAULT '',
    closed_at        TIMESTAMPTZ NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_gaps_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_gaps_reason
        CHECK (reason IN ('offline', 'undecryptable')),
    CONSTRAINT team_channel_gaps_message_key
        CHECK (char_length(message_key) <= 200
               AND (reason = 'offline') = (message_key = ''))
);

-- A repeat of the same gap changes nothing.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_gaps_once
    ON team_channel_gaps (organization_id, channel_id, reason, from_at, to_at, message_key);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_gaps')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_gaps ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_gaps FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_gaps_tenant_isolation ON team_channel_gaps;
        CREATE POLICY team_channel_gaps_tenant_isolation ON team_channel_gaps
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_gaps IS
    'TC-WA-1 (task 4485, D272): a hole in the record of one team chat. Only '
    'gateway/team_channels/ingest.py writes it. team_chats.md §7.10 item 12.';

COMMIT;
