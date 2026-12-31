-- ============================================================================
-- 911_reach_outbox_reply_words.sql — LATER and FEWER as a reply to a nudge.
--
-- What: `reach_outbox` gains four nullable columns.
--       * `cards`: the items that the message names, as
--         [{"id": signal id, "kind": card kind, "fp": state fingerprint}].
--         No title and no text. LATER needs them to move the cards.
--       * `remind_at`: when Reach may send the message one more time.
--       * `feedback`, `feedback_at`: the member's answer about the message.
-- Why:  WN-4 part B, task 7155, `project-docs/specs/proactive_reach.md` §20.9.
-- Depends on: 266_reach_outbox.sql.
--
-- Expand only (R6): nullable, no default, no backfill. A row of before reads as
-- "no items", so a LATER on it moves nothing. Old code names no new column.
-- Idempotent per infra/postgres/README.md: a second run changes nothing.
-- Check the number again at merge (R1).
-- Fence: tests/unit/test_reach_reply_words_r8.py.
-- ============================================================================

-- The runner tries an idempotent file again, so a busy table never holds Reach.
SET lock_timeout = '5s';

BEGIN;

ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS cards JSONB;
ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS remind_at TIMESTAMPTZ;
ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS feedback TEXT;
ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS feedback_at TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'reach_outbox_feedback_known'
                      AND conrelid = 'reach_outbox'::regclass) THEN
        ALTER TABLE reach_outbox ADD CONSTRAINT reach_outbox_feedback_known
            CHECK (feedback IS NULL OR feedback IN ('useful', 'not_here', 'muted')) NOT VALID;
    END IF;
END $$;

COMMIT;
