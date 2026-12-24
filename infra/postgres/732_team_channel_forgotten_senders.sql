-- ============================================================================
-- 732_team_channel_forgotten_senders.sql: the people whose messages an admin
-- removed from a team chat (TC-L3, task 6163).
--
-- What:
--   1. `team_channel_forgotten_senders`: one sender of one channel whose
--      messages an admin removed. `ingest_messages` skips each later message
--      of that sender, so a later import does not bring the messages back.
-- Why:  A person in a group can ask that their messages be deleted (right of
--   erasure). project-docs/specs/team_chats.md §3 and §5.1.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS, on the
--     pattern of 693. The generated phase 4 carries it.
--   * A row names its channel by `(organization_id, channel_id)`, so it can
--     name a channel of its own org only. The remove of a group archives
--     the channel, so `store.archive_channel` deletes the rows. An org purge
--     takes them by the key.
--   * A row holds a HASH, never the name or the phone. `sender_hash` is the
--     hex sha256 of `l:` and the label, or of `a:` and the digits of the
--     phone (`gateway/team_channels/ingest.sender_hashes`). So the list holds
--     no personal data that a person can read.
--   * A row names no member. The audit row says who removed the messages.
--     So a member purge needs no change.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, and the RLS block runs only while
--   FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 693_team_chats.sql.
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_team_chats_forget_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_forgotten_senders (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    -- The hex sha256 of `l:` + the label, or of `a:` + the digits of a phone.
    sender_hash      TEXT NOT NULL,
    forgotten_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_forgotten_senders_pkey
        PRIMARY KEY (organization_id, channel_id, sender_hash),
    CONSTRAINT team_channel_forgotten_senders_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_forgotten_senders_hash
        CHECK (sender_hash ~ '^[0-9a-f]{64}$')
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_forgotten_senders')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_forgotten_senders ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_forgotten_senders FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_forgotten_senders_tenant_isolation ON team_channel_forgotten_senders;
        CREATE POLICY team_channel_forgotten_senders_tenant_isolation ON team_channel_forgotten_senders
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_forgotten_senders IS
    'TC-L3 (task 6163): a sender of a team chat whose messages an admin '
    'removed, as a hash. ingest_messages skips each later message of the '
    'sender. Only gateway/team_channels/chat_admin.py writes it. '
    'team_chats.md §3 and §5.1.';

COMMIT;
