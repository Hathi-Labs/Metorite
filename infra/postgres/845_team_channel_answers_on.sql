-- ============================================================================
-- 845_team_channel_answers_on.sql — Mira answers in a linked WhatsApp group
-- Task 6753, FO-71b part 5. Spec: whatsapp_assistant_channel.md §19.3.
--
-- What: `team_channel_policies.answers_on_at`, the time that an admin turned
--       the answers on and confirmed the notice in the group. NULL is off.
-- Why:  A policy row says what Mira may share. It does not say that she may
--       answer. No notice, no answer (front_office_apps.md §2.7 TR7).
-- Depends on: 649 (the policies).
--
-- Expand only (R6): one nullable column with no default. No old code reads it,
-- and each row of today stays off. A second run changes nothing.
-- One writer: gateway/team_channels/policy.py.
-- One reader: gateway/team_channels/answer_settings.py.
--
-- The number (R1) was free on 2026-12-24. Check it again at merge. The tests
-- find this file by its name and not by its number.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE team_channel_policies
    ADD COLUMN IF NOT EXISTS answers_on_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN team_channel_policies.answers_on_at IS
    'FO-71b part 5 (task 6753): when an admin turned the answers of Mira on and '
    'confirmed the notice. NULL is off. A time before the open link of the group is '
    'off too. Read it only through answer_settings.answers_on.';
