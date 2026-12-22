-- ============================================================================
-- 796_email_attachment_texts.sql — the stored text of a mail attachment
-- (WS-MIQ MIQ-2, task 5656).
--
-- What:
--   * `email_attachment_texts`: at most one row for each `email_attachments`
--     row. It holds the text of the file, or the reason why there is none.
-- Why:  project-docs/specs/mail_intelligence.md §5.1. Metorite read a file from
--       the mail provider each time, so no search and no chat could find a
--       quote inside a file that nobody opened.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * `done` has a text. `skipped` has a `reason`, and no later run of this
--     job reads the file again. `failed` has an `error_class` and a count of
--     `tries`. A read serves a `done` row only.
--   * A file whose text only OCR can give, read while ATTACHMENT_OCR is off,
--     is `skipped` with the reason `scan_ocr_off`. A later pass finds it by
--     that reason.
--   * `page_offsets` holds the character where each page of a PDF starts.
--   * No column holds the bytes of the file.
--   * A row holds text from the mail of ONE mailbox (R-MIQ-2). Row level
--     security binds the organization only. The mailbox check is in the
--     gateway (`mailbox_predicate`), as for each `email_*` table.
--   * Each foreign key cascades (R-MIQ-3). A disconnect, a member purge, a
--     purge of the mailbox and a removal of older mail delete the rows.
--   * `gateway/routes/email/transport/attachment_texts.py` is the one writer.
--   * `email_ingestion/storage.py` counts each column of variable length. A
--     new one fails tests/unit/test_email_storage_limit.py until it is named.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table. No old code reads or writes it.
--   * The foreign keys take a short lock on `organization`, `email_accounts`,
--     `email_messages` and `email_attachments`. The new table is empty, so no
--     check scans a row. The file sets lock_timeout first, and the runner
--     tries the whole file again on a lock timeout.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Grants: none, as in 784. The default privileges of the schema give the app
--   role its rights on a new table.
-- Depends on: 17 (`email_accounts`, `email_messages`, `email_attachments`),
--   130 (`organization`).
-- The number was booked at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_email_attachment_texts_r8.py (R8),
--   tests/unit/test_mail_intel_privacy_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_admin_member_purge.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS email_attachment_texts (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id    UUID NOT NULL
                       REFERENCES organization (id) ON DELETE CASCADE
                       DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
    account_id         UUID NOT NULL REFERENCES email_accounts (id) ON DELETE CASCADE,
    message_id         UUID NOT NULL REFERENCES email_messages (id) ON DELETE CASCADE,
    attachment_id      UUID NOT NULL REFERENCES email_attachments (id) ON DELETE CASCADE,
    status             TEXT NOT NULL,
    -- The kind that the reader read, such as `pdf` or `docx`.
    kind               TEXT,
    text               TEXT,
    chars              INTEGER NOT NULL DEFAULT 0,
    -- The pages that the file holds, and the start of each page in `text`.
    pages              INTEGER,
    page_offsets       INTEGER[] NOT NULL DEFAULT '{}',
    -- TRUE when OCR read the text from a picture of the page.
    ocr                BOOLEAN NOT NULL DEFAULT FALSE,
    -- TRUE when the reader stopped before the end of the file.
    truncated          BOOLEAN NOT NULL DEFAULT FALSE,
    -- One word: why a `skipped` file has no text.
    reason             TEXT,
    -- One word: the last fault of a `failed` file. Never text of the file.
    error_class        TEXT,
    tries              SMALLINT NOT NULL DEFAULT 0,
    -- The bytes that the provider gave. NULL when the job fetched nothing.
    size_bytes         BIGINT,
    extractor_version  SMALLINT NOT NULL DEFAULT 1,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    extracted_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT email_attachment_texts_status
        CHECK (status IN ('done', 'skipped', 'failed')),
    CONSTRAINT email_attachment_texts_text
        CHECK ((status = 'done') = (text IS NOT NULL)),
    CONSTRAINT email_attachment_texts_reason
        CHECK (status <> 'skipped' OR reason IS NOT NULL),
    CONSTRAINT email_attachment_texts_error
        CHECK (status <> 'failed' OR (error_class IS NOT NULL AND tries >= 1)),
    -- The cap of §5.1.
    CONSTRAINT email_attachment_texts_chars
        CHECK (chars BETWEEN 0 AND 400000)
);

-- One row for each file. The job upserts on it, and a read finds the row by it.
CREATE UNIQUE INDEX IF NOT EXISTS uq_email_attachment_texts_attachment
    ON email_attachment_texts (attachment_id);

-- The storage meter, and the cascade of a message.
CREATE INDEX IF NOT EXISTS idx_email_attachment_texts_message
    ON email_attachment_texts (message_id);

-- The cascade of a mailbox.
CREATE INDEX IF NOT EXISTS idx_email_attachment_texts_account
    ON email_attachment_texts (account_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('email_attachment_texts')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE email_attachment_texts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE email_attachment_texts FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS email_attachment_texts_tenant_isolation
            ON email_attachment_texts;
        CREATE POLICY email_attachment_texts_tenant_isolation ON email_attachment_texts
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE email_attachment_texts IS
    'MIQ-2 (task 5656): the text of one mail attachment, or why there is none. '
    'Private to the readers of the mailbox. Only '
    'gateway/routes/email/transport/attachment_texts.py writes it. '
    'mail_intelligence.md §5.1.';

COMMIT;
