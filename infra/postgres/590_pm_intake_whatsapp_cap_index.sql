-- ============================================================================
-- 590_pm_intake_whatsapp_cap_index.sql - the index that serves the daily cap
-- of the WhatsApp hand-over (WS-WB WB-5b, Metorite task 2656)
-- ============================================================================
-- Spec: project-docs/specs/whatsapp_bots.md §14.3 (WB-5b, "The daily cap") ·
--   R1 · R5 · R6 · R7 · R8.
--
-- R1: the number was taken at build time. main held 575, and the open pull
--   requests held 570, 573, 574, 576, 580 and 581. Check the number again at
--   merge (scripts/premerge.sh).
--
-- Why: the consumer of the hand-over (routes/whatsapp/org_handover.py) counts
--   the captures of one org number in 24 hours before each new task. The
--   count reads `pm_intake` by `source = 'whatsapp'`, `source_ref` (the chat
--   id) and `created_at`. No index held those columns, and `pm_intake` keeps
--   each row. The count runs while the consumer holds the chat row, so a slow
--   count holds each message of that thread.
--
-- What: one partial index, `idx_pm_intake_whatsapp_cap`, on
--   `(organization_id, source_ref, created_at)`, for the `whatsapp` wrappers
--   only. Other sources are not in it, so the index stays small.
--
-- Why a plain build is safe here: `pm_intake` holds one row for each capture,
--   so the table is small today. A plain build takes a SHARE lock: reads pass,
--   and intake writes wait until the build ends. CONCURRENTLY cannot run
--   inside the transaction of the test ladder, and a failed concurrent build
--   leaves an INVALID index that IF NOT EXISTS then keeps. A plain build that
--   fails leaves no index, so the next run of the file builds it again.
--   Migration 565 does the same.
--
-- Expand only (R6): an index changes no row and no column, so old code reads
--   and writes as before. No data change and no other DDL.
--   Idempotent: CREATE INDEX IF NOT EXISTS. A second run changes nothing.
--
-- RLS (R5): `pm_intake` keeps its FORCE RLS and its policy. An index adds no
--   table and no policy, so this file adds no `gen_tenant_migration.EXEMPT`
--   row. The count runs in the session that the consumer binds to one org.
--
-- Never wait for the lock: the file sets `lock_timeout` first, as 565 does.
--   scripts/apply_migrations.sh sets the same value in its prelude. On a lock
--   timeout the runner tries the whole file again.
--
-- Depends on: 164_projects_intake.sql (the table and its columns).
-- Pinned by: tests/unit/test_wa_handover_r8.py (the index exists and the
--   daily cap holds), which finds this file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

CREATE INDEX IF NOT EXISTS idx_pm_intake_whatsapp_cap
    ON pm_intake (organization_id, source_ref, created_at)
    WHERE source = 'whatsapp';
