-- ============================================================================
-- 686_crm_forms_seen_on.sql — where a web form was seen (CRM-FORMS slice
-- CRM-M10-UX-5, task 5015, epic 4933).
--
-- What:
--   1. `crm_forms.seen_on`: a JSONB array of at most 10 entries, or NULL. NULL
--      is "not seen yet". One entry is one website that loaded the form:
--      {"host", "via", "first_at", "last_at"}. It holds no path, no query, no
--      fragment, no address and nothing about a visitor.
--   2. The CHECK `crm_forms_seen_on`: NULL, or an array of at most 10 items
--      and at most 8192 letters of text. The gateway checks each entry
--      (`routes/crm/form_seen.py`). The CHECK only keeps the row a row.
-- Why:  a person who pastes the code of a form must see proof that it works.
--       Spec project-docs/specs/crm_conversational.md "UX-5 build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new column with no default, so Postgres rewrites no row.
--   * The old gateway never names it, so it stays NULL until the new gateway
--     starts. Nothing else reads it.
--   * The CHECK holds for each old row, because each one reads NULL.
--   * No new table, so nothing for R5 to key. `crm_forms` keeps its tenant
--     `organization_id` and its FORCE RLS policy.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK only when it is missing.
--   A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ALTERs take
--   a short ACCESS EXCLUSIVE lock on `crm_forms`, which is small.
-- Depends on: 612_crm_forms.sql (`crm_forms`).
-- The number was booked for this branch in the ledger (R1). Check it again at
--   merge.
-- Fences: tests/unit/test_crm_form_seen.py (finds this file by CONTENT),
--   tests/unit/test_crm_form_seen_r8.py (R8),
--   tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_forms ADD COLUMN IF NOT EXISTS seen_on JSONB;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_seen_on'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_seen_on CHECK (
            CASE WHEN seen_on IS NULL THEN TRUE
                 WHEN jsonb_typeof(seen_on) <> 'array' THEN FALSE
                 ELSE jsonb_array_length(seen_on) <= 10 AND char_length(seen_on::text) <= 8192
            END);
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.seen_on IS
    'CRM-FORMS UX-5 (task 5015): the websites that loaded the form, the host '
    'only, newest first, or NULL for none. A claim of the browser, for display only. Only '
    'gateway/routes/crm/form_seen.py writes it, and a new link clears it '
    '(forms.py). crm_conversational.md UX-5 build notes.';

COMMIT;
