-- ============================================================================
-- 627_email_outlook_stub_rows_repair.sql — delete the empty Outlook stub rows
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
--      `email_messages(id)`, and no `email_contacts.source_message_id` or
--      `email_thread_status.last_message_id`.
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
-- R6, the order of a deploy: this file runs BEFORE the new code starts. The
--   old sync can still write a stub in the short gap. Each deploy runs every
--   migration again, so the next deploy deletes such a stub. A stub of the gap
--   does no harm before then: it is the same kind of row that this file
--   deletes now. The new code writes none.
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
    -- Two links with no foreign key.
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_name = 'email_contacts'
                  AND column_name = 'source_message_id') THEN
        links := links || ' AND NOT EXISTS (SELECT 1 FROM email_contacts l'
                       || ' WHERE l.source_message_id::text = m.id::text)';
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_name = 'email_thread_status'
                  AND column_name = 'last_message_id') THEN
        links := links || ' AND NOT EXISTS (SELECT 1 FROM email_thread_status l'
                       || ' WHERE l.last_message_id::text = m.id::text)';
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

    RAISE NOTICE '627: deleted % Outlook stub row(s) with a twin; % stub row(s) with no twin or with a link stay',
        total, left_rows;
END $$;
