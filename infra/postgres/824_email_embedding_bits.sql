-- ============================================================================
-- 824_email_embedding_bits.sql — the binary-quantized copy of each mail vector
-- (Metorite task 6214).
--
-- What:
--   * `email_embedding_bits`: at most one row for each `email_embeddings` row.
--     It holds `binary_quantize(embedding)`, 192 bytes, and the scope keys.
--   * A trigger on `email_embeddings` that keeps the row equal to its vector.
-- Why:  project-docs/specs/find_engine.md §3.2, "The bits table". The HNSW
--       index of migration 733 kept 82.5% of the exact top 10 on a mailbox of
--       57,000 vectors (production, 2026-12). The exact 80 nearest by Hamming
--       distance kept 119 of 120. A read of all the bits of one mailbox is
--       cheap, because the bits are in the row and not in TOAST.
--
-- ── The rules the table holds ──────────────────────────────────────────────
--
--   * The key is the embedding, not the message. `persist.py` can delete the
--     embedding and keep the message (`_DROP_OTHER_MAIL`), and the bits must
--     go with the embedding. The cascade also covers a removal of old mail, a
--     disconnect and a purge.
--   * The row holds no text. The bits are derived search data, so the storage
--     meter does not count them (`email_ingestion/storage.py`).
--   * The trigger is the one writer for a new or changed vector, and
--     `scripts/backfill_email_embedding_bits.py` is the one writer for the
--     vectors of before this file. No code updates a row by hand.
--   * The trigger takes the organization from `email_accounts`. The numbered
--     ladder has no `email_embeddings.organization_id`: only the generated
--     tenant phases add it. A mailbox with no organization gets no row, and
--     the write of the vector goes on.
--   * The trigger is SECURITY INVOKER. Row level security binds it as it
--     binds the embed job.
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * One new table and one trigger. No old code reads the table. Only the
--     read behind `MAIL_SEARCH_BITS_ORGS` (default off) does.
--   * The old vectors get no row here. The script fills them after the
--     release. Do not flip the flag before its count of missing rows is 0: a
--     vector with no row is a mail that the read cannot find.
--   * The foreign key and the trigger take a SHARE ROW EXCLUSIVE lock on
--     `email_embeddings` for some milliseconds. A read goes on, and an embed
--     waits. The new table is empty, so no check scans a row. The runner sets
--     lock_timeout, and it tries the file again.
--
-- No BEGIN and no COMMIT: the test ladder runs each file in a transaction.
-- The runner commits each statement, and each order of failure is safe: the
-- policy comes before the first writer, and CREATE OR REPLACE TRIGGER leaves
-- no moment with no trigger.
-- Idempotent: a second run changes nothing.
-- Grants: none, as in 796. The default privileges of the schema give the app
--   role its rights on a new table.
-- Depends on: 73 (`email_embeddings`), 130 (`organization`), 223
--   (`email_accounts.organization_id`). `binary_quantize` needs pgvector 0.7.
-- The number was booked at build time (R1): 824 on 2026-12-24. origin/main
--   held up to 821, and open PRs held 822 and 823. Check it again at merge.
-- Fences: tests/unit/test_email_embedding_bits_r8.py (R8),
--   tests/unit/test_tenant_coverage.py, tests/unit/test_admin_member_purge.py.
-- ============================================================================

CREATE TABLE IF NOT EXISTS email_embedding_bits (
    message_id       UUID PRIMARY KEY
                     REFERENCES email_embeddings (message_id) ON DELETE CASCADE,
    -- The mailbox, as in `email_embeddings`. The read filters on it.
    account_id       UUID NOT NULL,
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE,
    bits             BIT(1536) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_email_embedding_bits_account
    ON email_embedding_bits (account_id);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('email_embedding_bits')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE email_embedding_bits ENABLE ROW LEVEL SECURITY;
        ALTER TABLE email_embedding_bits FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS email_embedding_bits_tenant_isolation
            ON email_embedding_bits;
        CREATE POLICY email_embedding_bits_tenant_isolation ON email_embedding_bits
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE email_embedding_bits IS
    'Task 6214: the binary-quantized copy of one mail vector, for the vector '
    'read of a large mailbox. A key, the scope and 1536 bits, never text. The '
    'trigger email_embedding_bits_fill writes it. find_engine.md §3.2.';

-- Writes the bits of the vector in hand. SECURITY INVOKER (the default).
-- INSERT ... SELECT, so a mailbox with no organization writes no row and
-- raises nothing. An embed that gives the same bits writes no new version.
CREATE OR REPLACE FUNCTION email_embedding_bits_fill() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    INSERT INTO email_embedding_bits AS b
           (message_id, account_id, organization_id, bits)
    SELECT NEW.message_id, NEW.account_id, a.organization_id,
           binary_quantize(NEW.embedding)::bit(1536)
      FROM email_accounts a
     WHERE a.id = NEW.account_id
       AND a.organization_id IS NOT NULL
    ON CONFLICT (message_id) DO UPDATE
       SET account_id = EXCLUDED.account_id,
           organization_id = EXCLUDED.organization_id,
           bits = EXCLUDED.bits
     WHERE b.bits IS DISTINCT FROM EXCLUDED.bits
        OR b.account_id IS DISTINCT FROM EXCLUDED.account_id
        OR b.organization_id IS DISTINCT FROM EXCLUDED.organization_id;
    RETURN NULL;
END
$fn$;

CREATE OR REPLACE TRIGGER email_embedding_bits_fill
    AFTER INSERT OR UPDATE OF embedding, account_id
    ON email_embeddings
    FOR EACH ROW EXECUTE FUNCTION email_embedding_bits_fill();
