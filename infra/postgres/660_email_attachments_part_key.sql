-- ============================================================================
-- 660_email_attachments_part_key.sql - a stable dedupe key for the email
-- attachments, and the collapse of the Gmail copies (Metorite task 5779)
-- ============================================================================
-- Owner 2026-12-09: "attachments show up multiple times for the same files
--   on the email". Rung 0. R1 · R5 · R6 · R8.
--
-- R1: main held 656, and open branches held 657, 658 and 659 on 2026-12-09.
--   scripts/premerge.sh checks the number again at merge.
--
-- Why: migration 88 made (message_id, provider_attachment_id) the dedupe
--   key. Gmail gives a NEW attachmentId for the same part on each
--   messages.get. So the key never matched for Gmail, and each re-fetch
--   added one more row. Production had 402 extra rows in 14 days, and one
--   file had 26 copies. IMAP and Outlook give a stable id, so 88 holds there.
--
-- What (expand, R6):
--   1. A nullable column `provider_part_id`. Gmail writes its `partId`, IMAP
--      its part number, Outlook its attachment id. No default, no backfill.
--      Old code does not write it, and it stays NULL then.
--   2. A partial unique index on (message_id, provider_part_id) for the rows
--      that have one. The new insert (email_ingestion.persist
--      .ATTACHMENT_UPSERT) adopts a legacy row (NULL part id) before it
--      inserts, so a legacy row never gets a twin.
--   3. The collapse of the Gmail copies that exist now. One row stays for
--      each (message_id, filename, size_bytes, mime_type):
--        - the row that an email_insights row points at, else the oldest;
--        - the email_insights rows of the other copies move to that row,
--          because their FK is ON DELETE CASCADE and must not lose a fact;
--        - the kept row takes the NEWEST Gmail handle and the first
--          storage_path that is not NULL.
--      Only Gmail mailboxes are collapsed. An IMAP or Outlook mail can hold
--      two real files with one name and one size, and 88 already dedupes
--      those providers.
--
-- Contract (a later release): drop email_attachments_message_provider_uq
--   (88) when every insert names the part key. Old code still names it as
--   its ON CONFLICT arbiter, so it stays in this release.
--
-- Idempotent: the column and the index use IF NOT EXISTS, and the collapse
--   finds no group of two or more on a second run.
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

ALTER TABLE email_attachments
    ADD COLUMN IF NOT EXISTS provider_part_id TEXT;

COMMENT ON COLUMN email_attachments.provider_part_id IS
    'Stable id of the part inside its mail: Gmail partId, IMAP part number, '
    'Outlook attachment id. The dedupe key (task 5779). NULL on rows from '
    'before migration 660.';

CREATE UNIQUE INDEX IF NOT EXISTS email_attachments_message_part_uq
    ON email_attachments (message_id, provider_part_id)
    WHERE provider_part_id IS NOT NULL;

COMMIT;

-- ── FORCE RLS ───────────────────────────────────────────────────────────────
-- A role that bypasses RLS (a superuser, the production runner) does all
-- the work in one unbound pass. A role that RLS binds sees no row with no
-- tenant bound (Cloud SQL). When email_attachments has RLS, such a role
-- runs one more pass for each organization with a local set_config, as 634
-- does. When it does not, but email_insights (always RLS, 231) or another
-- joined table does, the role would see no insight, and the DELETE would
-- cascade an insight away. Then the file collapses nothing and says so.
-- The bind is set only for a pass per organization: an empty setting
-- breaks a later column DEFAULT of current_setting(...)::uuid in the same
-- session (608), and the R8 template build runs the ladder in one session.
--
-- The gap: old code runs between this file and the restart, and it can add
-- one more Gmail copy. The new insert adopts one legacy row, and the read
-- guard (gateway email core, _fetch_attachments) shows each file once. To
-- clear such a copy, an operator runs this file again. It is idempotent.

DO $$
DECLARE
    org uuid;
    n bigint;
    total bigint := 0;
    groups bigint := 0;
    bypass boolean;
    bound_passes boolean;
