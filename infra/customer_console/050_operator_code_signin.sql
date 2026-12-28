-- 050: the sign-in of staff with a code by mail (migration A).
--
-- Spec: `project-docs/specs/operator_passkey_signin.md` section 6.1
-- (OPC-PK-1b, task 7028). The SQL that reads these tables is in
-- `customer_console/store.py`, and the rules are in `operator_code.py`.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `operator_signin_code`: one row for each send, for staff AND for a
--   stranger. It holds no address of a stranger and no code, only HMACs.
-- * `operator_setup_ticket`: what a correct code gives. It opens no route of
--   the console. Slice OPC-PK-2a-i reads it.
-- * `operator.setup_opened_at` and `setup_open_until`: the set-up window. An
--   empty end is a CLOSED window, so each row of before this file is closed.
--
-- These tables have no tenant. Staff are not members of a customer (009).
--
-- R6: expand only. Two new tables, and two columns that can be NULL with no
-- default. No old statement names them. The ladder has no ledger and runs each
-- file again at each deploy, so each statement is IF NOT EXISTS.
--
-- R1: 047 was the highest number on `main` at build time. Another lane booked
-- 048 and 049 (tasks 7017 and 7018). Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_code_signin_r8.py` (R8).

CREATE TABLE IF NOT EXISTS operator_signin_code (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- `send`: route 1 made it. `try`: route 2 counts a try on a dead code in
    -- it. Only a `send` counts in the limit of sends.
    kind         TEXT NOT NULL CHECK (kind IN ('send', 'try')),

    -- An HMAC of the address with OPERATOR_CODE_SECRET.
    address_hash TEXT NOT NULL,

    -- ⚠️ NULL for a stranger, and NO foreign key on purpose. Postgres checks a
    -- key only for a value, so a key would cost time for staff only. No code
    -- deletes a row of `operator` (D63).
    operator_id  UUID,

    salt         TEXT NOT NULL,
    -- A random value when nobody got the mail, so it matches no code.
    code_hash    TEXT NOT NULL,
    -- The browser that asked. A try from another one counts for nothing.
    flow_hash    TEXT NOT NULL,

    expires_at   TIMESTAMPTZ NOT NULL,
    consumed_at  TIMESTAMPTZ,

    tries        INTEGER NOT NULL DEFAULT 0 CHECK (tries >= 0),
    last_try_at  TIMESTAMPTZ,

    created_at   TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- Each read and each write of a route names one address.
CREATE INDEX IF NOT EXISTS operator_signin_code_address_idx
    ON operator_signin_code (address_hash, created_at DESC);
-- A deactivation ends the open codes of one person.
CREATE INDEX IF NOT EXISTS operator_signin_code_operator_idx
    ON operator_signin_code (operator_id)
    WHERE consumed_at IS NULL;
-- The removal of old rows.
CREATE INDEX IF NOT EXISTS operator_signin_code_created_idx
    ON operator_signin_code (created_at);

CREATE TABLE IF NOT EXISTS operator_setup_ticket (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operator_id UUID NOT NULL REFERENCES operator (id),

    -- `cc_setup_<prefix>` in clear, and the hash of the secret half (keys.py).
    prefix      TEXT NOT NULL UNIQUE,
    key_hash    TEXT NOT NULL,

    -- No default, as `operator_session.expires_at`: the writer must say it.
    expires_at  TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS operator_setup_ticket_operator_idx
    ON operator_setup_ticket (operator_id)
    WHERE consumed_at IS NULL;
CREATE INDEX IF NOT EXISTS operator_setup_ticket_created_idx
    ON operator_setup_ticket (created_at);

ALTER TABLE operator ADD COLUMN IF NOT EXISTS setup_open_until TIMESTAMPTZ;
ALTER TABLE operator ADD COLUMN IF NOT EXISTS setup_opened_at TIMESTAMPTZ;
