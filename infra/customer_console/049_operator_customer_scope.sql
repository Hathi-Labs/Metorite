-- 049 — which staff person sees which customer, and who sees named use.
--
-- Spec: `project-docs/specs/operator_signin_and_record.md` section 11.4
-- (OPC-ID-9b, task 7018, D277).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `operator.customer_scope`: `all`, the default, or `assigned`. So no person
--   of today loses a customer.
-- * `operator_customer`: the customers of a person with `assigned`.
-- * `operator.named_usage`: may this person read the names of the people of a
--   customer. FALSE for each row. An admin needs no value here.
--
-- ⚠️ 009 says that no staff table holds an `organization_id`. `operator_customer`
-- is the one exception. It is a link between our staff and a customer, and it
-- stays in the ladder of the Console, never in a tenant database.
--
-- ⚠️ The foreign keys have no ON DELETE. The purge of a customer keeps the row of
-- `organization`, so it deletes the links by name (`main._ORG_PURGE_DELETES`). It
-- locks that row FOR NO KEY UPDATE first. `store.lock_customers` holds the other half.
--
-- R6: expand only. Two columns with a constant default, which rewrites no row,
-- and one new table. The old code reads none of them.
--
-- The ladder has no ledger, and each deploy replays each file. So each statement
-- is IF NOT EXISTS. With the column there, Postgres skips its CHECK too.
--
-- R1: 048 was the highest number on disk at build time. Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_scope_r8.py` (R8).

ALTER TABLE operator
    ADD COLUMN IF NOT EXISTS customer_scope TEXT NOT NULL DEFAULT 'all'
        CONSTRAINT operator_customer_scope_check
        CHECK (customer_scope IN ('all', 'assigned')),
    ADD COLUMN IF NOT EXISTS named_usage BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS operator_customer (
    operator_id     UUID NOT NULL REFERENCES operator (id),
    organization_id UUID NOT NULL REFERENCES organization (id),

    -- The super admin who gave this customer to the person.
    added_by        UUID REFERENCES operator (id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (operator_id, organization_id)
);

-- The purge deletes by the customer, and the key starts with the person.
CREATE INDEX IF NOT EXISTS operator_customer_organization_idx
    ON operator_customer (organization_id);
