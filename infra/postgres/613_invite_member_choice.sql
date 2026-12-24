-- ============================================================================
-- 613_invite_member_choice.sql: the member's choice on a "New invites" item
-- (WS-CAL CE-16f, task 5056)
--
-- calendar_events_reminders.md §8.4 rule 8. The owner chose "Add to calendar,
-- and Dismiss" (answer e06980fa on task 4993).
--
-- A column of its own. `invite_list` stays 'new' for a stranger, because the
-- trust rule of the UID match reads it: an added invite must still never match
-- or hide a real event.
--
-- R6: expand only. The column is nullable, so old code runs with it.
-- Pinned by tests/unit/test_calendar_mail_invites.py.
-- ============================================================================

BEGIN;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS member_choice TEXT NULL;

ALTER TABLE calendar_entries DROP CONSTRAINT IF EXISTS calendar_entries_member_choice;
ALTER TABLE calendar_entries
    ADD CONSTRAINT calendar_entries_member_choice
    CHECK (member_choice IS NULL OR member_choice IN ('added', 'dismissed'));

COMMENT ON COLUMN calendar_entries.member_choice IS
    'What the member chose for an invite of a stranger: added, or dismissed.';

COMMIT;
