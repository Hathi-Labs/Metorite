-- ============================================================================
-- 613_package_install_run_as_declined.sql - the refusal of the member that a
-- run with no viewer runs as (WS-STU B6c-3b, Metorite task 5054)
-- ============================================================================
-- Spec: project-docs/specs/ai_studio_rows/B6c-3.md · work_plan.md D248.3 ·
--   R1 · R5 · R6.
--
-- R1: on 2026-12-04 origin/main held 612 as its top file, so this file took
--   613. Open PR 3611 also adds a 613 file. So scripts/premerge.sh must
--   renumber this file at merge if 3611 merges first.
--
-- Why: a named member who does not consent needs a way to clear the needs
--   row. A withdraw must clear it too. Before this file, a withdraw and "no
--   answer yet" were the same NULL stamp, so the row came back.
--
-- What: one nullable column on `package_install`, with no default.
--   * `run_as_declined_at`: the time that the member in `run_as` declined
--     or withdrew. NULL means no refusal.
--   One named CHECK, `package_install_run_as_declined`: the stamp is NULL
--   when `run_as` is NULL, and a row never holds a consent and a refusal
--   together.
--
-- Who writes it: only `gateway/package_host/store.py`.
--   * `set_run_as` sets it NULL on each change of `run_as`, so a new name
--     asks again.
--   * `set_run_as_consent` writes it with the consent: a consent sets it
--     NULL, and a withdraw or a decline sets it to now() and clears the
--     consent. Routes: `POST` and `DELETE
--     /studio/packages/{id}/install/run-as/consent`.
--   The run reads only `run_as_consented_at` (`run_as_unconsented`), so this
--   column never opens a run.
--   Fences: tests/unit/test_studio_run_as_waits_r8.py and
--   tests/unit/test_studio_run_as_r8.py.
--
-- Expand only (R6): one new nullable column with no default and no
--   backfill, so the ALTER changes only the catalog. Old code names each
--   column of its INSERT and of its SELECT, so it never reads or writes this
--   column. While old code runs, no row has a stamp, so the CHECK holds for
--   each write of old code. The routes stay dark behind STUDIO_ORGS,
--   PACKAGE_HOST_ORGS and STUDIO_RUN_AS_CONSENT_ORGS. The CHECK passes on
--   each row that exists, so it goes in NOT VALID and the file then
--   validates it. Idempotent: ADD COLUMN IF NOT EXISTS, and the CHECK is
--   added only while `pg_constraint` lacks its name.
--
-- Tenancy (R5): `package_install` is tenant-scoped, with FORCE RLS and the
--   policy of 324. A new column changes neither. So this file adds no table,
--   no policy and no `gen_tenant_migration.EXEMPT` row. The generated schema
--   files hold no `run_as` column (as for 611), so none changes.
--
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE, so the file
--   sets `lock_timeout` first, as 611 does.
--
-- Depends on: 439_package_install_run_as.sql and
--   611_package_install_run_as_consent.sql.
-- Pinned by: tests/unit/test_studio_run_as_waits_r8.py, which finds this
--   file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE package_install ADD COLUMN IF NOT EXISTS run_as_declined_at TIMESTAMPTZ NULL;

DO $run_as_declined$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'package_install_run_as_declined') THEN
        ALTER TABLE package_install ADD CONSTRAINT package_install_run_as_declined
            CHECK ((run_as IS NOT NULL OR run_as_declined_at IS NULL)
                   AND (run_as_declined_at IS NULL OR run_as_consented_at IS NULL))
            NOT VALID;
    END IF;
END $run_as_declined$;

ALTER TABLE package_install VALIDATE CONSTRAINT package_install_run_as_declined;

COMMENT ON COLUMN package_install.run_as_declined_at IS
    'WS-STU B6c-3b (D248.3). The time that the member in run_as declined or withdrew. NULL means no refusal. The run never reads it. Only gateway/package_host/store.py writes it: set_run_as (NULL on each change) and set_run_as_consent (NULL on a consent, now() on a withdraw or a decline).';
