-- ============================================================================
-- 906_user_settings_reach_prefs.sql - how Reach may reach one member
-- (WS-59 NDG-6, task 7008)
-- ============================================================================
-- Spec: project-docs/specs/proactive_reach.md §14 and §19.4 · R5 · R6 · R8.
-- R1: booked 2026-12-29. Check the number again at merge (scripts/premerge.sh).
--
-- What: one nullable column, `user_settings.reach_prefs JSONB`. It holds one
--   object. NDG-6 writes the key `paused_until`, a time with an offset. A NULL,
--   and a key that is absent, read as the default of the product.
--
-- Who writes it and who reads it: only `gateway/reach/prefs.py`.
--
-- Expand only (R6): no default, no backfill, no NOT NULL and no rename. Old
--   code names no new object. The CHECK is new with the column, so no stored
--   row can break it. Idempotent.
-- Tenancy (R5): the table carries `organization_id` and FORCE RLS already
--   (239, `generated/04_policies.sql`). A column changes neither.
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, so the file
--   sets `lock_timeout`. The runner tries an idempotent file again.
--
-- Depends on: 51_gtd_settings.sql, 239_user_settings_per_org.sql.
-- Pinned by: tests/unit/test_reach_pause_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS reach_prefs JSONB;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'user_settings_reach_prefs_object'
          AND conrelid = 'user_settings'::regclass
    ) THEN
        ALTER TABLE user_settings
            ADD CONSTRAINT user_settings_reach_prefs_object
            CHECK (reach_prefs IS NULL OR jsonb_typeof(reach_prefs) = 'object');
    END IF;
END $$;
