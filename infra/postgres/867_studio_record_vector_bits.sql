-- ============================================================================
-- 867_studio_record_vector_bits.sql: the binary-quantized copy of each vector
-- of a Studio record, for the read by meaning (BRAIN-10c, task 6773).
--
-- What: one new column on `studio_record_vectors`. `bits` is
--       `binary_quantize(embedding)`, 192 bytes. Postgres computes it, so no
--       code writes it, and it is NULL when there is no vector.
-- Why:  ai_studio_rows/BRAIN-10.md. A vector takes 6 KB in TOAST. Production
--       took 0.81 s to read 5,000 vectors of mail, and an org can hold 50,000
--       here. The bits are in the row. So the read ranks each vector of an
--       object by its bits, and takes the exact distance of the nearest ones
--       only (`find_engine.md` §3.2, "The bits table").
-- Depends on: 864 (`studio_record_vectors`). `binary_quantize` needs pgvector
--       0.7. Production has 0.8.2, and 827 uses it too.
--
-- Expand only (R6): one nullable column. No old code names it, and each INSERT
-- names its columns. ADD COLUMN writes the table again under an ACCESS
-- EXCLUSIVE lock. The flag of the sweep (`STUDIO_SEARCH_MEANING_ORGS`) is off,
-- so the table is empty. The lock stays short, and no request reads the table.
-- RLS and the policy of 864 cover the column (R5). No new grant.
-- Idempotent. The number is taken at build time (R1). Check it at the merge.
-- Fence: tests/unit/test_studio_search_meaning_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

ALTER TABLE studio_record_vectors
    ADD COLUMN IF NOT EXISTS bits BIT(1536)
    GENERATED ALWAYS AS ((binary_quantize(embedding))::bit(1536)) STORED;

COMMENT ON COLUMN studio_record_vectors.bits IS
    'binary_quantize(embedding), which Postgres computes. The read by meaning ranks by it '
    '(BRAIN-10c).';

COMMIT;