BEGIN
    SELECT rolsuper OR rolbypassrls INTO bypass
      FROM pg_roles WHERE rolname = current_user;
    -- A pass per organization runs when email_attachments has RLS and the
    -- role does not bypass it.
    bound_passes := NOT bypass AND EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = 'email_attachments'::regclass AND relrowsecurity);
    -- A role that RLS binds on email_insights, with no pass per
    -- organization, sees no insight. Its DELETE would cascade the insight
    -- away, so it collapses nothing (review P2).
    IF NOT bypass AND NOT bound_passes AND EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid IN ('email_messages'::regclass, 'email_accounts'::regclass,
                       'email_insights'::regclass)
           AND relrowsecurity) THEN
        RAISE NOTICE '660: skipped the collapse: the role cannot see every email_insights row. Run this file again as a role that bypasses RLS.';
        RETURN;
    END IF;

    -- One temp table for every pass. It goes at the end of this block's
    -- transaction (ON COMMIT DROP), so the file holds no table drop.
    CREATE TEMP TABLE att_660_map (
        id uuid, keep_id uuid, newest_handle text, storage_path text,
        created_at timestamptz
    ) ON COMMIT DROP;

    FOR org IN SELECT NULL::uuid UNION ALL
               SELECT id FROM organization
                WHERE bound_passes
    LOOP
        IF org IS NOT NULL THEN
            PERFORM set_config('app.tenant_id', org::text, true);
        END IF;

        TRUNCATE att_660_map;
        -- The copies of one Gmail file: each row with the row that stays.
        INSERT INTO att_660_map (id, keep_id, newest_handle, storage_path,
                                 created_at)
        WITH gmail_rows AS (
            SELECT ea.id, ea.message_id, ea.filename, ea.size_bytes,
                   ea.mime_type, ea.created_at, ea.provider_attachment_id,
                   ea.storage_path,
                   EXISTS (SELECT 1 FROM email_insights ei
                            WHERE ei.attachment_id = ea.id) AS has_insight
              FROM email_attachments ea
              JOIN email_messages em ON em.id = ea.message_id
              JOIN email_accounts ac ON ac.id = em.account_id
             WHERE ac.provider = 'gmail'
        ),
        ranked AS (
            SELECT g.*,
                   first_value(g.id) OVER grp_keep AS keep_id,
                   first_value(g.provider_attachment_id) OVER grp_new
                       AS newest_handle,
                   count(*) OVER grp AS copies
              FROM gmail_rows g
            WINDOW grp AS (PARTITION BY g.message_id, g.filename,
                                        g.size_bytes, g.mime_type),
                   grp_keep AS (PARTITION BY g.message_id, g.filename,
                                             g.size_bytes, g.mime_type
                                ORDER BY g.has_insight DESC,
                                         g.created_at ASC NULLS LAST, g.id ASC),
                   grp_new AS (PARTITION BY g.message_id, g.filename,
                                            g.size_bytes, g.mime_type
                               ORDER BY (g.provider_attachment_id IS NULL),
                                        g.created_at DESC NULLS LAST,
                                        g.id DESC)
        )
        SELECT id, keep_id, newest_handle, storage_path, created_at
          FROM ranked
         WHERE copies > 1;

        -- The facts of a copy move to the row that stays.
        UPDATE email_insights ei
           SET attachment_id = m.keep_id
          FROM att_660_map m
         WHERE ei.attachment_id = m.id
           AND m.id <> m.keep_id;

        -- The kept row learns the first stored path of its group.
        UPDATE email_attachments ea
           SET storage_path = s.storage_path
          FROM (SELECT DISTINCT ON (keep_id) keep_id, storage_path
                  FROM att_660_map
                 WHERE storage_path IS NOT NULL
                 ORDER BY keep_id, created_at ASC NULLS LAST, id) s
         WHERE ea.id = s.keep_id
           AND ea.storage_path IS NULL;

        -- The copies go. The kept row stays.
        DELETE FROM email_attachments ea
         USING att_660_map m
         WHERE ea.id = m.id
           AND m.id <> m.keep_id;
        GET DIAGNOSTICS n = ROW_COUNT;
        total := total + n;
        SELECT count(DISTINCT keep_id) INTO n FROM att_660_map;
        groups := groups + n;

        -- The kept row takes the newest Gmail handle. The copy that held it
        -- is gone now, so the 88 index cannot refuse it.
        UPDATE email_attachments ea
           SET provider_attachment_id = m.newest_handle
          FROM (SELECT DISTINCT keep_id, newest_handle FROM att_660_map) m
         WHERE ea.id = m.keep_id
           AND m.newest_handle IS NOT NULL
           AND ea.provider_attachment_id IS DISTINCT FROM m.newest_handle;

    END LOOP;
    -- Reset only after a bind (see the header).
    IF bound_passes THEN
        PERFORM set_config('app.tenant_id', '', true);
    END IF;

    RAISE NOTICE '660: collapsed % Gmail attachment group(s), deleted % copy row(s)',
        groups, total;
END $$;
