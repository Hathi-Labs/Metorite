-- ============================================================================
-- 602_calendar_entry_uid.sql — one event across sources (WS-CAL CE-17).
--
-- What: three nullable columns on `calendar_entries` (`ical_uid`,
--       `recurrence_id`, `mail_message_id`), the kind `invite` and the source
--       `email` in the two CHECKs of migration 331, and one partial index for
--       the match.
-- Why:  spec project-docs/specs/calendar_events_reminders.md §8.4 rule 3
--       (owner, 2026-11-18). The same meeting from a mailed invite (CE-16) and
--       from a synced Google or Outlook calendar (CE-10) must show once. The
--       match compares the iCalendar UID and the RECURRENCE-ID, in the normal
--       form of `acb_common.ical`.
-- Depends on: 331_calendar_entries.sql.
--
-- Expand only (R6): nullable columns with no default, and two CHECKs that only
-- WIDEN. Old code writes only the old values and names no new column. No
-- rename and no data change. The other CHECKs of 331 stay as they are.
-- `mail_message_id` is the id of the mail that carried the invite. It has NO
-- foreign key on purpose: the mail sync deletes and writes mail rows again.
-- Tenancy (R5): no new table. `calendar_entries` has FORCE row level security.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, DROP
-- CONSTRAINT IF EXISTS before each ADD, CREATE INDEX IF NOT EXISTS, one
-- transaction.
-- The number is taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_calendar_uid_match_r8.py, which finds this file by
-- CONTENT, never by number.
-- ============================================================================

BEGIN;

ALTER TABLE calendar_entries
    ADD COLUMN IF NOT EXISTS ical_uid        TEXT NULL,
    ADD COLUMN IF NOT EXISTS recurrence_id   TEXT NULL,
    ADD COLUMN IF NOT EXISTS mail_message_id UUID NULL;

ALTER TABLE calendar_entries DROP CONSTRAINT IF EXISTS calendar_entries_kind;
ALTER TABLE calendar_entries
    ADD CONSTRAINT calendar_entries_kind
    CHECK (kind IN ('event', 'external', 'invite'));

ALTER TABLE calendar_entries DROP CONSTRAINT IF EXISTS calendar_entries_source;
ALTER TABLE calendar_entries
    ADD CONSTRAINT calendar_entries_source
    CHECK (source IN ('metorite', 'google', 'outlook', 'email'));

-- The match: my entries with one UID. Rows with no UID stay out of it.
CREATE INDEX IF NOT EXISTS calendar_entries_ical_uid_idx
    ON calendar_entries (organization_id, owner_email, ical_uid)
    WHERE ical_uid IS NOT NULL;

COMMENT ON COLUMN calendar_entries.ical_uid IS
    'The iCalendar UID, in the normal form of acb_common.ical (CE-17).';
COMMENT ON COLUMN calendar_entries.recurrence_id IS
    'The original start of one instance of a series, YYYYMMDDTHHMMSSZ or YYYYMMDD. NULL for a single event.';
COMMENT ON COLUMN calendar_entries.mail_message_id IS
    'The id of the mail that carried the invite. No foreign key: mail rows are written again.';

COMMIT;
