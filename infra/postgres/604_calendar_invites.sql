-- ============================================================================
-- 604_calendar_invites.sql — a mailed invite as an entry (WS-CAL CE-16a).
--
-- What: seven nullable columns on `calendar_entries`, one CHECK for the new list
--       column, and one partial unique index over the invites.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.4 rules 1, 2,
--       4 and 8 (owner, 2026-11-18). A later invite changes the entry by
--       SEQUENCE. A cancel strikes it for 24 hours. A stranger's invite stays
--       off the grid. A synced copy takes the place of an invite only when both
--       name the same organizer.
-- Depends on: 331_calendar_entries.sql and the CE-17 migration (ical_uid).
--
-- Expand only (R6): nullable columns with no default. The new CHECK reads the
-- new column only, which old code never writes. No rename and no data change.
-- `mail_account_id` is the mailbox that carried the invite. It has NO foreign
-- key, as `mail_message_id`: the mail tables have their own life.
-- Tenancy (R5): no new table. `calendar_entries` has FORCE row level security.
-- Idempotent per infra/postgres/README.md, one transaction.
-- The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_mail_invites.py, which finds this file by
-- CONTENT, never by number.
-- ============================================================================

BEGIN;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS organizer_email  TEXT NULL,
    ADD COLUMN IF NOT EXISTS invite_sender    TEXT NULL,
    ADD COLUMN IF NOT EXISTS ical_sequence    INTEGER NULL,
    ADD COLUMN IF NOT EXISTS ical_dtstamp     TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS invite_list      TEXT NULL,
    ADD COLUMN IF NOT EXISTS cancelled_at     TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS mail_account_id  UUID NULL;

ALTER TABLE calendar_entries DROP CONSTRAINT IF EXISTS calendar_entries_invite_list;
ALTER TABLE calendar_entries
    ADD CONSTRAINT calendar_entries_invite_list
    CHECK (invite_list IS NULL OR invite_list IN ('grid', 'new'));

-- One entry for one invite of a member: one UID, one instance of it and one
-- sender. A second sender with the same UID makes its own entry, so it never
-- blocks the first.
CREATE UNIQUE INDEX IF NOT EXISTS calendar_entries_invite_uq
    ON calendar_entries (organization_id, owner_email, ical_uid,
                         (COALESCE(recurrence_id, '')), invite_sender)
    WHERE kind = 'invite' AND ical_uid IS NOT NULL;

COMMENT ON COLUMN calendar_entries.organizer_email IS
    'The organizer of the event, lower case, from the invite or the provider (CE-16a).';
COMMENT ON COLUMN calendar_entries.invite_sender IS
    'The address that mailed the invite. It alone changes the entry.';
COMMENT ON COLUMN calendar_entries.ical_sequence IS
    'The SEQUENCE of the mailed invite. A higher one changes the entry.';
COMMENT ON COLUMN calendar_entries.ical_dtstamp IS
    'The DTSTAMP of the mailed invite. It orders two invites of one SEQUENCE.';
COMMENT ON COLUMN calendar_entries.invite_list IS
    'Where a mailed invite shows: grid, or new for a sender who is a stranger.';
COMMENT ON COLUMN calendar_entries.cancelled_at IS
    'When a mailed invite was cancelled. The grid shows it struck for 24 hours.';
COMMENT ON COLUMN calendar_entries.mail_account_id IS
    'The mailbox that carried the invite. No foreign key.';

COMMIT;
