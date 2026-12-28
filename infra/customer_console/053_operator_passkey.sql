-- 053: the passkeys of staff (migration B).
--
-- Spec: `project-docs/specs/operator_passkey_signin.md` section 6.2
-- (OPC-PK-2a-i, task 7029). The SQL that reads these tables is in
-- `customer_console/store.py`, and the rules are in `operator_passkey.py`.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- * `operator_passkey`: one row for each passkey. PUBLIC data only. A removed
--   row stays for the record, so its credential id never comes back.
-- * `operator_webauthn_challenge`: what the authenticator signs. One use.
-- * `operator.passkey_user_handle`: the user id of WebAuthn. It is random, and
--   it is not the address.
-- * `operator_session.auth_method`: how the person signed in. An empty value is
--   a session of before the passkey sign-in, or of a token of the old route.
-- * `operator_session.passkey_id`: the passkey that made the session.
--
-- These tables have no tenant. Staff are not members of a customer (009).
--
-- R6: expand only. Two new tables, and three columns that can be NULL with no
-- default. No old statement names them. The ladder has no ledger and runs each
-- file again at each deploy, so each statement is IF NOT EXISTS. A CHECK or a
-- key inside ADD COLUMN IF NOT EXISTS comes with its column, one time.
--
-- R1: other lanes hold 049, 051, 052, 054 and 055. Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_passkey_r8.py` (R8).

CREATE TABLE IF NOT EXISTS operator_passkey (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operator_id     UUID NOT NULL REFERENCES operator (id),

    -- What the browser sends to name the passkey. WebAuthn permits 1,023 bytes.
    credential_id   BYTEA NOT NULL UNIQUE
                    CHECK (octet_length(credential_id) BETWEEN 1 AND 1023),
    -- The PUBLIC key, as the library gave it. The private half stays on the
    -- device of the person.
    public_key      BYTEA NOT NULL,
    -- Many synced passkeys always say 0.
    sign_count      BIGINT NOT NULL CHECK (sign_count >= 0),

    transports      TEXT[] NOT NULL DEFAULT '{}',
    aaguid          UUID NOT NULL,
    backup_eligible BOOLEAN NOT NULL,
    backup_state    BOOLEAN NOT NULL,

    label           TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    last_used_at    TIMESTAMPTZ,

    -- Slice OPC-PK-2a-ii writes these two. An empty `removed_at` is a live
    -- passkey. An empty `removed_by` on a removed row is the shared key.
    removed_at      TIMESTAMPTZ,
    removed_by      UUID REFERENCES operator (id)
);

-- Each sign-in route asks for the live passkeys of one person.
CREATE INDEX IF NOT EXISTS operator_passkey_live_idx
    ON operator_passkey (operator_id)
    WHERE removed_at IS NULL;

CREATE TABLE IF NOT EXISTS operator_webauthn_challenge (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purpose     TEXT NOT NULL CHECK (purpose IN ('register', 'signin')),

    -- An HMAC of the ticket or of the session that asked, for `register`. For
    -- `signin`, an HMAC of the flow id of the browser.
    flow_hash   TEXT NOT NULL,
    challenge   BYTEA NOT NULL,

    -- Empty for `signin`: nobody knows yet who the person is.
    operator_id UUID REFERENCES operator (id),

    -- No default, as `operator_session.expires_at`: the writer must say it.
    expires_at  TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),

    CONSTRAINT operator_webauthn_challenge_person_check
        CHECK ((purpose = 'register') = (operator_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS operator_webauthn_challenge_flow_idx
    ON operator_webauthn_challenge (flow_hash)
    WHERE consumed_at IS NULL;
-- The first passkey ends the open challenges of one person.
CREATE INDEX IF NOT EXISTS operator_webauthn_challenge_operator_idx
    ON operator_webauthn_challenge (operator_id)
    WHERE consumed_at IS NULL;
-- The removal of old rows.
CREATE INDEX IF NOT EXISTS operator_webauthn_challenge_created_idx
    ON operator_webauthn_challenge (created_at);

-- ⚠️ No UNIQUE index on this column. Postgres then counts it as a key, and the
-- first write of it waits for each child row that points to the person.
ALTER TABLE operator ADD COLUMN IF NOT EXISTS passkey_user_handle BYTEA;

ALTER TABLE operator_session ADD COLUMN IF NOT EXISTS auth_method TEXT
    CHECK (auth_method IN ('passkey', 'setup'));
ALTER TABLE operator_session ADD COLUMN IF NOT EXISTS passkey_id UUID
    REFERENCES operator_passkey (id);
