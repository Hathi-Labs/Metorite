-- ============================================================================
-- 679_crm_forms_design.sql — the look of a web form (CRM-FORMS slices WF-1a
-- and CRM-M10-UX-6, tasks 5891 and 5016, epic 4933).
--
-- What:
--   1. `crm_forms.design`: a JSONB object, `{}` by default. It holds the words
--      that a visitor reads (`headline`, `intro`, `button`) and the look
--      (`look`, `columns`, `corners`, `color`, `background`, `logo`). Each key
--      is optional. `{}` is the plain page of today.
--   2. The CHECK `crm_forms_design`: the value is an object of at most 4096
--      letters of text. The gateway checks each key
--      (`routes/crm/form_design.py`). The CHECK only keeps the row a row.
-- Why:  each public form is the same plain page, and the internal name of a
--       form is the title that a visitor reads. Spec
--       project-docs/specs/crm_conversational.md "WF-1a and UX-6 build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new column, NOT NULL with a constant default, so Postgres rewrites
--     no row. The old gateway never names it, and its INSERT takes `{}`.
--   * The CHECK holds for each old row, because each one reads `{}`.
--   * No new table, so nothing for R5 to key. `crm_forms` keeps its tenant
--     `organization_id` and its FORCE RLS policy.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK only when it is missing.
--   A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ALTERs take
--   a short ACCESS EXCLUSIVE lock on `crm_forms`, which is small.
-- Depends on: 612_crm_forms.sql (`crm_forms`).
-- The number was taken at build time (R1). Open pull requests held 672 to 674.
--   Check it again at merge.
-- Fences: tests/unit/test_crm_form_design.py (finds this file by CONTENT),
--   tests/unit/test_crm_forms_r8.py (R8), tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_forms ADD COLUMN IF NOT EXISTS design JSONB NOT NULL DEFAULT '{}'::jsonb;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_design'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_design CHECK (
            jsonb_typeof(design) = 'object' AND char_length(design::text) <= 4096);
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.design IS
    'CRM-FORMS WF-1a (task 5891): the look and the words of the hosted page, or '
    '{} for the plain page. Only gateway/routes/crm/forms.py writes it. '
    'crm_conversational.md WF-1a and UX-6 build notes.';

COMMIT;
