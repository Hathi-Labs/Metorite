-- ============================================================================
-- 690_crm_forms_landing.sql — the landing page of a web form (CRM-FORMS slice
-- WF-4, LP-1, task 5900, epic 4933).
--
-- What:
--   1. `crm_forms.landing`: a JSONB object, or NULL. NULL is a plain form, as
--      today. The object holds the parts of the page in their order:
--      {"parts": [{"kind": "form"}, {"kind": "points", ...}, ...]}. A part
--      holds text only. It holds no address, no HTML, no CSS and no script.
--   2. The CHECK `crm_forms_landing`: NULL, or an object of at most 16384
--      letters of text. The gateway checks each part
--      (`routes/crm/form_landing.py`). The CHECK only keeps the row a row.
-- Why:  a person can make a landing page, which is a form with parts around it.
--       Spec project-docs/specs/crm_conversational.md "WF-4 build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new column with no default, so Postgres rewrites no row.
--   * The old gateway never names it. Its INSERT takes NULL, its save keeps
--     the value, and its page is the plain form.
--   * The CHECK holds for each old row, because each one reads NULL.
--   * No new table, so nothing for R5 to key. `crm_forms` keeps its tenant
--     `organization_id` and its FORCE RLS policy.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK only when it is missing.
--   A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ALTERs take
--   a short ACCESS EXCLUSIVE lock on `crm_forms`, which is small.
-- Depends on: 612_crm_forms.sql (`crm_forms`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_crm_form_landing.py (finds this file by CONTENT),
--   tests/unit/test_crm_form_landing_r8.py (R8),
--   tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_forms ADD COLUMN IF NOT EXISTS landing JSONB;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_landing'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_landing CHECK (
            landing IS NULL
            OR (jsonb_typeof(landing) = 'object' AND char_length(landing::text) <= 16384));
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.landing IS
    'CRM-FORMS WF-4 (task 5900): the parts of the landing page of a form, or '
    'NULL for a plain form. Only gateway/routes/crm/forms.py writes it. '
    'crm_conversational.md WF-4 build notes.';

COMMIT;
