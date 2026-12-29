-- 055 — one ticket for one act of a named operator at the gateway door.
--
-- Spec: `project-docs/specs/operator_signin_and_record.md` section 4.3
-- (OPC-ID-6, task 6975).
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- The Console makes a ticket for a session and a checked role. A box redeems
-- it one time, with its deployment key. The row holds the hash of the secret,
-- never the secret. `id` opens nothing: the records and the logs show it.
--
-- `target` can hold the address of a member, so a purge of the organization
-- deletes these rows (`_ORG_PURGE_DELETES`). The table is global, as each
-- Console table is, and each row carries `organization_id`.
--
-- The names of the acts live in `operator_tickets.ACTS`, and not in a CHECK:
-- each deploy replays this file, and the ladder has no ledger.
--
-- R6: expand only. One new table. Idempotent.
-- R1: 052 was the highest number on main on 2026-12-29. Open pull requests
-- hold 050, 053 and 054. Check again at merge.
--
-- Fence (R7): `tests/unit/test_operator_ticket.py` (R8).

CREATE TABLE IF NOT EXISTS operator_ticket (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prefix          TEXT NOT NULL UNIQUE,
    key_hash        TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('staff', 'breakglass')),
    -- Who asked. Empty for the shared key, which names nobody.
    operator_id     UUID REFERENCES operator (id),
    organization_id UUID NOT NULL REFERENCES organization (id) ON DELETE CASCADE,
    act             TEXT NOT NULL,
    target          TEXT NOT NULL DEFAULT '',
    -- The mode, the new name or the reason that the act must carry.
    value           TEXT NOT NULL DEFAULT '',
    -- A name for people to read, such as the title of a form. It binds nothing.
    label           TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at      TIMESTAMPTZ NOT NULL,
    redeemed_at     TIMESTAMPTZ,
    redeemed_by     UUID REFERENCES deployment (id),
    closed_at       TIMESTAMPTZ,
    result          TEXT CHECK (result IN ('done', 'failed', 'unconfirmed')),
    -- 🔴 A staff ticket with no person would skip the check of the role.
    CONSTRAINT operator_ticket_names_its_operator
        CHECK ((kind = 'staff') = (operator_id IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS operator_ticket_org_idx
    ON operator_ticket (organization_id, created_at);

COMMENT ON TABLE operator_ticket IS
    'One act that one operator may do one time at the gateway door (OPC-ID-6).';
