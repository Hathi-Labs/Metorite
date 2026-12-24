-- ============================================================================
-- 793_email_messages_not_empty_shell_check.sql - the database refuses an
-- empty mail row (DIG-7a, Metorite task 5258, epic 5250)
-- ============================================================================
-- Spec: project-docs/specs/email_app_master_plan.md §24.4 (DIG-7), §24.9c
--   and §24.14. R1 · R5 · R6 · R8.
--
-- R1: booked 647 for task 5258 on 2026-12-06 (641, then 645; both clashed). Main took
--   647 for team_channels, so lane-finish-a moved it to 678, then 684 on 2026-12-10, then 787 on 2026-12-17 (main held 784), above
--   it. PR 3918 merged as 787 and PR 4720 reverted it before production applied it. It is 793 since 2026-12-22, above
--   main's highest at each step, from the box ledger. Check the
--   number again at merge (scripts/premerge.sh).
--
-- What: one CHECK constraint on `email_messages`,
--   `email_messages_not_empty_shell`, added NOT VALID. A row passes when ONE
--   of these is true:
--     received_at is set, or internet_message_id, the sender address, the
--     subject (other than '' and '(no subject)'), body_text, body_html or
--     snippet holds a value, or a To, Cc or Bcc entry has an address, or
--     has_attachments is true, or the id has the EWS form (exemption E).
--
-- Never stricter than the seam: `persist.refusal_class` is the one
--   definition of an empty shell (DIG-1). This CHECK must keep each row that
--   the seam keeps, so each term reads one term of that predicate. Each term
--   has a COALESCE, because a CHECK passes on a NULL result and a bare NULL
--   would hide a term. A recipient whose address is not a string passes, so
--   the CHECK is weaker than the seam there. That is allowed.
--   `persist._message_params` binds has_attachments as
--   `bool(msg.has_attachments or msg.attachments)`, so a mail with only an
--   attachment list passes the CHECK as it passes the seam.
--
-- (a) Exemption E: `strpos(provider_message_id, ':') = 0 AND
--   provider_message_id ~ '[/+]'`. Postgres checks a NOT VALID CHECK on each
--   later INSERT and UPDATE of a row. A CHECK cannot tell an INSERT from an
--   UPDATE, and Postgres checks the whole new row even when the UPDATE
--   changed only an unrelated column. On production, 8 Microsoft stub rows
--   with no twin stay after 634 (task 5289, read 2026-12-06 06:36 UTC). Each
--   has no date and an id with '/' or '+'. `persist._update_known_state`
--   writes is_read and is_flagged on such a row. Without E, the sync of that
--   mailbox would fail on each cycle. E is weaker than the seam, which is
--   allowed. An IMAP id `<mailbox>:<uid>` holds a ':', so the CHECK still
--   holds for each IMAP row. E opens no insert path: the Outlook parse marks
--   an item with such an id `update_only` (task 5248), and
--   `persist.upsert_message` never inserts it.
--
-- (b) ON CONFLICT: `INSERT ... ON CONFLICT` checks the proposed row before
--   the conflict test. So an insert of a shell with DO NOTHING also raises.
--   That is safe, because DIG-1 refuses a shell before any SQL. The drafting
--   upsert (`drafting._upsert_local_draft`) writes received_at = now() on
--   insert and on update, so its rows always pass.
--
-- (c) No VALIDATE here. Migration B (DIG-7b, task 5393) validates, after a
--   production read shows 0 rows outside E. Before this file merges, a
--   person allowed on production runs the read of §24.14 and finds no row
--   outside E that has a link (the merge gate of §24.9c). The repair (e)
--   deletes each such row with no link at deploy.
--
-- (e) The repair (gate of 2026-12-06 09:20 UTC). The production read found
--   1 Microsoft row outside E: inbox, no date, "(no subject)", nothing else,
--   and a Graph id with no '/' or '+'. Each later UPDATE of that row would
--   fail on the CHECK, so the sync of its mailbox would stop. The file first
--   deletes each row that fails the whole CHECK body and is outside E. Such a
--   row holds no date, no sender, no subject, no body, no recipient and no
--   attachment, so it holds no data. An Outlook delta may not list the
--   item again, so the row may not come back. The row held nothing, so the
--   delete loses no data. A row that another row points at stays,
--   as in 634: each single-column foreign key to `email_messages(id)`, the
--   soft links that 634 lists, and `pm_tasks.origin->>'email_id'`. The NOTICE
--   names the deleted count and the count that stays. A row that stays
--   still fails the gate read, so the merge gate still sees it.
--   The delete runs once with no tenant bound, then once for each
--   organization, as 634 does, so it works under FORCE RLS.
--   ⚠️ The delete is one way (R6). Before production applies this file,
--   confirm that the pre-migration backup completed (CLAUDE.md §3a rule 1).
--
-- (d) Expand only (R6), apart from (e). ADD CONSTRAINT ... NOT VALID changes only the
--   catalog and reads no row. It takes ACCESS EXCLUSIVE on `email_messages`
--   for that catalog write only. Each sync writes this table, so the file
--   sets lock_timeout first. On a lock timeout the runner tries the whole
--   file again. The old gateway writes no shell (DIG-1), so old code meets
--   the new schema with no error.
--   Idempotent: the CHECK is added only while `pg_constraint` lacks its name
--   on this table, and a second run of (e) finds no row to delete. A second
--   run changes nothing.
--
-- Tenancy (R5): `email_messages` is tenant-scoped, with FORCE RLS and the
--   generated policies. A CHECK changes neither. So this file adds no table,
--   no policy, no grant and no `gen_tenant_migration.EXEMPT` row.
--
-- Depends on: 17_email_accounts.sql (the table), 89 (internet_message_id).
-- Pinned by: tests/unit/test_email_messages_shell_check_r8.py (R8), which
--   finds this file by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

