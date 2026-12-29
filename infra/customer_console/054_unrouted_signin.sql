-- 054 — the sign-ins that found no customer (task 711, H-176).
--
-- Spec: `project-docs/specs/operator_console_redesign.md` section 6.1 (OPC-6).
--
-- A person can prove an address and belong to no company on that box. Only the
-- journal of the box knew it. This table holds the address, the box, the first
-- and the last time, and a count. It holds no name and no IP address.
--
-- ⚠️ It holds the address of a person who is NOT a customer. So a row lives 14
-- days at most, from the FIRST try. `main._unrouted_sweeper` deletes it, also with
-- the flag off. It runs each hour.
--
-- ⚠️ No `organization_id`, because there is none. The purge of a customer
-- deletes the rows by the address of each member. The sweeper deletes the row
-- when the person gets a company.
--
-- R6: expand only. The old code does not read it. The write is behind
-- `CUSTOMER_CONSOLE_RECORD_UNROUTED_SIGNINS`, off by default.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- R1: 049 to 053 are booked by other branches. Check again at merge.
--
-- Fence (R7): `tests/unit/test_unrouted_signin_r8.py` (R8).

CREATE TABLE IF NOT EXISTS unrouted_signin (
    deployment_id UUID NOT NULL REFERENCES deployment (id) ON DELETE CASCADE,
    email         CITEXT NOT NULL,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts      INTEGER NOT NULL DEFAULT 1 CHECK (attempts > 0),
    PRIMARY KEY (deployment_id, email)
);

CREATE INDEX IF NOT EXISTS unrouted_signin_last_seen_idx
    ON unrouted_signin (last_seen_at DESC);
