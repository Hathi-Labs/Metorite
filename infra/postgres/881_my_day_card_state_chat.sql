-- ============================================================================
-- 881_my_day_card_state_chat.sql - the link from a My Day item to its chat
-- (WS-59 NDG-3, task 7005, D276)
-- ============================================================================
-- Spec: project-docs/specs/proactive_reach.md §19.1 · R5 · R6 · R8. R1: the
-- number is taken at build time, because open branches hold 870 to 880. Check
-- it again at merge.
--
-- What: one nullable TEXT column, `my_day_card_state.chat_session_id`. It
--   holds the id of the one chat of the item. NULL is an item with no chat,
--   and each row stored before this file.
--
-- Who writes it: only `routes/shell/state.py`, for `POST /shell/feed/open-chat`
--   (`routes/shell/item_chat.py`). The server mints the chat in the same
--   transaction. No request body names a chat.
--
-- The foreign key: `chat_session(id)` with ON DELETE SET NULL, so a delete of
--   the chat clears the link, and the daily sweep can then take the row. The
--   file adds it NOT VALID (the pattern of 345): it checks each new write and
--   reads no old row. Each old row is NULL.
--
-- The index: a delete of a chat looks up the rows that point at it. The index
--   holds only the rows with a link, so it is empty at first.
--
-- Expand only (R6): no default, no backfill, no rename. The old code names
--   each column by name, so it never reads the new one. Idempotent: ADD COLUMN
--   IF NOT EXISTS, a guarded DO block and CREATE INDEX IF NOT EXISTS.
--
-- Tenancy (R5): the table already has `organization_id`, FORCE RLS and its
--   policy (258). A column changes none of them.
--
-- Never wait for the lock: the feed reads this table on each poll. So the file
--   sets `lock_timeout`, as 345 does, and the runner tries it again.
--
-- Depends on: 02_chat_history.sql, 258_my_day_card_state.sql.
-- Pinned by: tests/unit/test_item_chat_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE my_day_card_state ADD COLUMN IF NOT EXISTS chat_session_id TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint c
          JOIN pg_class t ON t.oid = c.conrelid
         WHERE t.relname = 'my_day_card_state'
           AND c.conname = 'my_day_card_state_chat_fk'
    ) THEN
        ALTER TABLE my_day_card_state
          ADD CONSTRAINT my_day_card_state_chat_fk
          FOREIGN KEY (chat_session_id) REFERENCES chat_session (id)
          ON DELETE SET NULL
          NOT VALID;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_my_day_card_state_chat
    ON my_day_card_state (chat_session_id)
    WHERE chat_session_id IS NOT NULL;

COMMENT ON COLUMN my_day_card_state.chat_session_id IS
    'The one chat of this item (NDG-3, D276). Only routes/shell/state.py writes it. NULL: no chat yet.';
