-- ============================================================================
-- 717_crm_saved_funnels.sql — saved funnels, and their pins on the CRM Home.
--
-- What: `crm_views.entity` also accepts `funnel`. The check
--       `crm_views_entity_known` is replaced by a wider one. A new column
--       `pinned_by` holds the members who pinned the funnel to the CRM Home.
-- Why:  WS-CRM rung 5e (`crm_complete.md` §7a). A saved funnel is a saved
--       view, so it needs no table of its own. A pin goes with its funnel.
-- Depends on: 250_crm_views.sql, 287_crm_views_module_entity.sql.
--
-- Expand only (R6): the new check admits every old value, and the column has
-- a default, so old code meets the new schema. Idempotent. A second run
-- changes nothing. Check the number again at merge (R1).
-- Pinned by tests/unit/test_crm_saved_funnels_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

ALTER TABLE crm_views DROP CONSTRAINT IF EXISTS crm_views_entity_known;
ALTER TABLE crm_views ADD CONSTRAINT crm_views_entity_known CHECK (
    entity IN ('leads', 'deals', 'contacts', 'organizations', 'funnel')
    OR entity ~ '^module:[A-Za-z][A-Za-z0-9_]{0,99}$'
);

ALTER TABLE crm_views ADD COLUMN IF NOT EXISTS pinned_by TEXT[] NOT NULL DEFAULT '{}';

COMMENT ON COLUMN crm_views.pinned_by IS
    'A saved funnel: the members, in lower case, who pinned it to their CRM Home.';

COMMIT;
