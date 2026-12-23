-- ============================================================================
-- 800_crm_rule_about_field.sql — a business rule of the CRM may name one field.
--
-- What: two new columns on `crm_business_rules`, `about_entity` and
--       `about_field`, and one CHECK. The entity is `leads`, `deals`,
--       `contacts`, `organizations` or `module:<ApiName>`. The field is the
--       real key of `crm_field_defs`, never a label. Both are set or both are
--       NULL. Only gateway/routes/crm/rules.py writes them.
-- Why:  WS-53 CRM-Q34-8 (task 3702), spec
--       project-docs/specs/crm_platform.md §18.17.3. The chat shows a rule
--       where it reads the field that the rule is about.
-- Depends on: 283_crm_business_rules.sql.
--
-- Expand only (R6): two nullable columns with no default. The INSERT of the
-- old code names neither, and it still works. No rename, no drop and no
-- backfill. No foreign key: a field that goes breaks no read and no delete.
-- Idempotent per infra/postgres/README.md: ADD COLUMN IF NOT EXISTS, and a
-- CHECK guarded on pg_constraint. A second run changes nothing.
-- The table keeps its tenant scope and its FORCE row level security (R5).
-- The number is taken at build time (R1). On 2026-12-22 origin/main held 796,
-- and open branches held 797 to 799. Check it again at merge.
-- Pinned by tests/unit/test_crm_rule_fields_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

-- The file sets lock_timeout first, so a long read of the table never waits
-- behind this ALTER. The runner tries the whole file again.
SET LOCAL lock_timeout = '5s';

ALTER TABLE crm_business_rules ADD COLUMN IF NOT EXISTS about_entity TEXT NULL;
ALTER TABLE crm_business_rules ADD COLUMN IF NOT EXISTS about_field  TEXT NULL;

DO $about$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conname = 'crm_business_rules_about'
           AND conrelid = to_regclass('crm_business_rules')
    ) THEN
        ALTER TABLE crm_business_rules ADD CONSTRAINT crm_business_rules_about CHECK (
            (about_entity IS NULL AND about_field IS NULL)
            OR (about_entity IS NOT NULL AND about_field IS NOT NULL
                AND char_length(about_entity) BETWEEN 1 AND 200
                AND char_length(about_field) BETWEEN 1 AND 200)
        );
    END IF;
END
$about$;

COMMENT ON COLUMN crm_business_rules.about_entity IS
    'CRM-Q34-8: the core slug or module:<ApiName> of the one field of the rule.';
COMMENT ON COLUMN crm_business_rules.about_field IS
    'CRM-Q34-8: the real key of the one field that the rule is about.';

COMMIT;
