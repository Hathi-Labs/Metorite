-- ============================================================================
-- 774_crm_targets.sql — the targets of the CRM (CRX rung 9c, task 6151, part
-- of task 2593, epic 2732).
--
-- What: `crm_targets`, one won amount that a CRM admin sets for one period: a
--   calendar month or a calendar quarter, for the company or for one owner,
--   for all deal pipelines or for one, in one currency.
-- Why:  "Are we on plan?" has no answer. Spec
--   project-docs/specs/crm_complete.md §15 9c.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * It has the tenant `organization_id` (ON DELETE CASCADE) and FORCE RLS on
--     the pattern of 713 and 727. The generated phase 4 carries it.
--   * One target for each (period, owner, pipeline, currency). Postgres reads
--     two NULLs as two values in a unique index, so the index keys on
--     COALESCE(owner_email, '') and COALESCE(pipeline_id, the nil UUID), as
--     340 does. It does not use NULLS NOT DISTINCT, which needs Postgres 15.
--     An upsert names the same expressions in its ON CONFLICT.
--   * `owner_email` NULL is the company. Else it is one member, lower case.
--   * `pipeline_id` NULL is each deal pipeline. Else it is one pipeline, and the
--     target goes with it (ON DELETE CASCADE). SET NULL would turn the target
--     of one pipeline into a target of each pipeline. A foreign key check
--     skips RLS, so `gateway/routes/crm/targets.py` reads the pipeline in the
--     bound tenant before each write.
--   * `period_start` is the first day of its month, or of its quarter.
--   * `amount` is above 0. A target of 0 is no target, and the route deletes
--     the row.
--   * `currency` is three upper-case letters, as `routes/crm/currency.py`
--     normalises a deal.
--   * Only `gateway/routes/crm/targets.py` reads or writes it.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it, and no old table changes.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first.
-- No GRANT: the roles of 130 hold the default privileges, as for 713 and 727.
-- Depends on: 130_org_access_control.sql (`organization`) and
--   247_crm_source_profiles_pipelines.sql (`crm_pipelines`).
-- The number was booked for this branch in the ledger (R1). Check it again at
--   merge.
-- Fences: tests/unit/test_crm_targets_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_crm_reset_r8.py.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

CREATE TABLE IF NOT EXISTS crm_targets (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- `month` or `quarter`, on the calendar.
    period_kind      TEXT NOT NULL,
    -- The first day of the month or of the quarter.
    period_start     DATE NOT NULL,
    -- NULL: the company. Else one member, lower case.
    owner_email      TEXT NULL,
    -- NULL: each deal pipeline. Else one deal pipeline.
    pipeline_id      UUID NULL REFERENCES crm_pipelines (id) ON DELETE CASCADE,
    amount           NUMERIC(16, 2) NOT NULL,
    currency         TEXT NOT NULL,
    created_by       TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by       TEXT NOT NULL,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT crm_targets_period_kind CHECK (period_kind IN ('month', 'quarter')),
    CONSTRAINT crm_targets_period_start CHECK (
        EXTRACT(DAY FROM period_start) = 1
        AND (period_kind = 'month' OR EXTRACT(MONTH FROM period_start) IN (1, 4, 7, 10))
    ),
    CONSTRAINT crm_targets_owner CHECK (
        owner_email IS NULL
        OR (owner_email = lower(btrim(owner_email))
            AND char_length(owner_email) BETWEEN 3 AND 320
            AND position('@' IN owner_email) > 1)
    ),
    CONSTRAINT crm_targets_amount CHECK (amount > 0),
    CONSTRAINT crm_targets_currency CHECK (currency ~ '^[A-Z]{3}$'),
    CONSTRAINT crm_targets_created_by CHECK (char_length(created_by) <= 320),
    CONSTRAINT crm_targets_updated_by CHECK (char_length(updated_by) <= 320)
);

-- One target for each (period, owner, pipeline, currency). A NULL owner and a
-- NULL pipeline count as one value each.
CREATE UNIQUE INDEX IF NOT EXISTS crm_targets_one
    ON crm_targets (
        organization_id, period_kind, period_start,
        (COALESCE(owner_email, '')),
        (COALESCE(pipeline_id, '00000000-0000-0000-0000-000000000000'::uuid)),
        currency
    );

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('crm_targets')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE crm_targets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE crm_targets FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS crm_targets_tenant_isolation ON crm_targets;
        CREATE POLICY crm_targets_tenant_isolation ON crm_targets
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE crm_targets IS
    'CRX 9c (task 6151): a won amount for a month or a quarter, for the company or '
    'one owner, for each deal pipeline or one. Only gateway/routes/crm/targets.py '
    'reads or writes it. crm_complete.md 15 9c.';

COMMIT;