-- (e) The repair: delete each row with no link that fails the whole CHECK
-- body and is outside E.
DO $dig7a_repair$
DECLARE
    org uuid;
    links text := '';
    fk record;
    soft record;
    col_type text;
    shell text;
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
    -- The links with no foreign key, as 634 lists them. A table or a column
    -- that is absent is skipped.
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

    -- The rows that the CHECK below refuses: each term but E is false (no
    -- term but E can be NULL), and E is FALSE. A NULL E makes the CHECK
    -- pass, so such a row stays, as the gate read of §24.14 counts it.
    shell := $q$
        FROM email_messages m
       WHERE (    m.received_at IS NOT NULL
               OR COALESCE(m.internet_message_id, '') <> ''
               OR COALESCE(m.from_address->>'email', '') <> ''
               OR COALESCE(m.subject, '') NOT IN ('', '(no subject)')
               OR COALESCE(m.body_text, '') <> ''
               OR COALESCE(m.body_html, '') <> ''
               OR COALESCE(m.snippet, '') <> ''
               OR COALESCE(m.to_addresses,  '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
               OR COALESCE(m.cc_addresses,  '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
               OR COALESCE(m.bcc_addresses, '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
               OR COALESCE(m.has_attachments, false)) IS NOT TRUE
         AND (strpos(m.provider_message_id, ':') = 0
              AND m.provider_message_id ~ '[/+]') IS FALSE
    $q$;
    del := 'DELETE FROM email_messages d WHERE d.id IN (SELECT m.id ' || shell
        || links || ')';
    kept := 'SELECT count(*) ' || shell;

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

    RAISE NOTICE '793: deleted % empty shell row(s) outside E with no link; % such row(s) with a link stay',
        total, left_rows;
END $dig7a_repair$;

DO $dig7a$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conrelid = 'email_messages'::regclass
                      AND conname = 'email_messages_not_empty_shell') THEN
        ALTER TABLE email_messages ADD CONSTRAINT email_messages_not_empty_shell CHECK (
               received_at IS NOT NULL
            OR COALESCE(internet_message_id, '') <> ''
            OR COALESCE(from_address->>'email', '') <> ''
            OR COALESCE(subject, '') NOT IN ('', '(no subject)')
            OR COALESCE(body_text, '') <> ''
            OR COALESCE(body_html, '') <> ''
            OR COALESCE(snippet, '') <> ''
            OR COALESCE(to_addresses,  '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
            OR COALESCE(cc_addresses,  '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
            OR COALESCE(bcc_addresses, '[]'::jsonb) @? '$[*].email ? (@.type() != "string" || @ != "")'
            OR COALESCE(has_attachments, false)
            OR (strpos(provider_message_id, ':') = 0 AND provider_message_id ~ '[/+]')
        ) NOT VALID;
    END IF;
END $dig7a$;
