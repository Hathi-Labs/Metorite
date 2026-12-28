-- 052: the clean start of a customer (OPC-8, task 7048).
-- Spec: project-docs/specs/operator_console_money.md §3a.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `organization.counts_from`: the operator reads count usage, charges and
--   cost from this moment. NULL counts from the beginning. It hides older
--   rows by default, and it deletes none.
-- * `credit_lot.credits_retired`: credits that the clean start took out of a
--   lot. Nobody spent them, so they are not in `credits_used`, and no
--   `credit_draw` row names them.
--
-- R6: expand only. NULL and a constant default, so the old code writes its rows
-- as before.
--
-- ⚠️ No CHECK compares `credits_retired` with `credits_used`. After a rollback
-- the old code does not know the column and draws from a retired lot. A CHECK
-- would then refuse the usage charge of a customer.
--
-- The ladder has no ledger, and each deploy replays each file. So each
-- statement can run again.
--
-- R1: 047 was the highest number on main at build time. 048 to 051 are booked by
-- other tasks, and this file needs none of them. Check again at merge.
--
-- Fence (R7): `tests/unit/test_customer_console_clean_start.py` (R8).

ALTER TABLE organization ADD COLUMN IF NOT EXISTS counts_from TIMESTAMPTZ;
ALTER TABLE credit_lot
    ADD COLUMN IF NOT EXISTS credits_retired NUMERIC(14, 4) NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'organization_counts_from_midnight'
          AND conrelid = 'organization'::regclass
    ) THEN
        ALTER TABLE organization ADD CONSTRAINT organization_counts_from_midnight
            CHECK ((counts_from AT TIME ZONE 'Asia/Kolkata')::time = '00:00');
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'credit_lot_retired_sane'
          AND conrelid = 'credit_lot'::regclass
    ) THEN
        ALTER TABLE credit_lot ADD CONSTRAINT credit_lot_retired_sane
            CHECK (credits_retired >= 0 AND credits_retired <= credits);
    END IF;
END $$;

COMMENT ON COLUMN organization.counts_from IS
    'Operator reads count from here. NULL = from the beginning. Always 00:00 in Asia/Kolkata, because daily totals hold whole India days. Only POST /orgs/clean-start writes it.';
COMMENT ON COLUMN credit_lot.credits_retired IS
    'Credits that a clean start took out of the lot. Not spent, so not in credits_used. What is left is credits - credits_used - credits_retired.';
