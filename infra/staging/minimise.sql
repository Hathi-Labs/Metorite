-- ════════════════════════════════════════════════════════════════════════════
-- Reduce a restored copy of production to the organizations staging may hold.
-- WS-38 T-9, project-docs/specs/staging_and_daily_release.md §3 and §5.10.
--
-- Run it as a SUPERUSER on a THROWAWAY database that holds a restore of the
-- production dump, never on a live one:
--
--   psql -v ON_ERROR_STOP=1 -v keep_slugs=default,fracktalworks,hathi-labs-llp \
--        -d verify -f infra/staging/minimise.sql
--
-- `scripts/staging_export.sh` runs it inside the nightly verify container on the
-- production box, so the full copy never leaves that box (parent spec §3.4,
-- clause 1). Only the reduced dump travels to the staging box.
--
-- WHAT IT DOES, in one transaction:
--   1. Refuses unless every slug in keep_slugs names an organization.
--   2. Refuses when a public table has no organization_id and is not in the
--      reviewed list below. A new table must be classified here before staging
--      can take a copy. That is the fence for the next table someone adds.
--   3. Deletes every row of every other organization, in every org-scoped
--      table. A customer that is not on the list leaves NOTHING behind.
--   4. Keeps an identity only for a member of a kept organization.
--   5. Blanks every credential, in the kept organizations too. Staging holds
--      no production secret, so the ciphertext would only be dead weight.
--      It also blanks each member's assistant profile (WS-63 PZ-9), and it
--      deletes every web push subscription (WS-66 RE-9b). It blanks the
--      plugin auth (in both columns that hold it) and the hashes of the
--      WhatsApp link and reply codes. It closes each open WhatsApp act (LD-8c).
--      It blanks the file name and the media id of each message to the bot (FILES-5a).
--      It deletes the messages, the imports and the readers of each team
--      chat (TC-2a).
--      It deletes the company details of each organization, which hold a bank
--      account (OI-6a). It empties the change log of projects (LOG-3).
--      It blanks the token of each public form and page, and it deletes the
--      signature images and the webhook addresses of mail rules (task 7111).
--      It takes each web address, and each key of a web step, out of the
--      workflows, their versions and their modules. It empties each run and
--      closes the open ones (task 7502).
--   6. Refuses when any credential-shaped column still holds a value. A new
--      credential column fails the export until it is blanked here.
--      `reviewed` below names the three columns that may hold a safe value.
--      A test reads each column of the schema, so a new one goes red before
--      the nightly export stops (test_staging_minimise_r8.py, task 7111).
--   7. Refuses when any JSON value looks like a live token (a bearer header,
--      an `sk-` key, a GitHub or Slack token, an AWS key, a private key).
--
-- FK triggers are off for the transaction (session_replication_role), because
-- the deletes run table by table in no dependency order. Rows of a kept
-- organization reference only rows of that organization, so nothing they need
-- is deleted.
-- ════════════════════════════════════════════════════════════════════════════

\set ON_ERROR_STOP on
BEGIN;
SET LOCAL session_replication_role = replica;
SELECT set_config('staging.keep_slugs', :'keep_slugs', true);

-- The JSON of a workflow with no web address and no key (task 7502). Step 5
-- calls it.
--   * A string keeps its text up to an http(s) address. The rest of it goes,
--     because a `{{ref}}` in the address can have spaces.
--   * `config` holds the settings of a step or a trigger. A setting keeps its
--     text only when its name is in `known`: a choice, an id, or the words that
--     a person reads, as one text or a list. Each other one keeps its shape and loses its text, and so
--     does a new one from its first day. That takes the arguments of each
--     action, also the ones that a changed step left behind.
--   * A variable loses its text too, and so does each value whose name reads
--     like a key. Lost text is '', but a value that is one `{{ref}}` stays.
--   * A web step keeps its method and gets an address that goes nowhere. The
--     runner strips each kind of white space from the name of the action, so
--     the name only has to be in the text.
--   * The sample answer of a step (`pin`) goes.
-- `mode` is plain, config or blank. The shape stays, so the workflow opens.
CREATE FUNCTION pg_temp.no_web_address(j jsonb, mode text DEFAULT 'plain') RETURNS jsonb
LANGUAGE plpgsql AS $fn$
DECLARE
  gone  constant text := 'https://removed.invalid';
  known constant text[] := ARRAY['action', 'agent', 'assignee', 'channel_id', 'connections',
    'cron', 'description', 'digest', 'event_type', 'kind', 'message', 'model', 'module_id',
    'module_name', 'op', 'package_id', 'record_id', 'refs', 'source', 'task_id', 'text',
    'timezone', 'title', 'value'];
  res   jsonb;
