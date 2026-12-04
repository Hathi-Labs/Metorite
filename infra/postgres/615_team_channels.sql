-- ============================================================================
-- 615_team_channels.sql — the team channel record and its participants
-- (CH-TEAM-1a, task 2442).
--
-- What:
--   1. `team_channels`: one team channel of an org. The kind is a WhatsApp
--      group, an email list of members, a Slack channel or a Teams channel.
--      It holds the provider id, a title, the member who made it, its state
--      (`active` or `archived`) and `participants_version`, a counter that
--      each change of the participant list raises. The pause of a channel
--      is computed at read time and is never stored.
--   2. `team_channel_participants`: one person in one channel, by address.
--      The address is a WhatsApp sender id (`wa_id`), a WhatsApp user id, an
--      email address, a Slack user or a Teams user. A row that has left keeps
--      `left_at`. No column holds a member email: the gateway maps each
--      address to a member at read time and copies no link.
-- Why:  WS-47 CH-TEAM-1, half 1a.
--       project-docs/specs/whatsapp_assistant_channel.md §19.3 CH-TEAM-1 and
--       project-docs/specs/front_office_apps.md §2.7 rule 7 (D241.13).
--
-- ── The rules the tables hold ──────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE) and
--     FORCE RLS on the pattern of 612. The generated phases carry both.
--   * One provider id binds one org only. The unique index
--     `uq_team_channels_provider` holds across tenants, because a unique
--     index ignores row level security. That is the point, as in 235.
--     An email channel has no provider id. Each other kind has one.
--   * A participant names its channel by `(organization_id, channel_id)`,
--     so it can name a channel of its own org only. A foreign key check
--     skips RLS, and this key closes that gap (as in 612).
--   * One address is in a channel at most once at a time:
--     `uq_team_channel_participants_live` holds while `left_at` is NULL.
--   * A `wa_id` holds digits only, as `whatsapp_member_links.wa_id` does.
--     An email address is lower case.
--   * The table does not overlap `wa_chats` (migration 102),
--     `whatsapp_member_links` (migration 235) or `chat_session_participant`.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables. No old code reads or writes them.
--   * Each NOT NULL column has a default, or a value that the one writer
--     (`gateway/team_channels/`) always gives.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and
--   the RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_channel_audience.py (R8 and hermetic, finds
--   this file by CONTENT), tests/unit/test_tenant_coverage.py,
--   tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The channels ─────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channels (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id       UUID NOT NULL
                          REFERENCES organization (id) ON DELETE CASCADE
                          DEFAULT current_setting('app.tenant_id', true)::uuid,
    kind                  TEXT NOT NULL,
    -- A WhatsApp group id, a Slack or Teams channel id. NULL for email.
    provider_id           TEXT NULL,
    title                 TEXT NOT NULL,
    created_by            TEXT NOT NULL,
    -- The pause is computed at read time, never stored.
    state                 TEXT NOT NULL DEFAULT 'active',
    -- Each add or remove of a participant raises it, in its transaction.
    participants_version  BIGINT NOT NULL DEFAULT 0,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at           TIMESTAMPTZ NULL,
    CONSTRAINT team_channels_kind
        CHECK (kind IN ('whatsapp_group', 'email', 'slack', 'teams')),
    CONSTRAINT team_channels_provider_id
        CHECK ((kind = 'email') = (provider_id IS NULL)),
    CONSTRAINT team_channels_provider_id_shape
        CHECK (provider_id IS NULL
               OR (provider_id = btrim(provider_id)
                   AND char_length(provider_id) BETWEEN 1 AND 255)),
    CONSTRAINT team_channels_title
        CHECK (char_length(btrim(title)) BETWEEN 1 AND 120),
    CONSTRAINT team_channels_created_by
        CHECK (created_by = lower(created_by) AND char_length(created_by) BETWEEN 3 AND 254),
    CONSTRAINT team_channels_state
        CHECK (state IN ('active', 'archived')),
    CONSTRAINT team_channels_archived_at
        CHECK ((state = 'archived') = (archived_at IS NOT NULL)),
    CONSTRAINT team_channels_participants_version
        CHECK (participants_version >= 0)
);

-- The target of the composite key of a participant.
CREATE UNIQUE INDEX IF NOT EXISTS team_channels_org_id_key
    ON team_channels (organization_id, id);

-- One provider id binds one org only, across tenants.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channels_provider
    ON team_channels (kind, provider_id)
    WHERE provider_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channels')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channels ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channels FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channels_tenant_isolation ON team_channels;
        CREATE POLICY team_channels_tenant_isolation ON team_channels
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channels IS
    'CH-TEAM-1a (task 2442): one team channel of an org. Only '
    'gateway/team_channels/ writes it. The pause is computed, never stored. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;

-- ── 2. The participants ─────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_participants (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    address_kind     TEXT NOT NULL,
    -- Normalised: digits only for `wa_id`, lower case for `email`.
    address          TEXT NOT NULL,
    -- `maker`: the member who made or edited the channel added it.
    -- `event`: a provider event (a join) added it.
    source           TEXT NOT NULL,
    joined_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    left_at          TIMESTAMPTZ NULL,
    added_by         TEXT NULL,
    CONSTRAINT team_channel_participants_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_participants_address_kind
        CHECK (address_kind IN ('wa_id', 'wa_user_id', 'email', 'slack_user', 'teams_user')),
    CONSTRAINT team_channel_participants_address
        CHECK (char_length(address) BETWEEN 1 AND 254 AND address = btrim(address)),
    CONSTRAINT team_channel_participants_wa_id
        CHECK (address_kind <> 'wa_id' OR address ~ '^[0-9]{6,20}$'),
    CONSTRAINT team_channel_participants_email
        CHECK (address_kind <> 'email'
               OR (address = lower(address) AND address ~ '^[^@\s]+@[^@\s]+$')),
    CONSTRAINT team_channel_participants_source
        CHECK (source IN ('maker', 'event')),
    CONSTRAINT team_channel_participants_left_at
        CHECK (left_at IS NULL OR left_at >= joined_at),
    CONSTRAINT team_channel_participants_added_by
        CHECK (added_by IS NULL OR added_by = lower(added_by))
);

-- One address is in a channel at most once at a time.
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_participants_live
    ON team_channel_participants (channel_id, address_kind, address)
    WHERE left_at IS NULL;

-- The composite foreign key, and the reads of one channel.
CREATE INDEX IF NOT EXISTS idx_team_channel_participants_channel
    ON team_channel_participants (organization_id, channel_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_participants')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_participants ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_participants FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_participants_tenant_isolation
            ON team_channel_participants;
        CREATE POLICY team_channel_participants_tenant_isolation ON team_channel_participants
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_participants IS
    'CH-TEAM-1a (task 2442): one person in one team channel, by address. '
    'No member email: the gateway maps each address at read time. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
