-- ============================================================================
-- 685_crm_forms_routing.sql — "Depends on an answer" of a web form (CRM-FORMS
-- slice WF-2b, task 5895, epic 4933).
--
-- What:
--   1. `crm_forms.routing`: a JSONB object, or NULL. NULL is one place, as
--      today. The object names one dropdown question of the form and at most
--      20 rules: {"field_key", "rules": [{"choice", "pipeline_id",
--      "stage_id", "owner_rule"}]}. "Anything else" is the pipeline, the
--      stage and the owner rule that the form has already.
--   2. The CHECK `crm_forms_routing`: NULL, or an object of at most 32768
--      letters of text. The gateway checks each key
--      (`routes/crm/form_routing.py`). The CHECK only keeps the row a row.
-- Why:  one form can send its answers to more than one pipeline, by the answer
--       to one question. Spec project-docs/specs/crm_conversational.md
--       "WF-2a and WF-2b build notes".
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new column with no default, so Postgres rewrites no row.
--   * The old gateway never names it. Its INSERT takes NULL, and its submit
--     sends each answer to the pipeline of the form, which is "Anything else".
--   * The CHECK holds for each old row, because each one reads NULL.
--   * No new table, so nothing for R5 to key. `crm_forms` keeps its tenant
--     `organization_id` and its FORCE RLS policy. The ids in the object have
--     no foreign key, as the pipeline ids of the form have none (612).
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK only when it is missing.
--   A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. The ALTERs take
--   a short ACCESS EXCLUSIVE lock on `crm_forms`, which is small.
-- Depends on: 612_crm_forms.sql (`crm_forms`).
-- The number was taken at build time (R1). Open pull requests held up to 679.
--   Check it again at merge.
-- Fences: tests/unit/test_crm_form_routing.py (finds this file by CONTENT),
--   tests/unit/test_crm_form_routing_r8.py (R8),
--   tests/unit/test_tenant_coverage.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE crm_forms ADD COLUMN IF NOT EXISTS routing JSONB;

DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('crm_forms')
           AND conname = 'crm_forms_routing'
    ) THEN
        ALTER TABLE crm_forms ADD CONSTRAINT crm_forms_routing CHECK (
            routing IS NULL
            OR (jsonb_typeof(routing) = 'object' AND char_length(routing::text) <= 32768));
    END IF;
END
$check$;

COMMENT ON COLUMN crm_forms.routing IS
    'CRM-FORMS WF-2b (task 5895): the rules that pick the pipeline of an answer, '
    'or NULL for one place. Only gateway/routes/crm/forms.py writes it. '
    'crm_conversational.md WF-2a and WF-2b build notes.';

COMMIT;
