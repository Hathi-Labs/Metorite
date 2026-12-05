-- ============================================================================
-- 630_email_outlook_stub_rows_repair.sql — delete the empty Outlook stub rows
-- that have a real twin (task 5248, WS-17)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md (dated header, task 5248).
--   R5 · R6 · R8.
--
-- What: deletes each row of `email_messages` that meets EVERY condition:
--   1. its mailbox is a Microsoft mailbox (`email_accounts.provider`);
--   2. `received_at` IS NULL;
--   3. `subject` = '(no subject)', the default of the Outlook parse when the
--      Graph item has no `subject` key;
--   4. the sender is empty: no address and no name;
--   5. `body_text`, `body_html` and `snippet` are empty or NULL;
--   6. `internet_message_id` IS NULL;
--   7. `provider_message_id` holds '/' or '+' (the EWS alphabet);
--   8. a TWIN exists: a row of the same mailbox and the same folder whose
--      `provider_message_id` is translate(id, '/+', '-_'), and that has a
--      `received_at`;
--   9. no row points at it: no foreign key that references
--      `email_messages(id)`, and none of the six links with no foreign key
--      that the DO block lists (contacts, Reply Zero, rule patterns,
--      calendar invites, the send log, and `pm_tasks.origin->>'email_id'`).
--      Each of those tables has a tenant-only policy, so the bound pass sees
--      each link of its tenant.
--
-- Why: the Outlook sync stored a Graph item with no receivedDateTime and no
--   internetMessageId as a row with no date. The list sorts `received_at
--   DESC`, so the row came first and showed the time "now". "Load from
--   provider" then got 400, because Graph does not take an id with '/'. The
--   code fix (`outlook.partial_item_reason`, `persist._update_known_state`)
--   stops new rows. This file removes the old ones.
--
-- A row with NO twin stays. The file cannot prove that such a row is a copy,
--   and a delete is one-way. Such a row has no date, so the list fix of task
--   5254 sorts it last. The NOTICE counts the kept rows, so the owner can
--   decide later.
--
-- R6, the order of a deploy: this file runs BEFORE the new code starts, and
--   `scripts/apply_migrations.sh` applies it ONCE (the ledger skips a file
--   that it recorded with the same checksum). So the old sync can still write
--   a stub in the gap before the restart, and no later deploy deletes it. The
--   new code never deletes such a stub either: it only refuses to add one.
--   What the gap leaves: at most the stubs of one or two old sync cycles. They
--   show the same harm as before (first in the list, a 400 on load). To clear
--   them, an operator runs this file once more by hand after the restart, for
--   example `psql -f` on the box. The file is idempotent, so that is safe.
--
-- Idempotent: a second run finds no row that meets every condition, and it
--   deletes nothing. Expand only: no column and no constraint changes.
--
-- ── FORCE RLS ───────────────────────────────────────────────────────────────
--
-- `email_messages` carries FORCE ROW LEVEL SECURITY, so the owner of the
-- table sees no row with no tenant bound (Cloud SQL). The file runs the
-- delete once with no tenant bound, for a database with no policy yet, and
-- then once for each organization with a local `set_config('app.tenant_id',
-- ...)`, as 297 does. `organization` has no policy, so the loop reads it.
--
-- No new table, so `test_tenant_coverage.py` changes nothing.
--
-- Depends on: 17_email_accounts.sql (email_messages), 89 (internet_message_id).
-- Pinned by: tests/unit/test_email_outlook_stub_rows.py (R8).
-- ============================================================================

SET lock_timeout = '5s';

DO $$
DECLARE
    org uuid;
    links text := '';
    fk record;
    soft record;
    col_type text;
    stub text;
    del text;
    kept text;
    n bigint;
    total bigint := 0;
    left_rows bigint := 0;
