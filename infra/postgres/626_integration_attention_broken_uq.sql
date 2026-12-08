-- ============================================================================
-- 626_integration_attention_broken_uq.sql — one `broken` row for each org and
-- provider (WS-STU I10a-1, task 3300).
--
-- What: one partial unique index on `integration_attention`. It holds one
--       row of the kind `broken` for each org and provider.
--       gateway/connections/attention.py writes the row with
--       `ON CONFLICT (organization_id, provider) WHERE kind = 'broken'
--       DO NOTHING`, so a second break of one provider writes nothing.
-- Why:  ai_studio.md §8.1 rule 8 and the row ai_studio_rows/I10a.md. A
--       revoked, expired or removed org connection that a live org install
--       names gets one `broken` row. A reconnect deletes it.
-- Depends on: 449_integration_attention.sql (the table, the CHECK that
--             allows `broken`, and FORCE RLS).
--
-- Expand only (R6): one new index. No rename, no drop, and no change of an
-- old object. Idempotent: CREATE UNIQUE INDEX IF NOT EXISTS. No code wrote a
-- `broken` row before this release, so the index finds no duplicate.
-- Tenant-scoped (R5): the index starts with `organization_id`. The table
-- keeps the RLS of 449.
--
-- The number is taken at build time (R1): 619 was booked for this task, and 626 replaced it on 2026-12-05 because main took 619 first.
-- Check it again at merge. Pinned by tests/unit/test_studio_connection_break.py,
-- which finds this file by CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- One `broken` row for each org and provider. The ON CONFLICT of
-- attention.on_break names this index by its columns and its predicate.
CREATE UNIQUE INDEX IF NOT EXISTS integration_attention_broken_uq
    ON integration_attention (organization_id, provider)
    WHERE kind = 'broken';

COMMIT;