BEGIN
  CASE jsonb_typeof(j)
    WHEN 'string' THEN
      RETURN to_jsonb(CASE WHEN mode = 'blank' AND (j #>> '{}') !~ '^\{\{[^{}]*\}\}$' THEN ''
                           ELSE regexp_replace(j #>> '{}', 'https?://.*', gone, 'i') END);
    WHEN 'array' THEN
      SELECT jsonb_agg(pg_temp.no_web_address(v, mode) ORDER BY i) INTO res
        FROM jsonb_array_elements(j) WITH ORDINALITY AS e(v, i);
      RETURN coalesce(res, '[]');
    WHEN 'object' THEN
      SELECT jsonb_object_agg(regexp_replace(k, 'https?://.*', gone, 'i'), pg_temp.no_web_address(
               CASE WHEN k = 'data' AND (j ? 'id' OR j ? 'type') AND jsonb_typeof(v) = 'object'
                    THEN v - 'pin' ELSE v END,
               CASE WHEN mode = 'blank' OR k IN ('variables', 'args', 'assignments', 'inputs')
                      OR k ~* '(secret|passw|token|api.?key|auth|credential|header|cookie)'
                      OR (mode = 'config' AND (k <> ALL (known) OR jsonb_typeof(v) = 'object'))
                      OR (k = 'config' AND jsonb_typeof(v) <> 'object') THEN 'blank'
                    WHEN k = 'config' AND mode = 'plain' THEN 'config'
                    ELSE 'plain' END))
        INTO res FROM jsonb_each(j) AS e(k, v)
       WHERE k <> 'pin' OR NOT (j ? 'config' OR j ? 'label');
      IF (j ->> 'action') ~* 'http\.request' AND j ? 'args' THEN
        res := res || jsonb_build_object('args', jsonb_build_object('url', gone, 'method',
          CASE WHEN upper(j #>> '{args,method}') IN ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD')
               THEN j #>> '{args,method}' ELSE 'GET' END));
      END IF;
      RETURN coalesce(res, '{}');
    ELSE
      RETURN j;
  END CASE;
END
$fn$;

-- The same, and a value that is nested too deep to read goes as a whole. So one
-- such row does not stop the export.
CREATE FUNCTION pg_temp.safe_workflow_json(j jsonb, mode text) RETURNS jsonb
LANGUAGE plpgsql AS $fn$
BEGIN
  RETURN pg_temp.no_web_address(j,
    CASE WHEN mode = 'config' AND jsonb_typeof(j) <> 'object' THEN 'blank' ELSE mode END);
EXCEPTION WHEN statement_too_complex THEN
  RETURN CASE jsonb_typeof(j) WHEN 'array' THEN '[]'::jsonb ELSE '{}'::jsonb END;
END
$fn$;

DO $minimise$
DECLARE
  slugs   text[] := string_to_array(current_setting('staging.keep_slugs'), ',');
  kept    uuid[];
  t       record;
  bad     text;
  n       bigint;
  deleted bigint := 0;
  -- Tables with NO organization_id, each with its reviewed rule.
  --   organization          filtered by id (below)
  --   schema_migrations     kept: the ledger the pending migrations apply against
  --   feature_catalog       kept: product reference data, no person in it
  --   user_identity         filtered to the members of the kept organizations
  --   agent_client          emptied: OAuth client registrations of outside agents
  --   auth_email_otp_token  emptied: one-time sign-in codes
  --   failure_fingerprints, failure_daily, failure_config  emptied: the cross-tenant
  --                         tool failure counts and the internal org id (TOF-2b,
  --                         tool_failure_log.md §5.2). Staging holds no count of
  --                         another org.
  --   email_detached_purges emptied: purge records of deleted organizations,
  --                         with the email address of each mailbox owner
  global_ok text[] := ARRAY['organization', 'schema_migrations', 'feature_catalog',
                            'user_identity', 'agent_client', 'auth_email_otp_token',
                            'email_detached_purges', 'failure_fingerprints',
                            'failure_daily', 'failure_config'];
  -- Columns with a credential-shaped name that may hold a value, each with the
  -- test of a safe value (task 7111).
  --   agent_connection.credential  the KIND of the credential: a word, no secret
  --   crm_import_runs.headers      the column names of an import file, as a list.
  --                                An object would be HTTP headers. Step 7 reads it too.
  --   public_doors.token_hash      the hash of the row's own id, set in step 5
  reviewed jsonb := jsonb_build_object(
    'agent_connection.credential', $q$credential IN ('oauth', 'box')$q$,
    'crm_import_runs.headers', $q$jsonb_typeof(headers) = 'array'$q$,
    'public_doors.token_hash', $q$token_hash = encode(sha256(convert_to(id::text, 'UTF8')), 'hex')$q$);
BEGIN
  IF slugs IS NULL OR cardinality(slugs) = 0 OR slugs = ARRAY[''] THEN
    RAISE EXCEPTION 'keep_slugs is empty: refusing to export';
  END IF;
  SELECT array_agg(id) INTO kept FROM public.organization WHERE slug = ANY (slugs);
  IF kept IS NULL OR cardinality(kept) <> cardinality(slugs) THEN
    RAISE EXCEPTION 'keep_slugs names % slug(s), and % organization(s) match. Refusing.',
      cardinality(slugs), coalesce(cardinality(kept), 0);
  END IF;

  -- 2. Every table is classified, or nothing happens.
  SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO bad
    FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
   WHERE ns.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
     AND c.relname <> ALL (global_ok)
     AND NOT EXISTS (SELECT 1 FROM pg_attribute a
                      WHERE a.attrelid = c.oid AND a.attname = 'organization_id'
                        AND NOT a.attisdropped);
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'unclassified table(s) with no organization_id: %. Classify each in infra/staging/minimise.sql.', bad;
  END IF;

  -- The change log of projects (LOG-3, project_management_app.md §3.8a.6) holds
  -- the text of deleted work, private work too. No copy of it leaves production.
  -- It goes before the first delete, and again before step 6.
  TRUNCATE public.pm_change_log;

  -- 3. Every other organization's rows go, NULL-org rows included.
  FOR t IN
    SELECT c.relname
      FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
     WHERE ns.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
       AND EXISTS (SELECT 1 FROM pg_attribute a
                    WHERE a.attrelid = c.oid AND a.attname = 'organization_id'
                      AND NOT a.attisdropped)
     ORDER BY 1
  LOOP
    EXECUTE format(
      'DELETE FROM public.%I WHERE organization_id IS NULL OR organization_id::text <> ALL ($1)',
      t.relname) USING kept::text[];
    GET DIAGNOSTICS n = ROW_COUNT;
    deleted := deleted + n;
  END LOOP;
  DELETE FROM public.organization WHERE id <> ALL (kept);
  RAISE NOTICE 'staging minimise: % row(s) of other organizations deleted', deleted;

  -- 4. Identities of the kept members only.
  DELETE FROM public.user_identity ui
   WHERE NOT EXISTS (SELECT 1 FROM public.org_membership m WHERE m.user_id = ui.id)
     AND NOT EXISTS (SELECT 1 FROM public.app_user u WHERE lower(u.email) = lower(ui.email));

  -- 5. Credentials, in the kept organizations too.
  TRUNCATE public.agent_client, public.auth_email_otp_token, public.email_detached_purges,
           public.failure_fingerprints, public.failure_daily, public.failure_config;
  DELETE FROM public.agent_token;
  -- A sandbox run capability holds a token hash (SBX-2). The CHECK and the key refuse a blank, so delete the rows.
  DELETE FROM public.sandbox_capabilities;
  -- A local connector pairing holds two code hashes, and a link credential row a credential hash (LNK-2, 582).
  DELETE FROM public.connector_pairing;
  DELETE FROM public.connector_link_credential;
  DELETE FROM public.provider_keys;
  -- A push subscription is a device credential. Staging must not push to a real phone (WS-66 RE-9b).
  DELETE FROM public.push_subscriptions;
  UPDATE public.email_accounts          SET credentials_encrypted = '', webhook_client_state = NULL;
  UPDATE public.integration_connections SET credentials_encrypted = NULL;
  UPDATE public.task_accounts           SET credentials_encrypted = '', last_delta_token = NULL;
  UPDATE public.wa_accounts             SET credentials_encrypted = '', webhook_verify_token = NULL;
  UPDATE public.workflows               SET hook_token = NULL;
  -- The legacy plaintext MCP auth (gateway/connections/mcp.py clears it only
  -- when a server moves to the encrypted registry, one org at a time).
  UPDATE public.mcp_servers             SET headers = '{}'::jsonb, env_vars = '{}'::jsonb;
  -- An MCP server URL can hold a key, such as a Zoho key in the path
  -- (INT-SEC-1, integrations_console.md §3.4). No URL of an MCP server
  -- leaves: not the meta URL, not the OAuth resource, not the old row's URL.
  -- '' and not NULL: the check of mcp_servers needs a URL on an http-sse row.
  UPDATE public.integration_connections SET provider_meta = provider_meta - 'url' - 'resource'
   WHERE left(provider, 4) = 'mcp:';
  UPDATE public.mcp_servers             SET url = '' WHERE url IS NOT NULL;
  -- Names of env vars, not values. Blanked so that step 6 never stops the export on them.
  UPDATE public.custom_api_definitions  SET env_vars = '{}'::jsonb;
  -- The address that a mail rule calls. Such an address often holds its key
  -- (task 7111). Step 6 does not match the name `url`.
  UPDATE public.email_actions           SET url = NULL WHERE url IS NOT NULL;
  -- The same kind of address in a workflow (task 7502). First its history: what
  -- a run was told, what each step answered and each error text can hold a key.
  -- So a run keeps its row, its times and the status of each step. An open run
  -- and its pause close, so the copy never goes on with one.
  UPDATE public.workflow_runs
     SET workflow_name = regexp_replace(workflow_name, 'https?://.*', 'https://removed.invalid', 'i'),
         variables = '{}', trigger_payload = '{}', output = NULL,
         error = CASE WHEN error IS NOT NULL THEN 'removed' END,
         status = CASE WHEN status IN ('queued', 'running', 'paused') THEN 'cancelled' ELSE status END,
         node_results = CASE WHEN jsonb_typeof(node_results) = 'object' THEN coalesce((
           SELECT jsonb_object_agg(k, jsonb_build_object('status', v -> 'status'))
             FROM jsonb_each(node_results) AS e(k, v)), '{}') ELSE '{}' END;
  UPDATE public.workflow_run_pauses
     SET snapshot = '{}', resolved_at = coalesce(resolved_at, now()),
         status = CASE WHEN status = 'pending' THEN 'rejected' ELSE status END;
  -- Then the workflow, its versions and its triggers. The loop reads the schema,
  -- so a new JSON column of a workflow table is in it from its first day.
  FOR t IN
    SELECT c.relname, a.attname, format_type(a.atttypid, NULL) AS kind
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace ns ON ns.oid = c.relnamespace
     WHERE ns.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
       AND c.relname ~ '^workflow' AND c.relname <> 'workflow_modules'
       AND a.attnum > 0 AND NOT a.attisdropped
       AND a.attgenerated = '' AND a.atttypid IN ('jsonb'::regtype, 'json'::regtype)
  LOOP
    EXECUTE format('UPDATE public.%1$I SET %2$I = pg_temp.safe_workflow_json(%2$I::jsonb, %3$L)::%4$s'
                   ' WHERE %2$I IS NOT NULL',
                   t.relname, t.attname, CASE t.attname WHEN 'variables' THEN 'blank'
                                                        WHEN 'config' THEN 'config' ELSE 'plain' END, t.kind);
  END LOOP;
  -- A module is code and two JSON schemas. A schema names its fields, so only
  -- an address goes from it, up to the end of its JSON string. Code can build an
  -- address from parts, so a cut in it can leave the key, or break the code. So
  -- code that holds an address goes as a whole. A key that stands in the code
  -- with no address stays (staging_and_daily_release.md). The name is unique.
  UPDATE public.workflows
     SET name        = regexp_replace(name, 'https?://.*', 'https://removed.invalid', 'i'),
         description = regexp_replace(description, 'https?://.*', 'https://removed.invalid', 'i');
  UPDATE public.workflow_modules
     SET name          = CASE WHEN name ~* 'https?://' THEN 'removed ' || id ELSE name END,
         description   = regexp_replace(description, 'https?://.*', 'https://removed.invalid', 'i'),
         code          = CASE WHEN code ~* 'https?://' THEN E'def run(inputs):\n    return {}\n' ELSE code END,
         input_schema  = regexp_replace(input_schema::text, 'https?://([^"\\]|\\.)*', 'https://removed.invalid', 'gi')::jsonb,
         output_schema = regexp_replace(output_schema::text, 'https?://([^"\\]|\\.)*', 'https://removed.invalid', 'gi')::jsonb,
         provenance    = regexp_replace(provenance::text, 'https?://([^"\\]|\\.)*', 'https://removed.invalid', 'gi')::jsonb;
  -- The member's own words to the assistant (WS-63 PZ-9, personalization.md
  -- §7 point 5). No copy of the profile leaves production.
  UPDATE public.user_settings           SET assistant_profile = NULL;
  -- The auth of a plugin (14_plugins.sql). NOT NULL, so '{}' and not NULL.
  -- The install route writes the same object twice: `auth_config` holds
  -- manifest.auth, and `manifest` holds the whole manifest. So the `auth` key
  -- goes from `manifest` too. Step 6 does not read `manifest`.
  UPDATE public.plugins                 SET auth_config = '{}'::jsonb,
                                            manifest = manifest - 'auth';
  -- The hash of a WhatsApp link code (235). '' and not NULL: a pending row
  -- must hold a hash (CHECK whatsapp_member_links_pending_has_code). The
  -- lookup function refuses '', so no code matches it.
  UPDATE public.whatsapp_member_links   SET code_hash = '' WHERE code_hash IS NOT NULL;
  -- The hash of the reply code of an act (298). NULL and not '': its CHECK
  -- takes NULL or 64 hex characters only. A NULL hash makes an email act one
  -- that a plain Confirm answers, so each open act closes in the same
  -- UPDATE. `expired` is a closed state of 242, and the Confirm path reads
  -- only `pending`.
  UPDATE public.whatsapp_pending_acts   SET confirm_code_hash = NULL,
                                            state = CASE WHEN state IN ('pending', 'running')
                                                         THEN 'expired' ELSE state END;
  -- The name of a file that a member sent to the bot number, and the media id
  -- of Meta (FILES-5a, whatsapp_assistant_channel.md §20.2).
  UPDATE public.whatsapp_bot_messages   SET media = NULL WHERE media IS NOT NULL;
  -- The summary of a chat is the member's own words, shortened (WS-63 PZ-35,
  -- personalization.md §15.5). No copy of it leaves production.
  UPDATE public.chat_session            SET member_summary = NULL;
  -- The messages of a company's WhatsApp groups (TC-2a, team_chats.md §3), who
  -- may read them and who imported them. The copy goes to a developer's PC.
  -- What happened in one (TC-5a) goes too, with the marks of the members.
  -- So does the hash of each person whose messages an admin removed (TC-L3).
  DELETE FROM public.team_channel_forgotten_senders;
  DELETE FROM public.team_channel_insight_marks;
  DELETE FROM public.team_channel_insights;
  -- The photos and the files of a group (FILES-1a), and the keys of the ones
  -- that went. No trigger fires here (session_replication_role), and no object
  -- of the bucket goes.
  DELETE FROM public.team_channel_files;
  DELETE FROM public.team_channel_file_drops;
  -- Who tagged Mira in a group (FO-71b).
  DELETE FROM public.team_channel_tags;
  DELETE FROM public.team_channel_answers;
  DELETE FROM public.team_channel_participants;
  DELETE FROM public.team_chat_member_matches;
  DELETE FROM public.team_channel_messages;
  DELETE FROM public.team_channel_imports;
  DELETE FROM public.team_channel_readers;
  -- The linked WhatsApp device of an org, the links of its groups and the
  -- holes of the record (TC-WA-1, team_chats.md §7.12). A device row holds the
  -- JID of a company number.
  DELETE FROM public.team_channel_gaps;
  DELETE FROM public.team_chat_wa_links;
  DELETE FROM public.team_chat_wa_devices;

  -- The company details for documents hold a bank account and a UPI ID (OI-6a,
  -- organization_identity.md §4a). The copy goes to a developer's PC. Step 6 reads
  -- the names of columns, so it does not see a key of this table.
  DELETE FROM public.org_settings WHERE key = 'document_details';

  -- The public surfaces of a kept organization (task 7111). The token opens the
  -- live form or the live page on production, so it goes, with its hash. The
  -- rows stay, because a form that is not a draft must name its door. The hash
  -- is NOT NULL, unique and 64 hex characters, so each door gets the hash of
  -- its own id. No token gives that hash, because a token has 43 characters.
  UPDATE public.crm_forms               SET token = NULL WHERE token IS NOT NULL;
  -- The unsubscribe door of an organization goes: with no token, the copy could
  -- not make an unsubscribe link, and the next mail opens a new door.
  DELETE FROM public.public_doors WHERE kind = 'mail_optout';
  UPDATE public.public_doors            SET public_token = NULL,
                                            token_hash = encode(sha256(convert_to(id::text, 'UTF8')), 'hex');
  -- The logo and the photo in an email signature (task 7111). No foreign key
  -- points to a row. The public address of an image stays in the text of the
  -- signature and of each sent mail, and each recipient has it already.
  DELETE FROM public.email_signature_images;

  -- Again, so that a token in a logged text cannot stop step 7 (LOG-3).
  TRUNCATE public.pm_change_log;

  -- 6. Nothing credential-shaped is left. Counters (`*_tokens`, `token_cost`)
  --    are numbers, so the text and binary types alone are checked, by type
  --    OID: format_type would print `character varying(255)` and miss it.
  --    `^auth$` is a whole name, so `author_email` and `auth_config` do not
  --    match it. `token` is a part of a name, so `access_token`, `id_token`
  --    and `bot_token` match it (LD-8c).
  FOR t IN
    SELECT c.relname, a.attname
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace ns ON ns.oid = c.relnamespace
     WHERE ns.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
       AND a.attnum > 0 AND NOT a.attisdropped
       AND a.atttypid IN ('text'::regtype, 'bytea'::regtype, 'jsonb'::regtype,
                          'json'::regtype, 'varchar'::regtype, 'bpchar'::regtype)
       AND a.attname ~* '(secret|password|passwd|credential|private_key|encryption_key|api_?key|access_key|cookie|encrypted|cipher|token|client_state|^headers$|env_vars|^env$|p256dh|^auth$|code_hash)'
  LOOP
    -- Blank is '', an empty JSON object or array, or JSON null.
    -- `reviewed` names the one value that a column may keep. Any other value refuses.
    EXECUTE format('SELECT count(*) FROM public.%I WHERE %I IS NOT NULL AND %I::text NOT IN (%L, %L, %L, %L) AND NOT (%s)',
                   t.relname, t.attname, t.attname, '', '{}', '[]', 'null',
                   coalesce(reviewed ->> (t.relname || '.' || t.attname), 'false')) INTO n;
    IF n > 0 THEN
      RAISE EXCEPTION 'credential column %.% still holds % value(s). Blank it in infra/staging/minimise.sql.',
        t.relname, t.attname, n;
    END IF;
  END LOOP;

  -- 7. A name says little about a JSON column, so its VALUES are checked too:
  --    nothing that looks like a live token may leave. A hit names the column,
  --    and the export stops until the column is blanked above.
  --    `studio_draft_blobs.body` is TEXT, and it holds the code of an app. The
  --    full form of a revision holds the same code as JSON (STU-CAP-3).
  FOR t IN
    SELECT c.relname, a.attname
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace ns ON ns.oid = c.relnamespace
     WHERE ns.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition
       AND a.attnum > 0 AND NOT a.attisdropped
       AND (a.atttypid IN ('jsonb'::regtype, 'json'::regtype)
            OR (c.relname, a.attname) = ('studio_draft_blobs', 'body'))
  LOOP
    EXECUTE format(
      'SELECT count(*) FROM public.%I WHERE %I::text ~ %L', t.relname, t.attname,
      '(Bearer [A-Za-z0-9._~+/=-]{16,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,}|xox[abpr]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY)')
      INTO n;
    IF n > 0 THEN
      RAISE EXCEPTION 'Column %.% holds % value(s) shaped like a live token. Blank it in infra/staging/minimise.sql.',
        t.relname, t.attname, n;
    END IF;
  END LOOP;
END
$minimise$;

COMMIT;

SELECT 'staging minimise: kept ' || string_agg(slug, ', ' ORDER BY slug) AS result
  FROM public.organization;