BEGIN
    -- Each single-column foreign key that references email_messages(id).
    FOR fk IN
        SELECT cl.relname AS tab, att.attname AS col
          FROM pg_constraint c
          JOIN pg_class cl ON cl.oid = c.conrelid
          JOIN pg_attribute att
            ON att.attrelid = c.conrelid AND att.attnum = c.conkey[1]
         WHERE c.contype = 'f'
           AND c.confrelid = 'email_messages'::regclass
           AND array_length(c.conkey, 1) = 1
    LOOP
        links := links || format(
            ' AND NOT EXISTS (SELECT 1 FROM %I l WHERE l.%I = m.id)',
            fk.tab, fk.col);
    END LOOP;
    -- The links with no foreign key. Each holds OUR id (email_messages.id),
    -- never the provider id. A table or a column that is absent is skipped.
    --   email_contacts.source_message_id  UUID  (119, the signature source)
    --   email_thread_status.last_message_id UUID (27, Reply Zero)
    --   email_rule_patterns.message_id    UUID  (31, a learned pattern)
    --   calendar_entries.mail_message_id  UUID  (603, the mail of an invite)
    --   email_send_log.draft_id           UUID  (296, the sent draft)
    --   pm_tasks.origin->>'email_id'      text  (211, capture_email.py writes
    --                                            str(email.id))
    FOR soft IN
        SELECT * FROM (VALUES
            ('email_contacts', 'source_message_id'),
            ('email_thread_status', 'last_message_id'),
            ('email_rule_patterns', 'message_id'),
            ('calendar_entries', 'mail_message_id'),
            ('email_send_log', 'draft_id')) v(tab, col)
    LOOP
        SELECT data_type INTO col_type FROM information_schema.columns
         WHERE table_schema = 'public'
           AND table_name = soft.tab AND column_name = soft.col;
        IF col_type = 'uuid' THEN
            links := links || format(
                ' AND NOT EXISTS (SELECT 1 FROM %I l WHERE l.%I = m.id)',
                soft.tab, soft.col);
        ELSIF col_type IS NOT NULL THEN
            links := links || format(
                ' AND NOT EXISTS (SELECT 1 FROM %I l WHERE l.%I::text = m.id::text)',
                soft.tab, soft.col);
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'pm_tasks'
                  AND column_name = 'origin' AND data_type = 'jsonb') THEN
        links := links || ' AND NOT EXISTS (SELECT 1 FROM pm_tasks l'
                       || ' WHERE l.origin IS NOT NULL'
                       || ' AND l.origin->>''email_id'' = m.id::text)';
    END IF;

    -- Conditions 1 to 7.
    stub := $q$
        FROM email_messages m
        JOIN email_accounts a ON a.id = m.account_id
       WHERE a.provider = 'microsoft'
         AND m.received_at IS NULL
         AND m.subject = '(no subject)'
         AND COALESCE(m.from_address->>'email', '') = ''
         AND COALESCE(m.from_address->>'name', '') = ''
         AND COALESCE(m.body_text, '') = ''
         AND COALESCE(m.body_html, '') = ''
         AND COALESCE(m.snippet, '') = ''
         AND m.internet_message_id IS NULL
         AND (strpos(m.provider_message_id, '/') > 0
              OR strpos(m.provider_message_id, '+') > 0)
    $q$;
    -- Conditions 8 and 9.
    del := 'DELETE FROM email_messages d WHERE d.id IN (SELECT m.id ' || stub
        || $q$ AND EXISTS (
               SELECT 1 FROM email_messages t
                WHERE t.account_id = m.account_id
                  AND t.folder = m.folder
                  AND t.provider_message_id
                      = translate(m.provider_message_id, '/+', '-_')
                  AND t.received_at IS NOT NULL)$q$
        || links || ')';
    kept := 'SELECT count(*) ' || stub;

    -- No tenant bound: a database with no policy on the table.
    EXECUTE del;
    GET DIAGNOSTICS n = ROW_COUNT;
    total := total + n;

    IF EXISTS (SELECT 1 FROM pg_class
                WHERE oid = 'email_messages'::regclass AND relrowsecurity) THEN
        FOR org IN SELECT id FROM organization LOOP
            PERFORM set_config('app.tenant_id', org::text, true);
            EXECUTE del;
            GET DIAGNOSTICS n = ROW_COUNT;
            total := total + n;
            -- A role that bypasses RLS sees every tenant, so count only
            -- the bound one.
            EXECUTE kept || ' AND m.organization_id = $1' INTO n USING org;
            left_rows := left_rows + n;
        END LOOP;
        PERFORM set_config('app.tenant_id', '', true);
    ELSE
        EXECUTE kept INTO left_rows;
    END IF;

    RAISE NOTICE '630: deleted % Outlook stub row(s) with a twin; % stub row(s) with no twin or with a link stay',
        total, left_rows;
END $$;
