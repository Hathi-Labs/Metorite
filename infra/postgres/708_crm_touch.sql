-- ============================================================================
-- 708_crm_touch.sql — where a lead and a deal came from (CRX rung 2a,
-- task 6055, epic 2732).
--
-- What:
--   1. `crm_leads.first_touch` and `crm_leads.latest_touch`, JSONB. A touch is
--      what a web form saw of one post: `form_id`, `tag`, `utm` (the utm
--      keys), `page`, `referrer` and `at`. The first one is write-once. The
--      latest one moves with each later post of the same person.
--   2. `crm_deals.lead_source`, TEXT, and `crm_deals.first_touch`, JSONB. A
--      conversion copies both from the lead, and a deal form writes its own.
-- Why:  a form lead kept its utm keys and its page on the submission row only,
--       and a deal had no lead source. Spec
--       project-docs/specs/crm_complete.md §5, "2a. First and latest touch on
--       the lead".
-- Depends on: 144_crm.sql (the two tables), 241_crm_tenancy.sql (their
--             `organization_id` and FORCE RLS policy).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The deploy applies this file before it restarts the services. The old
--     gateway names none of the four columns, and each one is nullable with no
--     default, so its INSERT and its UPDATE work as before. Postgres rewrites
--     no row and scans no row.
--   * No backfill, on purpose: no row says what the first touch of an old lead
--     was. It renames nothing, drops nothing and adds no index.
--   * The writers are dark behind `CRM_TOUCH_ORGS`.
--
-- ── The locks ──────────────────────────────────────────────────────────────
--
-- Each ALTER takes ACCESS EXCLUSIVE for the catalog change only. The two are
-- two transactions, so neither table waits for the other. The file sets
-- `lock_timeout` first, and the runner tries the whole file again.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS. A second run changes nothing.
-- Tenant-scoped (R5): no new table. The policies of 241 cover the columns.
-- Personal data (DPDP): a touch is outside text, so a utm value or a page can
--   hold the data of a person. It is on the row of the person, so the delete
--   of the lead takes it, and `records.delete_record` clears the copy on the
--   deals of that lead.
-- The number was booked for this branch (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_touch_r8.py (R8) and
--   tests/unit/test_crm_touch.py, which find this file by CONTENT.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE crm_leads
    ADD COLUMN IF NOT EXISTS first_touch JSONB NULL,
    ADD COLUMN IF NOT EXISTS latest_touch JSONB NULL;

ALTER TABLE crm_deals
    ADD COLUMN IF NOT EXISTS lead_source TEXT NULL,
    ADD COLUMN IF NOT EXISTS first_touch JSONB NULL;
