-- ============================================================================
-- 562_wa_org_numbers_event_ledger.sql — the org number record on
-- `wa_accounts`, and `wa_event`, the ledger of inbound WhatsApp events.
--
-- What:
--   1. `wa_accounts.owner_kind` TEXT NOT NULL DEFAULT 'member'. The CHECK
--      `wa_accounts_owner_kind` holds `member` or `org`.
--   2. `wa_accounts.user_id` loses its NOT NULL. The CHECK
--      `wa_accounts_owner_shape` holds the owner of a row: a `member` row has
--      a `user_id`, and an `org` row has none and is a Cloud API row. So no
--      whatsmeow path (the bridge routes, the calls) can reach an org row.
--   3. `wa_accounts.waba_verified_at` TIMESTAMPTZ NULL. Only WB-1b (task
--      4634) writes it, after Meta confirms the account id at a connect.
--   4. `wa_event`, one row for each inbound event of an org number. It holds
--      no message text. `UNIQUE (provider, event_id)` drops a repeat. The
--      event id starts with the Meta phone number id, so one `wamid` on two
--      numbers makes two rows (whatsapp_bots.md §6.4).
-- Why:  WS-WB WB-1a (task 2652), spec project-docs/specs/whatsapp_bots.md
--       §6.2 and §6.4.
--
-- Who writes them: only `gateway/routes/whatsapp/org_events.py` writes
--   `wa_event`. It writes inside the org-bound transaction of the webhook,
--   with the message rows, and only while the org is on WHATSAPP_BOTS_ORGS.
--   Its retention sweep deletes a row after 14 days. No code writes an `org`
--   row of `wa_accounts` in WB-1a. WB-1b adds the verified org connect.
--
-- Expand only (R6): the new column has a default, so each old row reads
--   `member` and Postgres rewrites no row. DROP NOT NULL widens the column.
--   Old code writes a `user_id` on each INSERT, so each CHECK passes on its
--   rows. Each CHECK is added NOT VALID and then validated. The file is one
--   transaction, so the ACCESS EXCLUSIVE lock of ADD COLUMN holds until
--   COMMIT, and VALIDATE runs under it. `wa_accounts` holds one row for each
--   connected number, so the scan is short. `wa_event` is a new table that no
--   old code names.
-- Idempotent: ADD COLUMN IF NOT EXISTS, a CHECK only while `pg_constraint`
--   lacks its name, CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS
--   and an RLS block guarded on relforcerowsecurity. A second run changes
--   nothing.
-- Tenancy (R5): `wa_accounts` keeps its generated policy. `wa_event` has
--   `organization_id` with ENABLE and FORCE row level security and one
--   policy with USING and WITH CHECK. `REFERENCES` comes before `DEFAULT`,
--   because the tenancy ratchet in tests/unit/test_tenancy_boundary.py
--   matches the two with no comma between.
-- The member purge: `wa_event.account_id` cascades from `wa_accounts`, so
--   gateway/routes/admin/members.py lists it in `_CREDENTIAL_CASCADES`.
-- Never wait for the lock: ALTER TABLE takes ACCESS EXCLUSIVE on
--   `wa_accounts`, so the file sets `lock_timeout` first.
--
-- Depends on: 102_whatsapp.sql (`wa_accounts`), 112_whatsapp_provider.sql
--   (`provider`), 130_org_access_control.sql (`organization`).
-- The number was taken at build time (R1). Check it again at merge.
-- Pinned by tests/unit/test_wa_event_pipeline_r8.py (R8), which finds this
--   file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

-- ── 1 to 3. The org number record on wa_accounts ────────────────────────────

ALTER TABLE wa_accounts
    ADD COLUMN IF NOT EXISTS owner_kind TEXT NOT NULL DEFAULT 'member';
ALTER TABLE wa_accounts ADD COLUMN IF NOT EXISTS waba_verified_at TIMESTAMPTZ;
ALTER TABLE wa_accounts ALTER COLUMN user_id DROP NOT NULL;

DO $wa_owner$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_accounts_owner_kind') THEN
        ALTER TABLE wa_accounts
            ADD CONSTRAINT wa_accounts_owner_kind
            CHECK (owner_kind IN ('member', 'org'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_accounts_owner_shape') THEN
        ALTER TABLE wa_accounts
            ADD CONSTRAINT wa_accounts_owner_shape
            CHECK ((owner_kind = 'member' AND user_id IS NOT NULL)
                   OR (owner_kind = 'org' AND user_id IS NULL
                       AND provider = 'cloud_api'))
            NOT VALID;
    END IF;
END
$wa_owner$;

ALTER TABLE wa_accounts VALIDATE CONSTRAINT wa_accounts_owner_kind;
ALTER TABLE wa_accounts VALIDATE CONSTRAINT wa_accounts_owner_shape;

COMMENT ON COLUMN wa_accounts.owner_kind IS
    'WS-WB WB-1a: member (a member owns the number) or org (the organization '
    'owns it, and user_id is NULL). whatsapp_bots.md §6.2.';
COMMENT ON COLUMN wa_accounts.waba_verified_at IS
    'WS-WB WB-1b: when Meta confirmed that the account id holds this number. '
    'NULL means not verified. whatsapp_bots.md §9.7.';

-- ── 4. The event ledger ──────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS wa_event (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The number. NULL for an event of a whole WhatsApp Business Account.
    account_id       UUID NULL
                     REFERENCES wa_accounts (id) ON DELETE CASCADE,
    provider         TEXT NOT NULL DEFAULT 'cloud_api',
    -- `<phone_number_id>:<wamid>` for a message or an echo, and
    -- `<phone_number_id>:<wamid>:<status>` for a status.
    event_id         TEXT NOT NULL,
    kind             TEXT NOT NULL,
    state            TEXT NOT NULL DEFAULT 'received',
    tries            INTEGER NOT NULL DEFAULT 0,
    -- A short code of our own, never Meta's text or a message text.
    error_code       TEXT NULL,
    received_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT wa_event_provider_event_id UNIQUE (provider, event_id),
    CONSTRAINT wa_event_kind CHECK (kind IN (
        'message', 'status', 'echo', 'group', 'template', 'quality', 'account')),
    CONSTRAINT wa_event_state CHECK (state IN (
        'received', 'running', 'done', 'failed', 'ignored')),
    CONSTRAINT wa_event_tries CHECK (tries >= 0),
    CONSTRAINT wa_event_event_id_length
        CHECK (char_length(event_id) BETWEEN 1 AND 512),
    CONSTRAINT wa_event_error_code_length
        CHECK (error_code IS NULL OR char_length(error_code) BETWEEN 1 AND 64)
);

-- The retention sweep deletes by age, in each bound org.
CREATE INDEX IF NOT EXISTS wa_event_org_received_idx
    ON wa_event (organization_id, received_at);

-- WB-5 reads the open events of one number, oldest first.
CREATE INDEX IF NOT EXISTS wa_event_account_state_idx
    ON wa_event (account_id, state, received_at)
    WHERE account_id IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('wa_event')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE wa_event ENABLE ROW LEVEL SECURITY;
        ALTER TABLE wa_event FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS wa_event_tenant_isolation ON wa_event;
        CREATE POLICY wa_event_tenant_isolation ON wa_event
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE wa_event IS
    'WS-WB WB-1a: one row for each inbound event of an org WhatsApp number. '
    'Keys, a kind, a state and times only, never a message text. Only '
    'gateway/routes/whatsapp/org_events.py writes it. whatsapp_bots.md §6.4.';

COMMIT;
