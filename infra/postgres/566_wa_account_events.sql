-- ============================================================================
-- 566_wa_account_events.sql — the account events of an org WhatsApp number:
-- the state columns with their event times, the contact identity without a
-- phone, and the resolver of an org number by its WhatsApp Business Account.
--
-- What:
--   1. `wa_accounts.account_state` and `account_state_at`, and
--      `wa_accounts.quality_event` and `quality_event_at`. Each state keeps
--      the time of its event, so an older event changes no newer state. The
--      CHECK `wa_accounts_account_state` holds the words of the state.
--   2. `wa_templates.meta_status_at`, the time of the event that last set
--      `meta_status`.
--   3. `wa_contacts.crm_contact_id` (UUID, NULL) and `provider_user_id`
--      (TEXT, NULL). `phone_number` loses its NOT NULL. The CHECK
--      `wa_contacts_identity` holds a phone number or a user id on each row.
--      `UNIQUE (account_id, provider_user_id)` keeps one row for each user id.
--   4. `wa_org_accounts_for_waba_id(text)`, a SECURITY DEFINER lookup that
--      returns `(account_id, organization_id)` of each VERIFIED org row of a
--      WhatsApp Business Account, across every tenant.
-- Why:  WS-WB WB-1b (task 4634), spec project-docs/specs/whatsapp_bots.md
--       §6.2, §6.3, §9.7 and §14.3.
--
-- ── The resolver (step 4) ──────────────────────────────────────────────────
--
-- An account event of Meta names no phone number id, only the account id
-- (`entry.id`). The webhook has no session and no tenant, so it cannot read
-- `wa_accounts` bound. This lookup gives the answer, and the webhook binds it.
--
--   * It reads only rows with `owner_kind = 'org'`, `provider = 'cloud_api'`
--     and `waba_verified_at` set. Only the org connect of
--     `gateway/routes/whatsapp/org_numbers.py` sets `waba_verified_at`, after
--     Meta lists the number under the account id, under a global advisory
--     lock on the account id. A member row stores the account id from the
--     request body with no check (M19), so a member row is never an answer.
--   * It returns every row. The webhook applies an event only when the rows
--     name exactly one org, and it drops the event with a log line otherwise.
--   * It follows the rules of 550 (`550_acb_definer_lookups.sql`): `acb_definer`
--     owns it, the guard holds the policy term of 550, the search path is
--     fixed and every name is qualified. `wa_accounts` already has the policy
--     `wa_accounts_definer_read` of 550, so this file adds no policy and no
--     table grant.
--   * EXECUTE goes to `acb_app`, and to the role that runs this file WITH
--     GRANT OPTION (550 step 8). It is revoked from PUBLIC and from the three
--     Supabase roles.
--   * plpgsql, not LANGUAGE sql: the ladder runs before `generated/`, so
--     `wa_accounts.organization_id` does not exist yet on a fresh ladder.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Every new column is nullable with no default, so Postgres rewrites no
--     row. DROP NOT NULL widens a column.
--   * Old code writes a phone number on each `wa_contacts` INSERT, and no old
--     code writes the new columns. So each CHECK passes on each row that old
--     code writes, and the file validates each CHECK after NOT VALID.
--   * The UNIQUE constraint indexes a column that is NULL on each old row, so
--     no old row can break it.
--   * `crm_contact_id` has no foreign key, as `calendar_entries.crm_contact_id`
--     (331) has none. A foreign key would lock `crm_contacts` too. The writer
--     of the link (O5) checks the org of the contact.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, each constraint only while
--   `pg_constraint` lacks its name, CREATE OR REPLACE FUNCTION, and an ALTER
--   OWNER only when another role owns the function (a restore with
--   `--no-owner`). A second run changes nothing.
-- Never wait for the lock: each ALTER TABLE takes ACCESS EXCLUSIVE, so the
--   file sets `lock_timeout` first.
-- Depends on: 102_whatsapp.sql, 103_whatsapp_templates.sql,
--   112_whatsapp_provider.sql, 550_acb_definer_lookups.sql (`acb_definer` and
--   the policy on `wa_accounts`), 562_wa_org_numbers_event_ledger.sql
--   (`owner_kind`, `waba_verified_at`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_wa_account_events_r8.py (R8, finds this file by
--   CONTENT), tests/unit/test_definer_lookups.py and
--   tests/unit/test_definer_lookups_r8.py (the rules of 550).
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1 to 3. The columns ─────────────────────────────────────────────────────

BEGIN;

ALTER TABLE wa_accounts ADD COLUMN IF NOT EXISTS account_state TEXT;
ALTER TABLE wa_accounts ADD COLUMN IF NOT EXISTS account_state_at TIMESTAMPTZ;
ALTER TABLE wa_accounts ADD COLUMN IF NOT EXISTS quality_event TEXT;
ALTER TABLE wa_accounts ADD COLUMN IF NOT EXISTS quality_event_at TIMESTAMPTZ;

ALTER TABLE wa_templates ADD COLUMN IF NOT EXISTS meta_status_at TIMESTAMPTZ;

ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS crm_contact_id UUID;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS provider_user_id TEXT;
ALTER TABLE wa_contacts ALTER COLUMN phone_number DROP NOT NULL;

DO $wa_account_events$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_accounts_account_state') THEN
        ALTER TABLE wa_accounts
            ADD CONSTRAINT wa_accounts_account_state
            CHECK (account_state IS NULL OR account_state IN (
                'active', 'restricted', 'scheduled_for_disable', 'disabled',
                'deleted', 'offboarded', 'disconnected'))
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_accounts_quality_event_length') THEN
        ALTER TABLE wa_accounts
            ADD CONSTRAINT wa_accounts_quality_event_length
            CHECK (quality_event IS NULL
                   OR char_length(quality_event) BETWEEN 1 AND 64)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_contacts_identity') THEN
        ALTER TABLE wa_contacts
            ADD CONSTRAINT wa_contacts_identity
            CHECK (phone_number IS NOT NULL OR provider_user_id IS NOT NULL)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_contacts_provider_user_id_length') THEN
        ALTER TABLE wa_contacts
            ADD CONSTRAINT wa_contacts_provider_user_id_length
            CHECK (provider_user_id IS NULL
                   OR char_length(provider_user_id) BETWEEN 1 AND 128)
            NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_contacts_account_provider_user_id') THEN
        ALTER TABLE wa_contacts
            ADD CONSTRAINT wa_contacts_account_provider_user_id
            UNIQUE (account_id, provider_user_id);
    END IF;
END
$wa_account_events$;

ALTER TABLE wa_accounts VALIDATE CONSTRAINT wa_accounts_account_state;
ALTER TABLE wa_accounts VALIDATE CONSTRAINT wa_accounts_quality_event_length;
ALTER TABLE wa_contacts VALIDATE CONSTRAINT wa_contacts_identity;
ALTER TABLE wa_contacts VALIDATE CONSTRAINT wa_contacts_provider_user_id_length;

COMMENT ON COLUMN wa_accounts.account_state IS
    'WS-WB WB-1b: the state of an org number from Meta''s account_update. '
    'NULL means that no event came since the connect. A connect keeps a '
    'state that is not a lapse, such as a ban. whatsapp_bots.md §14.3.';
COMMENT ON COLUMN wa_accounts.account_state_at IS
    'WS-WB WB-1b: the time of the event that set account_state, or of the '
    'connect that reset it to NULL. Only a newer event changes the state.';
COMMENT ON COLUMN wa_accounts.quality_event IS
    'WS-WB WB-1b: the last event of phone_number_quality_update, as Meta '
    'wrote it.';
COMMENT ON COLUMN wa_accounts.quality_event_at IS
    'WS-WB WB-1b: the time of the event that set quality_event.';
COMMENT ON COLUMN wa_templates.meta_status_at IS
    'WS-WB WB-1b: the time of the message_template_status_update event that '
    'last set meta_status. NULL for a status that no event set.';
COMMENT ON COLUMN wa_contacts.crm_contact_id IS
    'WS-WB WB-1b: the one CRM contact of this identity, or NULL. No foreign '
    'key; the writer checks the org. whatsapp_bots.md §6.3.';
COMMENT ON COLUMN wa_contacts.provider_user_id IS
    'WS-WB WB-1b: the business-scoped user id of Meta, for a contact that '
    'shows no phone number. UNIQUE for each account.';

COMMIT;

-- ── 4. The resolver, in the steps of 550 ────────────────────────────────────

BEGIN;

GRANT CREATE ON SCHEMA public TO acb_definer;

-- A restore with `--no-owner` gives the function to the role that restores.
-- The CREATE OR REPLACE below runs as acb_definer, so acb_definer must own it.
DO $owner$
BEGIN
    IF pg_catalog.to_regprocedure('public.wa_org_accounts_for_waba_id(text)') IS NOT NULL
       AND (SELECT pg_catalog.pg_get_userbyid(p.proowner) FROM pg_catalog.pg_proc p
             WHERE p.oid = pg_catalog.to_regprocedure(
                     'public.wa_org_accounts_for_waba_id(text)')) <> 'acb_definer' THEN
        ALTER FUNCTION public.wa_org_accounts_for_waba_id(text) OWNER TO acb_definer;
    END IF;
END
$owner$;

SELECT pg_catalog.set_config('acb.m564_owner', current_user, true);

SET ROLE acb_definer;

CREATE OR REPLACE FUNCTION public.wa_org_accounts_for_waba_id(p_waba_id text)
 RETURNS TABLE(account_id uuid, organization_id uuid)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'pg_temp'
AS $function$
#variable_conflict use_column
DECLARE
    sees_all boolean;
BEGIN
    IF p_waba_id IS NULL OR p_waba_id = '' THEN
        RETURN;
    END IF;

    -- current_user is the OWNER inside a DEFINER function. A table with no
    -- RLS shows every row to it. A table with RLS shows every row only to a
    -- superuser or a BYPASSRLS owner.
    SELECT r.rolsuper OR r.rolbypassrls
            OR NOT (c.relrowsecurity OR c.relforcerowsecurity)
            -- 550 (AROH-1c): or a permissive SELECT policy USING (true) for
            -- this owner on this table (acb_definer, with no bypass).
            OR EXISTS (SELECT 1 FROM pg_catalog.pg_policy p
                        WHERE p.polrelid = c.oid
                          AND p.polpermissive
                          AND p.polcmd IN ('r', '*')
                          AND r.oid = ANY (p.polroles)
                          AND pg_catalog.pg_get_expr(p.polqual, p.polrelid) = 'true')
      INTO sees_all
      FROM pg_catalog.pg_roles r, pg_catalog.pg_class c
     WHERE r.rolname = current_user
       AND c.oid = 'public.wa_accounts'::pg_catalog.regclass;

    IF NOT COALESCE(sees_all, false) THEN
        RAISE WARNING
            'wa_org_accounts_for_waba_id: the owner % cannot see through '
            'row level security on wa_accounts, so no account resolves',
            current_user;
        RETURN;
    END IF;

    RETURN QUERY
        SELECT a.id, a.organization_id
          FROM public.wa_accounts a
         WHERE a.waba_id = p_waba_id
           AND a.owner_kind = 'org'
           AND a.provider = 'cloud_api'
           AND a.waba_verified_at IS NOT NULL
         ORDER BY a.id;
END
$function$;

COMMENT ON FUNCTION public.wa_org_accounts_for_waba_id(text) IS
    'WS-WB WB-1b: the verified org numbers of a WhatsApp Business Account and '
    'their tenants, across every tenant. Member rows and unverified rows never '
    'answer. No row when the owner cannot see through RLS. whatsapp_bots.md §9.7.';

REVOKE ALL ON FUNCTION public.wa_org_accounts_for_waba_id(text) FROM PUBLIC;

DO $grants$
DECLARE
    r text;
BEGIN
    -- Supabase's default privileges hand every new function to these roles.
    FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
        IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = r) THEN
            EXECUTE pg_catalog.format(
                'REVOKE ALL ON FUNCTION '
                'public.wa_org_accounts_for_waba_id(text) FROM %I', r);
        END IF;
    END LOOP;
    -- The application role of saas_multitenancy_handover.md §H3.
    IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'acb_app') THEN
        GRANT EXECUTE ON FUNCTION public.wa_org_accounts_for_waba_id(text)
            TO acb_app;
    END IF;
    -- The role that runs the ladder may grant it on, as 550 step 8 allows.
    EXECUTE pg_catalog.format(
        'GRANT EXECUTE ON FUNCTION public.wa_org_accounts_for_waba_id(text) '
        'TO %I WITH GRANT OPTION',
        pg_catalog.current_setting('acb.m564_owner'));
END
$grants$;

RESET ROLE;

-- acb_definer keeps no CREATE on the schema.
REVOKE CREATE ON SCHEMA public FROM acb_definer;

COMMIT;
