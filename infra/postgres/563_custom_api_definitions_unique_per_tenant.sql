-- ============================================================================
-- 563_custom_api_definitions_unique_per_tenant.sql — two organizations may
-- each save a custom API with one service id.
--
-- What: `custom_api_definitions.organization_id` on the NUMBERED ladder, the
--       per-org unique index `uq_custom_api_definitions_org_service`, and the
--       drop of the tenant-blind `custom_api_definitions_service_id_key`.
-- Why:  INT-FIX-1 (Metorite task 4623), `project-docs/specs/integrations_console.md`
--       IN-D13. Migration 12 declares `service_id TEXT UNIQUE` with no tenant.
--       Under FORCE RLS, a save by org B of an id that org A holds hits the
--       hidden row of org A, and the save fails.
--
-- **One file, not two releases (R6).** The old code can make no insert
-- today. It runs the INSERT through the key store connection with no bound
-- tenant, so the DEFAULT of `organization_id` is NULL and the NOT NULL of
-- phase 3 refuses the row. So the old conflict target names a constraint that
-- no working write uses, and its drop loses nothing. The new unique rule is
-- WEAKER than the old one, so every row that satisfies the old rule
-- satisfies the new one. The new code (`routes/integrations.py`) names the
-- new conflict target `(organization_id, service_id)`.
--
-- **Two starting points, one file.**
--   * Production: `generated/01..04` are applied. The column exists, it is
--     NOT NULL, and `custom_api_definitions_org_fk` cascades. `ADD COLUMN IF
--     NOT EXISTS` then skips the whole column clause, the inline REFERENCES
--     too, so no second foreign key appears. The table holds 0 rows
--     (integrations_console.md §2.1), so no row needs an owner.
--   * A fresh ladder database: no tenancy phase ran (the ladder never replays
--     `generated/`, H-104). The column is created here, with the type, the
--     default and the cascade of the generated phases, as 223 does. The
--     table is empty there too, so no backfill is necessary.
--
-- Depends on: 12_custom_api_definitions.sql (the constraint dropped here),
--             130_org_access_control.sql (organization).
-- Idempotent: ADD COLUMN IF NOT EXISTS, DROP CONSTRAINT IF EXISTS,
--             CREATE UNIQUE INDEX IF NOT EXISTS.
-- No CONCURRENTLY: the table is empty, and a failed concurrent build leaves
-- an INVALID index behind. The file sets lock_timeout first.
-- Check the number again at merge (R1).
-- Pinned by tests/unit/test_integrations_custom_api_r8.py (R8), which finds
-- this file by content.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The column, where it is missing ──────────────────────────────────────
--
-- Same type and default as `generated/01_add_columns.sql`, plus the
-- ON DELETE CASCADE that the purge path needs. `REFERENCES` precedes
-- `DEFAULT`, because the tenancy ratchet matches the two with no comma between
-- them (see migrations 209 and 223).
ALTER TABLE custom_api_definitions
    ADD COLUMN IF NOT EXISTS organization_id UUID
    REFERENCES organization (id) ON DELETE CASCADE
    DEFAULT current_setting('app.tenant_id', true)::uuid;


-- ── 2. One custom API per organization and service id ──────────────────────
--
-- Dropped and created in one transaction. Two unique rules mean the stricter
-- one decides, so the old rule left in place would refuse the second
-- organization exactly as before.

ALTER TABLE custom_api_definitions
    DROP CONSTRAINT IF EXISTS custom_api_definitions_service_id_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_custom_api_definitions_org_service
    ON custom_api_definitions (organization_id, service_id);

COMMENT ON INDEX uq_custom_api_definitions_org_service IS
    'INT-FIX-1: a service id is unique WITHIN an organization. Replaced '
    'migration 12''s UNIQUE (service_id), which had no tenant.';

COMMIT;
