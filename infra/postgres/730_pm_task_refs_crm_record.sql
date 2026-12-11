-- ============================================================================
-- 730_pm_task_refs_crm_record.sql — a task names its customer (CRX rung 8a,
-- task 6141, epic 2735).
--
-- What: the CHECK of `pm_task_refs.kind` takes one more value, `crm_record`.
--   Such a row names one lead, deal, contact or company of the CRM by its id:
--   `ref` is `crm.deal:<uuid>`, `provider` is `other`, and `title` stays NULL.
--   So no row holds the name of a customer.
-- Why:  a task about a deal does not know the deal. Spec
--   project-docs/specs/crm_complete.md §14 8a. The table is of
--   project-docs/specs/task_references.md §5.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * The new CHECK holds each old value, so old code and each old row pass it.
--     No column, no table and no index changes. `pm_task_refs_provider_ref`
--     (282) serves the read by `ref`.
--   * 255 wrote the CHECK inline, so Postgres named it `pm_task_refs_kind_check`.
--     NOT VALID adds it with no scan, inside a short transaction. After that
--     COMMIT, the block below scans the rows under SHARE UPDATE EXCLUSIVE,
--     which blocks no read and no write. A failed VALIDATE leaves the CHECK
--     NOT VALID, and it still refuses each new bad row.
--
-- No foreign key to the CRM: a deleted record leaves the task whole, and a
--   record that comes back from the Recycle bin has the same id.
-- Tenant-scoped (R5): the table keeps `organization_id` and FORCE RLS of 255.
-- Idempotent: DROP CONSTRAINT IF EXISTS, then ADD. A second run gives the same.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- Depends on: 255_pm_task_refs.sql (`pm_task_refs`).
-- The number was free on 2026-12-11 (R1). Check it again at merge.
-- Fence: tests/unit/test_crm_task_links_r8.py (R8, finds this file by CONTENT).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE pm_task_refs DROP CONSTRAINT IF EXISTS pm_task_refs_kind_check;
ALTER TABLE pm_task_refs ADD CONSTRAINT pm_task_refs_kind_check
    CHECK (kind IN ('pull_request', 'issue', 'commit', 'branch',
                    'comment', 'doc', 'url', 'crm_record')) NOT VALID;

COMMIT;

DO $validate_kind$
BEGIN
    ALTER TABLE pm_task_refs VALIDATE CONSTRAINT pm_task_refs_kind_check;
EXCEPTION WHEN check_violation THEN
    -- No old row can fail a wider CHECK. If one does, the constraint still
    -- refuses every new bad row, and the notice says why it stays NOT VALID.
    RAISE NOTICE 'pm_task_refs_kind_check left NOT VALID: a row carries a kind '
                 'outside the vocabulary';
END
$validate_kind$;
