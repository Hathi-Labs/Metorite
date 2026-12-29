-- 048 — the role super_admin, above admin, for the staff of the operator console.
--
-- Spec: `project-docs/specs/operator_signin_and_record.md` section 11.3
-- (OPC-ID-9a, task 7017, D277).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- 009 wrote the CHECK inside the column, so Postgres named it
-- `operator_role_check`. This file puts a wider CHECK under the same name.
--
-- R6: expand only. Each row of today passes the wider CHECK, so the old code
-- runs with it. The old code cannot write the new value. The new code writes it
-- only with `OPERATOR_SUPER_ADMIN` on.
--
-- ⚠️ Never go back to three values. A `super_admin` row then fails the CHECK,
-- and the deploy stops.
--
-- The ladder has no ledger, and each deploy replays each file. DROP IF EXISTS
-- and ADD are ONE statement, so the table is never without its CHECK.
--
-- R1: 047 was the highest number on disk at build time. Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_super_admin.py` (R8).

ALTER TABLE operator
    DROP CONSTRAINT IF EXISTS operator_role_check,
    ADD CONSTRAINT operator_role_check
        CHECK (role IN ('viewer', 'editor', 'admin', 'super_admin'));
