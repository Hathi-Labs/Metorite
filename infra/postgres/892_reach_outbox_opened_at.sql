-- 892_reach_outbox_opened_at.sql
--
-- WS-59 WN-9, task 7160 (`proactive_reach.md` section 13.5).
--
-- `reach_outbox.opened_at`: when the member first opened a link of this
-- message. Null says that nobody opened one. The operator report counts it.
--
-- Expand only (R6): one nullable column, so old code reads and writes the table
-- as before. The table holds FORCE RLS already, and a new column needs no
-- policy (R5). Safe to run again. Check the number again at merge (R1).

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE reach_outbox ADD COLUMN IF NOT EXISTS opened_at TIMESTAMPTZ;

COMMENT ON COLUMN reach_outbox.opened_at IS
    'WN-9: when the member first opened a link of this message, or null. '
    'Only gateway/reach/outbox.py writes it.';

COMMIT;
