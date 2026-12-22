-- ============================================================================
-- 798_team_channel_voice_state.sql — the state of a voice note of a group
-- (Team chats TC-8b, task 6464).
--
-- What: `team_channel_messages.voice_state`, nullable, with no default. NULL
--   means that nobody tried to read the note, and each row of today is NULL.
-- Why:  project-docs/specs/team_chats.md §7.11 item 4. A voice note costs AI
--   credits. The state claims the row before the paid call, so a second try
--   never pays again.
--
-- The values:
--   * `working`     the call runs, or the process died in it. No later try.
--   * `done`        the words are in `body`.
--   * `empty`       the speech service found no words.
--   * `no_credits`  the org had no AI credits.
--   * `too_long`    the note is over 10 minutes or 16 MB.
--   * `failed`      the note could not be read.
--
-- Expand only (R6): one nullable column with no default, so no row is written
--   again. Old code never names the column. The check names a voice row only
--   for a state, and each row is NULL, so it holds. ADD COLUMN with a CHECK
--   scans the table once under its lock, and the table is small. The file
--   sets lock_timeout first, and the runner tries it again on a time-out.
-- Idempotent: ADD COLUMN IF NOT EXISTS carries its own CHECK.
-- Grants: none. A new column takes the grants of its table.
-- Writer: gateway/team_channels/ingest.py alone.
-- Depends on: 693 (`team_channel_messages`).
-- The number was booked at build time (R1). Check it again at merge.
-- Fence: tests/unit/test_team_chats_voice_r8.py (R8).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE team_channel_messages
    ADD COLUMN IF NOT EXISTS voice_state TEXT NULL
    CONSTRAINT team_channel_messages_voice_state
        CHECK (voice_state IN ('working', 'done', 'empty', 'no_credits', 'too_long', 'failed'));

COMMENT ON COLUMN team_channel_messages.voice_state IS
    'TC-8b (task 6464): what became of the audio of a voice note. NULL means '
    'that nobody tried. team_chats.md §7.11 item 4.';

COMMIT;
