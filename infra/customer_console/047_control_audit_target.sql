-- 047 — one shape for each record: the kind of the actor, and the target.
--
-- Spec: `project-docs/specs/operator_signin_and_record.md` section 4.1
-- (OPC-ID-3, task 6971). The one writer is `customer_console/audit.py`.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `actor_kind`: staff, breakglass, member, deployment or system. Only the
--   credential of the call sets it, never a caller.
-- * `target_kind` and `target_id`: the thing that the act changed. The words
--   are `audit.TARGET_KINDS`.
--
-- An old row keeps NULL in all three. NULL means "not recorded", never staff.
--
-- R6: expand only. Three columns that can be NULL, with no default and no
-- CHECK. So the old code writes its four columns as before.
--
-- The ladder has no ledger, and each deploy replays each file. So each
-- statement is IF NOT EXISTS, and the file holds no CONCURRENTLY. The test
-- ladder runs each file in a transaction, and CONCURRENTLY fails there.
--
-- ⚠️ The first CREATE INDEX blocks writes to `control_audit` while it scans.
-- The table is small. A row is one act, or one minute of shared-key use of one
-- route, however many calls that minute holds.
--
-- R1: 046 was the highest number on disk at build time. Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_record.py` (R8).

ALTER TABLE control_audit ADD COLUMN IF NOT EXISTS actor_kind TEXT;
ALTER TABLE control_audit ADD COLUMN IF NOT EXISTS target_kind TEXT;
ALTER TABLE control_audit ADD COLUMN IF NOT EXISTS target_id TEXT;

CREATE INDEX IF NOT EXISTS control_audit_target_idx
    ON control_audit (target_kind, target_id, created_at DESC);
