-- ============================================================================
-- 610_package_install_run_as_consent.sql - the consent of the member that a
-- run with no viewer runs as (WS-STU B6c-2, Metorite task 5024)
-- ============================================================================
-- Spec: project-docs/specs/ai_studio_rows/B6c-2.md · work_plan.md D248.3 ·
--   ai_studio.md §14 B6 and §19.2 · R1 · R5 · R6.
--
-- R1: on 2026-12-04 main held 607 as its top file. Open PR 3359 held 608,
--   and open PR 3539 held 609. So this file took 610. Check the number
--   again at merge (scripts/premerge.sh).
--
-- Why: D248.3 (owner answer 03dcf196). A named member must consent when
--   another person names that member. A person who names self needs no
--   consent. A run with no viewer of an install whose member did not consent
--   fails closed (`run_as_unconsented`).
--
-- What: one nullable column on `package_install`, with no default.
--   * `run_as_consented_at`: the time that the member in `run_as` consented.
--     NULL means no consent, so the run fails closed.
--   One named CHECK, `package_install_run_as_consent`: the stamp is NULL
--   when `run_as` is NULL. A clear of the member never leaves a consent.
--
-- Who writes it: only `gateway/package_host/store.py`.
--   * `set_run_as` is the one writer of `run_as`. It stamps now() when the
--     setter is the named member, and NULL for each other setter. A clear
--     and a change of member set NULL. A member purge clears through
--     `set_run_as`, so it drops the consent too.
--   * `set_run_as_consent` writes only this column, for the routes
--     `POST` and `DELETE /studio/packages/{id}/install/run-as/consent`. It
--     never writes `run_as` or `run_as_set_by`.
--   Fences: tests/unit/test_studio_run_as.py and
--   tests/unit/test_studio_run_as_r8.py.
--
-- A row from before this file: it has `run_as` and no stamp. So its run
--   fails closed until the member consents, also when the member named self.
--   No backfill guesses a consent that nobody gave.
--
-- Expand only (R6): one new nullable column with no default and no
--   backfill, so the ALTER changes only the catalog. Old code names each
--   column of its INSERT and of its SELECT, so it never reads or writes this
--   column. Only new code writes a stamp, so while old code runs no row has
--   one, and the UPDATE of old code keeps the stamp NULL. The gateway
--   restarts as one unit, so old and new code do not write at the same
--   time. If they did, the CHECK refuses a clear by old code of a row with a
--   stamp, and the routes stay dark behind STUDIO_ORGS and
--   PACKAGE_HOST_ORGS. The CHECK passes on each row that exists, so it goes
--   in NOT VALID and the file then validates it.
--   Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK is added only while
--   `pg_constraint` lacks its name. A second run changes nothing.
--
-- Tenancy (R5): `package_install` is tenant-scoped, with FORCE RLS and the
--   policy of 324. A new column changes neither. So this file adds no table,
--   no policy and no `gen_tenant_migration.EXEMPT` row.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, and the
--   resolve reads this table on each shell load. So the file sets
--   `lock_timeout` first, as 418 does. On a lock timeout the runner tries the
--   whole file again.
--
-- Depends on: 324_package_registry.sql (the table) and
--   439_package_install_run_as.sql (`run_as` and its stamp).
-- Pinned by: tests/unit/test_studio_run_as_r8.py, which finds this file by
--   CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE package_install ADD COLUMN IF NOT EXISTS run_as_consented_at TIMESTAMPTZ NULL;

DO $run_as_consent$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'package_install_run_as_consent') THEN
        ALTER TABLE package_install ADD CONSTRAINT package_install_run_as_consent
            CHECK (run_as IS NOT NULL OR run_as_consented_at IS NULL)
            NOT VALID;
    END IF;
END $run_as_consent$;

ALTER TABLE package_install VALIDATE CONSTRAINT package_install_run_as_consent;

COMMENT ON COLUMN package_install.run_as_consented_at IS
    'WS-STU B6c-2 (D248.3). The time that the member in run_as consented. NULL means no consent, so a run with no viewer fails closed. Only gateway/package_host/store.py writes it: set_run_as (NULL on each change, now() when the member names self) and set_run_as_consent (the consent routes).';
COMMENT ON COLUMN package_install.run_as_set_by IS
    'WS-STU B6a. The member who changed run_as last, or system:operator after a clear by a member purge of the operator door (B6b). Only gateway/package_host/store.py (set_run_as) writes it.';
