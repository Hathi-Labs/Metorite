-- 832_team_channel_tag_runs.sql — who took the tag of Mira, and when the run ended
-- (FO-71b part 4, task 6752).
--
-- Spec: project-docs/specs/whatsapp_assistant_channel.md §19.3, FO-71b.
--
-- What: two nullable columns on `team_channel_tags`. `claimed_at` is set once,
--       before the run. A tag that is claimed gets no second run, so a gateway
--       that stops during a run leaves no second answer. `finished_at` ends the
--       turn of the group, so the next tag can go.
--       One nullable column on `whatsapp_member_links` (task 6769): the WhatsApp id
--       that the phone had first after the member verified it. A phone with
--       another id moved to another person, and it names nobody.
-- Writers: team_channels/tags.py and team_channels/people.py.
-- Expand only (R6): old code reads none of them. A second run changes nothing.
-- The number (R1) was free on 2026-12-24. Check it again at merge.
SET lock_timeout = '5s';

BEGIN;
ALTER TABLE team_channel_tags
    ADD COLUMN IF NOT EXISTS claimed_at  TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ NULL;
CREATE INDEX IF NOT EXISTS idx_team_channel_tags_waiting
    ON team_channel_tags (organization_id, created_at) WHERE claimed_at IS NULL;
ALTER TABLE whatsapp_member_links
    ADD COLUMN IF NOT EXISTS wa_lid TEXT NULL;
COMMIT;
