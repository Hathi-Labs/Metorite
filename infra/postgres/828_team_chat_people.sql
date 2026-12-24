-- ============================================================================
-- 828_team_chat_people.sql — the people of a linked WhatsApp group
-- Task 5110 (FO-77), FO-71b part 2. Spec: whatsapp_assistant_channel.md §19.3.
--
-- What: `team_chat_member_matches`, one row for each PERSON that an admin
--         matched to a member: the phone, the LID or both. It holds for each
--         group of the org. A number that moved to another person shows another
--         LID, and then the match counts no more.
--       `team_channel_participants` gets the LID beside the phone, and the
--         mark of a guest. A guest is a guest of ONE group. The source `list`
--         is a row that the link service named.
--       `team_chat_wa_links` gets when the gateway last asked for the people,
--         and if the list was whole. Not whole means unknown, and then Mira
--         posts nothing in the group.
-- Why:  Mira answers in a group only while each person there is a member or a
--       guest that an admin approved.
-- Depends on: 647 (the participants), 780 (the links).
--
-- Expand only (R6): each new column is nullable or has a default. No old code
-- reads one. The CHECK of the source gets wider. A second run changes nothing.
-- Tenant-scoped (R5) with FORCE row level security.
-- Writers: team_channels/people.py (the matches), store.py (the
-- participants), wa_link.py (the links).
--
-- The number (R1) was free on 2026-12-24. Check it again at merge. The tests
-- find this file by its name and not by its number.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE team_channel_participants
    ADD COLUMN IF NOT EXISTS wa_lid   TEXT NULL,
    ADD COLUMN IF NOT EXISTS guest_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS guest_by UUID NULL REFERENCES app_user (id) ON DELETE SET NULL;

ALTER TABLE team_channel_participants
    DROP CONSTRAINT IF EXISTS team_channel_participants_source;
ALTER TABLE team_channel_participants
    ADD CONSTRAINT team_channel_participants_source
        CHECK (source IN ('maker', 'event', 'list'));

ALTER TABLE team_channel_participants
    DROP CONSTRAINT IF EXISTS team_channel_participants_wa_lid;
ALTER TABLE team_channel_participants
    ADD CONSTRAINT team_channel_participants_wa_lid
        CHECK (char_length(wa_lid) BETWEEN 1 AND 254);

-- "Which phone does this LID have in another group?" (audience.VERIFIED_SQL).
CREATE INDEX IF NOT EXISTS idx_team_channel_participants_wa_lid
    ON team_channel_participants (organization_id, wa_lid)
    WHERE wa_lid IS NOT NULL AND left_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_team_channel_participants_guest_by
    ON team_channel_participants (guest_by) WHERE guest_by IS NOT NULL;

COMMIT;

BEGIN;

ALTER TABLE team_chat_wa_links
    ADD COLUMN IF NOT EXISTS people_asked_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS people_whole    BOOLEAN NOT NULL DEFAULT FALSE;

COMMIT;

BEGIN;

CREATE TABLE IF NOT EXISTS team_chat_member_matches (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    phone            TEXT NULL,
    lid              TEXT NULL,
    user_id          UUID NOT NULL
                     REFERENCES app_user (id) ON DELETE CASCADE,
    set_by           UUID NULL
                     REFERENCES app_user (id) ON DELETE SET NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT team_chat_member_matches_phone_key UNIQUE (organization_id, phone),
    CONSTRAINT team_chat_member_matches_lid_key   UNIQUE (organization_id, lid),
    CONSTRAINT team_chat_member_matches_person
        CHECK (phone IS NOT NULL OR lid IS NOT NULL),
    CONSTRAINT team_chat_member_matches_phone CHECK (phone ~ '^[0-9]{6,20}$'),
    CONSTRAINT team_chat_member_matches_lid
        CHECK (char_length(lid) BETWEEN 1 AND 254)
);

CREATE INDEX IF NOT EXISTS idx_team_chat_member_matches_user
    ON team_chat_member_matches (user_id);
CREATE INDEX IF NOT EXISTS idx_team_chat_member_matches_set_by
    ON team_chat_member_matches (set_by) WHERE set_by IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('team_chat_member_matches')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE team_chat_member_matches ENABLE ROW LEVEL SECURITY;
        ALTER TABLE team_chat_member_matches FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS team_chat_member_matches_tenant_isolation ON team_chat_member_matches;
        CREATE POLICY team_chat_member_matches_tenant_isolation ON team_chat_member_matches
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE team_chat_member_matches IS
    'FO-77 (task 5110): a person of WhatsApp that an admin matched to a member. '
    'Only gateway/team_channels/people.py writes it. whatsapp_assistant_channel.md §19.3.';

COMMIT;
