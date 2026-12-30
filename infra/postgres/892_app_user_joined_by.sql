-- ============================================================================
-- 892_app_user_joined_by.sql - how a member came in (WS-SGN SGN-4c, task 6946)
-- ============================================================================
-- Spec: project-docs/specs/signin_and_joining.md §4.4 · R1 · R5 · R6.
--
-- R1: 892 was booked on 2026-12-30, and main held 887. A gap is legal. Check
--   the number again at merge (scripts/premerge.sh).
--
-- Why: a person can join a company by its mail domain, with no admin. Three
--   readers need that fact in the member row:
--     1. the limit of 10 joins in 24 hours counts these rows;
--     2. a sign-in finishes a join that the Customer Console did not hear;
--     3. the Members list will mark the person (SGN-4e).
--   The audit log is best effort in most writers, so it cannot be the count.
--
-- What: one nullable column with no default. NULL means "not by the domain",
--   and each row of today reads so. The one value is 'domain'. It holds no
--   address and it grants nothing.
--
-- Who writes it: only `provision_member` (gateway/routes/admin/_common.py), at
--   the INSERT of the row, and only for a join. Nothing changes it later.
--
-- R6, expand only: old code names its columns, so it never sees this one. No
--   backfill, and no rewrite of the table. A second run changes nothing.
--
-- Tenancy (R5): `app_user` already has FORCE row level security.
--
-- Never wait for the lock: the ADD takes ACCESS EXCLUSIVE for a moment. So the
--   file sets `lock_timeout` first. On a lock timeout the runner tries the
--   whole file again.
--
-- Pinned by: tests/unit/test_domain_join_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE app_user ADD COLUMN IF NOT EXISTS joined_by TEXT;

COMMENT ON COLUMN app_user.joined_by IS
    'How the member came in: ''domain'' for a join by the mail domain (SGN-4c). '
    'NULL for each other way.';

COMMIT;
