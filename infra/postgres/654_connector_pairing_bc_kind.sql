-- ============================================================================
-- 654_connector_pairing_bc_kind.sql — the pairing of a local connector also
-- takes the kind `business-central` (BC-OP-4a, task 5607).
--
-- What: the CHECK `connector_pairing_connector_kind_known` of 582 also takes
--       `business-central`. The program of the Business Central on-premises
--       kind sends that kind in `pair/start`, and the door checks it against
--       `acb_auth.connector_pairing.CONNECTOR_KINDS`. That list and this
--       CHECK name the same kinds.
-- Why:  project-docs/specs/integrations_console.md §3.8.15.1 (BC-D2) and the
--       BC-OP-4a row of the shared files: DROP CONSTRAINT IF EXISTS, then
--       ADD CONSTRAINT with ('tally', 'business-central').
-- Depends on: 582_connector_pairing.sql.
--
-- Expand only (R6). The new CHECK takes the old kind and one more, so each
-- old row passes, and old code that writes `tally` keeps working. No column,
-- no index and no row changes.
-- Idempotent per infra/postgres/README.md: the CHECK is dropped and added
-- again only while `pg_constraint` lacks `business-central` in its
-- definition. VALIDATE of a valid CHECK changes nothing on a second run.
-- Lock: the ALTER TABLE statements take the ACCESS EXCLUSIVE lock of the
-- table until COMMIT. The table holds short-lived pairing and miss rows
-- only, and the sweep deletes old ones. The file sets lock_timeout to 5s
-- first, as 640 does, so a busy table makes the file fail fast. The runner
-- then tries the whole file again.
--
-- Tenant-scoped (R5): no new table. `connector_pairing` stays RLS-EXEMPT as
-- 582 says (the program starts and polls before a tenant exists).
--
-- The number is taken at build time (R1). On 2026-12-08 origin/main held
-- 653. Check it again at merge.
-- Pinned by tests/unit/test_connector_pairing_r8.py, which finds this CHECK
-- by its name, never by the file number (R1).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $bc_kind$
BEGIN
    IF to_regclass('connector_pairing') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = to_regclass('connector_pairing')
           AND conname = 'connector_pairing_connector_kind_known'
           AND pg_get_constraintdef(oid) LIKE '%business-central%'
    ) THEN
        ALTER TABLE connector_pairing
            DROP CONSTRAINT IF EXISTS connector_pairing_connector_kind_known;
        ALTER TABLE connector_pairing
            ADD CONSTRAINT connector_pairing_connector_kind_known
            CHECK (connector_kind IS NULL
                   OR connector_kind IN ('tally', 'business-central'))
            NOT VALID;
    END IF;
END
$bc_kind$;

-- Each old row holds NULL or `tally`, so each passes.
ALTER TABLE connector_pairing
    VALIDATE CONSTRAINT connector_pairing_connector_kind_known;

COMMIT;
