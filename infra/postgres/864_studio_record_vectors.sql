-- ============================================================================
-- 864_studio_record_vectors.sql: the vectors of the Studio records, for the
-- search by meaning (BRAIN-10a, task 6771).
--
-- What: one new table. A row belongs to one field of one record: the md5 of
--       the text that was embedded, the vector and its time, and the count and
--       the time of the failures. It holds NO text of the record.
-- Why:  ai_studio_rows/BRAIN-10.md. A vector only chooses record ids. The one
--       reader of the store then decides what a member sees.
-- Depends on: 130 (organization), 323 (studio_records and its key
--       `studio_records_object_id_key`), 73 (the `vector` extension).
--
-- Expand only (R6): one new table. No old object changes. Idempotent.
-- Tenant-scoped (R5): `organization_id` with the bound tenant as its DEFAULT,
-- ENABLE and FORCE row level security, and one policy in the NULLIF form of
-- 608. The foreign key starts with `organization_id`, because a foreign key
-- check skips RLS.
-- A deleted record takes its vectors. So a migration and a restore take them
-- too, because each one deletes the records first.
--
-- There is NO foreign key to `studio_object_fields`. The writer locks that row
-- first (`objects_store.write_record_vector`).
-- The primary key serves the cascade, the upsert and the delete of one field
-- in one object. The index of the nearest read is of BRAIN-10c.
-- A backup of an app does not hold these rows. The sweep makes them again.
-- The number is taken at build time (R1). Check it again at the merge.
-- Fence: tests/unit/test_studio_record_vectors_r8.py.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS studio_record_vectors (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    object_id        UUID NOT NULL,
    record_id        UUID NOT NULL,
    field_key        TEXT NOT NULL,
    -- md5(data ->> field_key) of the record.
    content_md5      TEXT NOT NULL,
    -- NULL until a vector lands, and after a failure on a new text.
    embedding        VECTOR(1536) NULL,
    embedded_at      TIMESTAMPTZ NULL,
    failures         SMALLINT NOT NULL DEFAULT 0,
    failed_at        TIMESTAMPTZ NULL,
    PRIMARY KEY (organization_id, object_id, record_id, field_key),
    CONSTRAINT studio_record_vectors_record_fk FOREIGN KEY (organization_id, object_id, record_id)
        REFERENCES studio_records (organization_id, object_id, id) ON DELETE CASCADE,
    CONSTRAINT studio_record_vectors_key CHECK (field_key ~ '^[a-z][a-z0-9_]{0,47}$'),
    CONSTRAINT studio_record_vectors_md5 CHECK (content_md5 ~ '^[0-9a-f]{32}$'),
    CONSTRAINT studio_record_vectors_time CHECK ((embedding IS NULL) = (embedded_at IS NULL)),
    CONSTRAINT studio_record_vectors_failures CHECK (failures >= 0)
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('studio_record_vectors')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE studio_record_vectors ENABLE ROW LEVEL SECURITY;
        ALTER TABLE studio_record_vectors FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS studio_record_vectors_tenant_isolation ON studio_record_vectors;
        CREATE POLICY studio_record_vectors_tenant_isolation ON studio_record_vectors
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE studio_record_vectors IS
    'The vector of one field of one Studio record, for the search by meaning (BRAIN-10a). It '
    'holds no text. Only gateway/studio/objects_store.py writes it. RLS covers the org.';

COMMIT;
