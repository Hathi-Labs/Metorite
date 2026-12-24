-- ============================================================================
-- 834_team_channel_tags.sql: the tags of Mira in a linked WhatsApp group
-- (FO-71b part 1, Metorite task 6168, whatsapp_assistant_channel.md §19.3).
--
-- What: `team_channel_tags`, one row for each message that tags Mira:
--       * `message_id`: the message. The row goes with it.
--       * `how`: `mention` when WhatsApp named the linked device, or `reply`
--         when the message answers a message of Mira.
-- Why:  the door stores a message in a request that the link service waits
--       for, so no model runs there. A worker reads this table later (part 4).
--       "One answer for one tag" does not live here: this row goes with its
--       message. Part 3 keeps the answers in a table of its own.
-- Depends on: 693 (the messages), 709 (the unique index of the foreign key).
--
-- Expand only (R6): one new table, and no old code names it. A second run
-- changes nothing. Tenant-scoped (R5) with FORCE row level security.
-- Writer: gateway/team_channels/tags.py only.
--
-- The number (R1) was free on 2026-12-24. Check it again at merge. The tests
-- find this file by its name and not by its number.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS team_channel_tags (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    message_id       UUID NOT NULL,
    how              TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_channel_tags_message
        FOREIGN KEY (organization_id, channel_id, message_id)
        REFERENCES team_channel_messages (organization_id, channel_id, id)
        ON DELETE CASCADE,
    CONSTRAINT team_channel_tags_how CHECK (how IN ('mention', 'reply'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_tags_message
    ON team_channel_tags (organization_id, channel_id, message_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_tags')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_tags ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_tags FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_tags_tenant_isolation ON team_channel_tags;
        CREATE POLICY team_channel_tags_tenant_isolation ON team_channel_tags
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_tags IS
    'FO-71b (task 6168): one message of a linked WhatsApp group that tags '
    'Mira. Only gateway/team_channels/tags.py writes it. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
