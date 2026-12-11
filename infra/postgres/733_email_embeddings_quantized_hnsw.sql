-- ============================================================================
-- 733_email_embeddings_quantized_hnsw.sql — the index of the vector read of
-- company search (Metorite task 6027, Rung 0).
--
-- What: one HNSW index on `email_embeddings`, over the binary-quantized form
-- of each vector.
--
--   idx_email_embeddings_quantized_hnsw
--       email_embeddings USING hnsw
--           ((binary_quantize(embedding)::bit(1536)) bit_hamming_ops)
--
-- Why: the vector read of company search (`semantic_messages` in
-- `routes/email/transport/search.py`) timed out on a mailbox of 57,000
-- vectors. Production, 2026-12-12, read under the tenant policy:
--
--   * The old read computed the distance of each of the 57,366 vectors of the
--     mailbox and sorted them: 10.9 s. The read has about 2.4 s.
--   * The ivfflat index of migration 73 does not help. Migration 73 built it
--     on an empty table, so its lists are uneven. One probe read 6,274 pages
--     (4.8 s cold), and another read 21,948 pages (11.3 s, on two runs).
--
-- A binary-quantized vector is 192 bytes, not 6,152. On a scratch database
-- with 150,000 vectors (2026-12-12), this index took 60 to 72 MB and the
-- ivfflat index 1,173 MB. The read takes VECTOR_CANDIDATES (80) rows in the
-- order of this index, then computes the exact cosine distance of only those
-- rows. On production, at the scope of 57,366 vectors, the 80 nearest by
-- Hamming distance held 119 of the 120 exact top-10 hits of 12 queries.
--
-- Under FORCE ROW LEVEL SECURITY this index gives its ORDER to the read. It
-- gives no index condition, and the read needs none: the tenant policy and
-- the scope (mailboxes, folders, date) filter the rows that the index gives,
-- and pgvector's iterative scan goes on until the read has enough rows
-- (`docs/rls_and_indexes.md`). The R8 test
-- `test_company_search_vector_read_r8.py` reads the plan as the app role.
--
-- ── R6, expand/contract ─────────────────────────────────────────────────────
--
-- EXPAND only. One new index. No table, no column and no drop. The ivfflat
-- index of migration 73 stays: the Sent-mail read of drafting
-- (`automation/drafting.py`) still orders by the full vector. A later
-- release can retrain or drop it (contract, not here).
--
-- Only the read behind `MAIL_SEARCH_VECTOR_ORGS` (default off) uses this
-- index. With the flag off, the read sends the SQL of before, so a failed
-- build changes nothing. Flip the flag only after this index is valid. With
-- no index the flagged read sorts the whole scope, which is too slow on a
-- large mailbox. Company search then gives its word hits and names the
-- meaning half `timed_out`, as before this file.
--
-- ── The lock and the build ──────────────────────────────────────────────────
--
-- CREATE INDEX CONCURRENTLY takes a SHARE UPDATE EXCLUSIVE lock on
-- `email_embeddings`. That lock does not block a SELECT, an INSERT, an
-- UPDATE or a DELETE, so the embed job and the Email app go on. The first
-- pass of the build reads each vector to quantize it (about 1.2 GB of TOAST
-- on production, 2026-12-12). The second pass quantizes only the rows that
-- came during the first. `maintenance_work_mem` on production is 256 MB. On
-- the scratch database a plain build took 48 s, with the data in memory.
-- Production reads the TOAST from disk first, so expect some minutes.
--
-- The build waits for each older transaction, and that wait obeys
-- lock_timeout. The runner sets it to 5s. Raise it to 10 minutes for this
-- statement, as 433, 635, 667 and 684 do. It stays finite, so an
-- idle-in-transaction session cannot stall a release forever.
--
-- Production sets `statement_timeout` to 120 s in its configuration file
-- (2026-12-12), and no role setting of `postgres` changes it. Migration 671,
-- two GIN builds on `email_messages`, took 132 s in all. This build reads
-- more data than each of those, so this file raises the limit to 30 minutes
-- for the session. It stays finite, for the same reason as lock_timeout.
--
-- The runner (`scripts/apply_migrations.sh`) pipes this file to psql with no
-- single transaction, so this file has NO BEGIN, as 684. A failed
-- CONCURRENTLY build leaves an INVALID index, and IF NOT EXISTS would then
-- skip it. The DO block drops such an index first, so a second run builds it
-- again. Idempotent. The test ladder (`tests/unit/_tenant_ladder.py`) runs
-- each file in a transaction, so it removes CONCURRENTLY from the statement.
--
-- Tenancy (R5): no new table. `email_embeddings` keeps its FORCE row level
-- security, and the index holds no tenant rule of its own.
--
-- Depends on: 73 (`email_embeddings`, `embedding vector(1536)`). The index
-- needs pgvector 0.7 or later (`binary_quantize`, HNSW on `bit`). The read
-- needs 0.8 or later (`hnsw.iterative_scan`). Production has 0.8.2, and the
-- CI image `pgvector/pgvector:pg16` had 0.8.7 on 2026-12-12.
--
-- The number is taken at build time (R1): 733 on 2026-12-12. origin/main held
-- up to 727. Open PRs held 730 (4466), 731 (4475) and 732 (4476). Check it
-- again at merge (scripts/premerge.sh). The tests find this file by CONTENT
-- (`idx_email_embeddings_quantized_hnsw`), never by number.
-- ============================================================================

-- Drop the leftover of a failed CONCURRENTLY build.
DO $do$
DECLARE
    leftover text;
BEGIN
    FOR leftover IN
        SELECT c.relname FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        WHERE c.relname IN ('idx_email_embeddings_quantized_hnsw')
          AND c.relnamespace = current_schema()::regnamespace
          AND NOT i.indisvalid
    LOOP
        EXECUTE format('DROP INDEX %I', leftover);
    END LOOP;
END
$do$;

-- psql runs with no transaction, so SET holds for the session.
SET lock_timeout = '10min';
SET statement_timeout = '30min';

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_embeddings_quantized_hnsw
    ON email_embeddings
    USING hnsw ((binary_quantize(embedding)::bit(1536)) bit_hamming_ops);

RESET statement_timeout;
RESET lock_timeout;
