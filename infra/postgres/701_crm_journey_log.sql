-- ============================================================================
-- 701_crm_journey_log.sql — the journey log of the CRM (CRX rung 4a, H1,
-- task 6058, epic 2732).
--
-- What:
--   1. Six new columns on `crm_status_changes` (144). `event` is `move` (the
--      record left one stage for another) or `entered` (the record came into
--      being, in its first stage). `pipeline_id`, `from_status_id` and
--      `to_status_id` name the pipeline and the stages by id. `to_kind` is the
--      type of the target stage at the time of the row.
--   2. `origin` says who wrote the row: `live`, `backfill_current` or
--      `zoho_history`. The gateway holds that list
--      (`routes/crm/pipeline.py`), so the column has no CHECK.
--   3. The CHECK `crm_status_changes_event` on `event`.
--   4. `crm_status_changes_one_entry`: a record has one `entered` row at most.
--   5. `idx_crm_status_changes_journey`: the read of one pipeline by date.
-- Why:  the log holds stage NAMES, so a rename cuts the history in two, and no
--       row says when a record came in. "Where do leads drop off?" needs both.
--       Spec project-docs/specs/crm_complete.md §7, "4a. H1, the journey log".
-- Depends on: 144_crm.sql (`crm_status_changes`), 241_crm_tenancy.sql (its
--             `organization_id` and its FORCE RLS policy).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The deploy applies this file before it restarts the services. So the
--     old gateway inserts with the old seven columns: `event` takes `move`,
--     and each other new column stays NULL. Nothing breaks.
--   * `event` has a constant default, so Postgres rewrites no row. The other
--     five columns are nullable with no default.
--   * No foreign key, on purpose. A deleted stage or pipeline keeps the
--     history of the records that passed through it.
--   * It renames nothing, drops nothing and backfills nothing. H1b, the
--     backfill of the records that exist, is a job and an owner act.
--   * The writers of the new values are dark behind `CRM_JOURNEY_LOG_ORGS`.
--
-- ── The locks ──────────────────────────────────────────────────────────────
--
-- Each move of a lead or a deal writes to this table, for every company. So
-- the file holds the ACCESS EXCLUSIVE lock for the column changes only, and
-- the CHECK goes in NOT VALID there, with no scan. After that COMMIT, the
-- VALIDATE takes SHARE UPDATE EXCLUSIVE, which lets each read and write go on.
-- The two index builds take SHARE: a read goes on, and a write waits for the
-- build. The table holds one row for each move that a person made (18 for the
-- largest org on 2026-12-10), so a build takes milliseconds. CONCURRENTLY is
-- not used: a failed one leaves an invalid index, which IF NOT EXISTS keeps.
-- The file sets `lock_timeout` first, and the runner tries the whole file
-- again on a lock timeout.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   CHECK guarded on pg_constraint. A second run changes nothing.
-- Tenant-scoped (R5): no new table. The `organization_id` and the FORCE RLS
--   policy of 241 and 608 cover the new columns. The one-entry key has no
--   `organization_id`, because `entity_id` is a UUID that one org holds.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_journey_log_r8.py (R8, finds this file by
--   CONTENT, never by number), tests/unit/test_crm_migration.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_status_changes ADD COLUMN IF NOT EXISTS event TEXT NOT NULL DEFAULT 'move';

ALTER TABLE crm_status_changes
    ADD COLUMN IF NOT EXISTS pipeline_id UUID NULL,
    ADD COLUMN IF NOT EXISTS from_status_id UUID NULL,
    ADD COLUMN IF NOT EXISTS to_status_id UUID NULL,
    ADD COLUMN IF NOT EXISTS to_kind TEXT NULL,
    ADD COLUMN IF NOT EXISTS origin TEXT NULL;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'crm_status_changes_event'
           AND conrelid = 'crm_status_changes'::regclass
    ) THEN
        ALTER TABLE crm_status_changes
            ADD CONSTRAINT crm_status_changes_event
            CHECK (event IN ('move', 'entered')) NOT VALID;
    END IF;
END
$check$;

COMMENT ON COLUMN crm_status_changes.event IS
    'CRX 4a (task 6058): move or entered. An entered row is the birth of the '
    'record in its first stage, and it is never a stage change. Only '
    'gateway/routes/crm/pipeline.py writes it. crm_complete.md §7.';

COMMIT;

DO $validate$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'crm_status_changes_event'
           AND conrelid = 'crm_status_changes'::regclass
           AND NOT convalidated
    ) THEN
        ALTER TABLE crm_status_changes VALIDATE CONSTRAINT crm_status_changes_event;
    END IF;
END
$validate$;

CREATE UNIQUE INDEX IF NOT EXISTS crm_status_changes_one_entry
    ON crm_status_changes (entity_type, entity_id) WHERE event = 'entered';

CREATE INDEX IF NOT EXISTS idx_crm_status_changes_journey
    ON crm_status_changes (organization_id, entity_type, pipeline_id, changed_at);
