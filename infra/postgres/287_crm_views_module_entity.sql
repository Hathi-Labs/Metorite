-- ============================================================================
-- 287_crm_views_module_entity.sql — saved views on the lists of generic modules.
--
-- What: `crm_views.entity` also accepts `module:<api_name>`, such as
--       `module:Products`. The check `crm_views_entity_known` is replaced by
--       a wider one. The four known entities stay valid.
-- Why:  WS-53 CRM-U8. A member saves a view of a Zoho module list the way
--       they save a view of Deals. The shared view chips need one table.
-- Depends on: 250_crm_views.sql.
--
-- Expand only (R6): the new check admits every old value, so old code meets
-- the new schema. Idempotent: a check that admits a module already stays as
-- it is. So a replay of the ladder (`MIGRATION_REPLAY_ALL=1`) never narrows
-- the wider check of a later file, which rows can need.
-- The number is taken at build time (R1). Origin/main held 284 on 2026-10-20
-- and branches held 285 and 286. Check it again at merge.
-- Pinned by tests/unit/test_crm_views_entity.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

DO $widen$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'crm_views'::regclass
           AND conname = 'crm_views_entity_known'
           AND strpos(pg_get_constraintdef(oid), '^module:') > 0
    ) THEN
        RETURN;
    END IF;
    ALTER TABLE crm_views DROP CONSTRAINT IF EXISTS crm_views_entity_known;
    ALTER TABLE crm_views ADD CONSTRAINT crm_views_entity_known CHECK (
        entity IN ('leads', 'deals', 'contacts', 'organizations')
        OR entity ~ '^module:[A-Za-z][A-Za-z0-9_]{0,99}$'
    );
END
$widen$;

COMMIT;
