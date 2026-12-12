-- ============================================================================
-- 762_crm_lead_stage_rules.sql — the rules of a lead status (CRX rung 9d,
-- task 6150, epic 2732).
--
-- What: `crm_lead_statuses.required_fields`, the lead fields that a lead must
--       carry before it may ENTER this status. It is the column that migration
--       169 gave `crm_deal_statuses`, with the same shape and the same meaning.
--       A name is a lead column of `core.LEAD_STAGE_REQUIREABLE_FIELDS`, or
--       `custom.<key>` of a lead field that the company made.
-- Why:  `crm_complete.md` §15, slice 9d: "the same rule for a lead stage".
--       The admin write checks each name, and `pipeline._require_entry_fields`
--       refuses a move with a missing value. Both act only for an org on
--       `CRM_STAGE_RULES_ORGS`.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * NOT NULL DEFAULT '{}': an empty list needs nothing, so each status of
--     today keeps its behaviour. Postgres adds a column with a constant default
--     with no rewrite of the table.
--   * Old code never names the column. Its `SELECT *` reads one more column,
--     and the move check of old code reads `[]` from it, which needs nothing.
--   * No data changes. Nothing is renamed, tightened or dropped.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 144_crm.sql (creates crm_lead_statuses).
-- Renumbered from 733 on 2026-12-12, when main took 733 (R1), and then to 762,
-- the number booked on the home box (crm-laptop 6150). Check it again at merge.
-- Fences: tests/unit/test_crm_migration.py (finds this file by CONTENT) and
--   tests/unit/test_crm_stage_rules_r8.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_lead_statuses
    ADD COLUMN IF NOT EXISTS required_fields TEXT[] NOT NULL DEFAULT '{}';

COMMENT ON COLUMN crm_lead_statuses.required_fields IS
    'CRX 9d (task 6150): the lead fields that a lead must carry before it may '
    'enter this status. A lead column name, or custom.<key>. Only '
    'gateway/routes/crm/admin.py writes it. crm_complete.md 15.';

COMMIT;
