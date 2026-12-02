-- ============================================================================
-- 601_wa_media_fetch_state.sql — the fetch state of the media of an org
-- number, on `wa_media` (WS-WB WB-1d-1, Metorite task 4636)
-- ============================================================================
-- Spec: project-docs/specs/whatsapp_bots.md §14.3 (WB-1d-1) · R1 · R5 · R6 ·
--   R7 · R8.
--
-- R1: the number was taken at build time. main held 591, the open branches
--   held 592 and 593, and the book held 594 and 595. Check the number again
--   at merge (scripts/premerge.sh).
--
-- Why: the media sweep of the org numbers (routes/whatsapp/org_media.py)
--   gets the bytes of each media row, puts them in the object store and
--   writes the key to `wa_media.storage_path`. A row that cannot be fetched
--   needs an end state, so the sweep does not read it again. A fault needs a
--   try count, so a poison row ends after three tries (the WB-5b rule).
--
-- What:
--   1. `wa_media.fetch_state` TEXT NULL. The CHECK `wa_media_fetch_state`
--      holds the end states: `stored`, `bad_media_id`, `bad_media_host`,
--      `too_large`, `bad_mime`, `hash_mismatch`, `store_off` and `failed`.
--      NULL means that the sweep has not ended the row.
--   2. `wa_media.fetch_error` TEXT NULL. The code of the last fault, or of
--      the end. A code only, never the text of an error.
--   3. `wa_media.fetch_tries` INTEGER NOT NULL DEFAULT 0. The faults of the
--      row. The constant default gives each old row 0 and rewrites no row.
--   4. `wa_media.fetched_at` TIMESTAMPTZ NULL. The time of the end.
--   5. The partial index `wa_media_fetch_open_idx` on `(created_at)`, for the
--      rows that the sweep reads: `storage_path` NULL and no end state. It
--      names no `organization_id`, because on a fresh ladder the generated
--      phases add that column after the numbered files. The sweep runs in a
--      session bound to one org, and RLS keeps it to that org.
--
-- Expand only (R6): four columns and one index. Old code names none of the
--   columns, so each of its INSERTs passes the CHECK (NULL) and gets 0 tries.
--   The CHECK is added NOT VALID and then validated. Each value is NULL, so
--   the scan is short.
-- Idempotent: ADD COLUMN IF NOT EXISTS, a CHECK only while `pg_constraint`
--   lacks its name, and CREATE INDEX IF NOT EXISTS. A second run changes
--   nothing.
-- Tenancy (R5): no new table, so no `gen_tenant_migration.EXEMPT` row and no
--   generated policy change. `wa_media` keeps its generated FORCE RLS policy.
--   No database connection site. No bytes go to a column: the bytes go to
--   the object store, and the row holds the key only (D108).
-- Locks: ADD COLUMN and the index take locks on `wa_media`. The file is one
--   transaction, so they hold until COMMIT. `wa_media` holds one row for each
--   media message, so the index build is short. Never wait for the lock: the
--   file sets `lock_timeout` first.
--
-- Depends on: 102_whatsapp.sql (`wa_media`).
-- Pinned by tests/unit/test_wa_media_fetch_r8.py (R8), which finds this file
--   by CONTENT, never by number (R1).
-- ============================================================================

SET lock_timeout = '5s';

BEGIN;

-- ── 1 to 4. The columns ──────────────────────────────────────────────────────

ALTER TABLE wa_media ADD COLUMN IF NOT EXISTS fetch_state TEXT;
ALTER TABLE wa_media ADD COLUMN IF NOT EXISTS fetch_error TEXT;
ALTER TABLE wa_media ADD COLUMN IF NOT EXISTS fetch_tries INTEGER NOT NULL DEFAULT 0;
ALTER TABLE wa_media ADD COLUMN IF NOT EXISTS fetched_at TIMESTAMPTZ;

DO $wa_media_fetch$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                    WHERE conname = 'wa_media_fetch_state') THEN
        ALTER TABLE wa_media
            ADD CONSTRAINT wa_media_fetch_state
            CHECK (fetch_state IN ('stored', 'bad_media_id', 'bad_media_host',
                                   'too_large', 'bad_mime', 'hash_mismatch',
                                   'store_off', 'failed'))
            NOT VALID;
    END IF;
END
$wa_media_fetch$;

ALTER TABLE wa_media VALIDATE CONSTRAINT wa_media_fetch_state;

-- ── 5. The index of the sweep ────────────────────────────────────────────────

CREATE INDEX IF NOT EXISTS wa_media_fetch_open_idx
    ON wa_media (created_at)
    WHERE storage_path IS NULL AND fetch_state IS NULL;

COMMENT ON COLUMN wa_media.fetch_state IS
    'WS-WB WB-1d-1: NULL (not ended) or the end state of the media fetch of '
    'an org number. whatsapp_bots.md §14.3.';
COMMENT ON COLUMN wa_media.fetch_error IS
    'WS-WB WB-1d-1: the code of the last fault or of the end. A code only.';
COMMENT ON COLUMN wa_media.fetch_tries IS
    'WS-WB WB-1d-1: the faults of the fetch. The third ends the row failed.';
COMMENT ON COLUMN wa_media.fetched_at IS
    'WS-WB WB-1d-1: the time that the fetch ended the row.';

COMMIT;
