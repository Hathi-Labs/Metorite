-- ============================================================================
-- 841_team_channel_answers.sql: the answers of Mira in a linked WhatsApp group
-- (FO-71b part 3, Metorite task 6751, whatsapp_assistant_channel.md §19.3).
--
-- What: 1. `team_channel_answers`, one row for each answer that Mira posts, or
--          tries to post. The gateway writes the row BEFORE the call:
--          * `message_key`: the WhatsApp id of the message that she answers.
--            One message gets one row, also when the message goes.
--          * `answer_key`: the WhatsApp id of the answer. The gateway chooses
--            it, so a reply to an answer that did arrive is still a tag.
--          * `state`: `sending`, `sent`, `unsure` or `refused`. `refused` means
--            that nothing was posted. `unsure` may be posted, and nothing sends
--            it again.
--          The row holds no text and no name of a person.
--       2. `team_channels.answers_paused_at` and
--          `team_chat_wa_devices.answers_paused_at`: the pause of one group and
--          the pause of the org. NULL means not paused.
-- Why:  a second try must not post twice, and the caps count these rows. So a
--       row stays when its message goes: a delete resets no cap.
-- Depends on: 647 (the channels), 709 (the unique index of the foreign key),
--       780 (the device).
--
-- Expand only (R6): one new table, and two columns that are NULL in each old
-- row. A second run changes nothing. Tenant-scoped (R5) with FORCE row level
-- security. Writer of the table: gateway/team_channels/answers.py only.
--
-- The number (R1) was free on 2026-12-24. Check it again at merge. The tests
-- find this file by its name and not by its number.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE team_channels
    ADD COLUMN IF NOT EXISTS answers_paused_at TIMESTAMPTZ NULL;
ALTER TABLE team_chat_wa_devices
    ADD COLUMN IF NOT EXISTS answers_paused_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN team_channels.answers_paused_at IS
    'FO-71b: since when an admin paused the answers of Mira in this group.';
COMMENT ON COLUMN team_chat_wa_devices.answers_paused_at IS
    'FO-71b: since when an admin paused the answers of Mira in each group.';

CREATE TABLE IF NOT EXISTS team_channel_answers (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    channel_id       UUID NOT NULL,
    message_id       UUID NULL,
    message_key      TEXT NOT NULL,
    answer_key       TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'sending',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    finished_at      TIMESTAMPTZ NULL,
    CONSTRAINT team_channel_answers_channel
        FOREIGN KEY (organization_id, channel_id)
        REFERENCES team_channels (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT team_channel_answers_message
        FOREIGN KEY (organization_id, channel_id, message_id)
        REFERENCES team_channel_messages (organization_id, channel_id, id)
        ON DELETE SET NULL (message_id),
    CONSTRAINT team_channel_answers_message_key
        CHECK (char_length(message_key) BETWEEN 1 AND 255),
    CONSTRAINT team_channel_answers_answer_key
        CHECK (answer_key ~ '^3EB0[0-9A-F]{18}$'),
    CONSTRAINT team_channel_answers_state
        CHECK (state IN ('sending', 'sent', 'unsure', 'refused'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_answers_message
    ON team_channel_answers (organization_id, channel_id, message_key);
CREATE UNIQUE INDEX IF NOT EXISTS uq_team_channel_answers_answer
    ON team_channel_answers (organization_id, channel_id, answer_key);
-- The caps of the org and the sweep read by time. The foreign key reads by id.
CREATE INDEX IF NOT EXISTS idx_team_channel_answers_time
    ON team_channel_answers (organization_id, created_at);
CREATE INDEX IF NOT EXISTS idx_team_channel_answers_message_id
    ON team_channel_answers (organization_id, channel_id, message_id)
    WHERE message_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_channel_answers')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_channel_answers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_channel_answers FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_channel_answers_tenant_isolation ON team_channel_answers;
        CREATE POLICY team_channel_answers_tenant_isolation ON team_channel_answers
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_channel_answers IS
    'FO-71b part 3 (task 6751): one answer of Mira in a linked WhatsApp group. '
    'It holds no text. Only gateway/team_channels/answers.py writes it. '
    'whatsapp_assistant_channel.md §19.3.';

COMMIT;
