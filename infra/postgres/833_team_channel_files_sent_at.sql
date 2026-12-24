-- ============================================================================
-- 833_team_channel_files_sent_at.sql: the time of the message on its file, and
-- the index of the list of files (FILES-2, task 6748).
--
-- Why:  project-docs/specs/team_chats.md §7.15.6 item 3. A list of the files of
--   one group shows the newest message first. `created_at` is the time of the
--   store, and a late file comes in long after its message. With no copy of the
--   time here, each page would join and sort every file of the group.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One nullable column with no default, so no row is written again.
--   * The code before this file writes no `sent_at`. Its row then stands first
--     in the list, and a page that ends on it is the last page. The flag
--     TEAM_CHATS_FILES_ORGS is off, so there is no row. It flips only when the
--     code of this file runs (§10 of the spec).
--   * No UPDATE of `team_channel_messages` changes `sent_at`, so the copy stays
--     true.
--
-- The index is not CONCURRENTLY: the table has no row on any box yet.
-- Idempotent: IF NOT EXISTS on both.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 825_team_channel_files.sql.
-- The number was taken at build time (R1). Check it again at merge.
-- Fence: tests/unit/test_team_chats_files_read_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE team_channel_files ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ NULL;

CREATE INDEX IF NOT EXISTS ix_team_channel_files_sent_at
    ON team_channel_files (organization_id, channel_id, sent_at DESC, id DESC);
