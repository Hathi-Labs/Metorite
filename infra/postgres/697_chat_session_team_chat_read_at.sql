-- ============================================================================
-- 697_chat_session_team_chat_read_at.sql - the chat that read a team chat
-- (WS-WA TC-3a, task 6044)
-- ============================================================================
-- Spec: project-docs/specs/team_chats.md §6.1 and §7.3, D-TCH-8 and D271.
-- R1: the number was booked in the ledger on 2026-12-11. Check it again at
-- merge.
--
-- What: one nullable column, `chat_session.team_chat_read_at`. It holds the
--   time when the chat first read a message of a team chat. NULL is a chat that
--   read none, and each chat stored before this file.
--
-- Why a column, and not the mark in Redis: the mark in Redis also says that a
--   chat read MAIL, and a chat that read mail may be shared. Redis can lose a
--   mark (it has no append-only file, and a mark ends after 400 days). And the
--   share is a Postgres transaction, so only a row lock can put the mark and
--   the share in one order.
--
-- Who writes it: only `gateway/team_chat_mark.py`. `mark_chat` writes it, and
--   `acb_skills.egress.mark_team_chat_read` calls that before a tool gives a
--   row. `keep_mark` writes it again on a deleted chat that comes back.
--   Nothing clears it. A delete of the chat deletes it.
--
-- Who reads it: `team_chat_mark.refuse_share` (the share of a chat),
--   `team_chat_mark.chat_state` (each hold, through `egress.team_chat_state`),
--   `acb_skills/history_tools.py` and `gateway/chat_search.py`.
--
-- Expand only (R6): no default, no backfill, no rename. The old code names
--   each column by name, so it never reads the new column. Idempotent.
--
-- Tenancy (R5): `chat_session` already has the tenant `organization_id` and
--   FORCE RLS with its policy. The column changes neither, and this file adds
--   no table.
--
-- Never wait for the lock: `ALTER TABLE` takes ACCESS EXCLUSIVE on
--   `chat_session`, and each chat read and write needs that table. So the file
--   sets `lock_timeout` itself, as 345 does. On a lock timeout the runner tries
--   the whole file again.
--
-- Depends on: 02_chat_history.sql (the table).
-- Pinned by: tests/unit/test_team_chats_guards_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE chat_session ADD COLUMN IF NOT EXISTS team_chat_read_at TIMESTAMPTZ;

COMMENT ON COLUMN chat_session.team_chat_read_at IS
    'When this chat first read a message of a team chat (TC-3a, D-TCH-8). Set: the chat is never shared, and no memory save takes it. NULL: it read none.';
