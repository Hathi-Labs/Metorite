-- ============================================================================
-- 541_pm_task_vectors.sql — the vector of one Bug or Ticket task, for search
-- by meaning.
--
-- What: one new table, `pm_task_vectors`. A job of kind `task.embed` sends
--       the title and the description of each open task whose type is named
--       Bug or Ticket to the embed door (`gateway/kb_index/embed.py`), and
--       keeps one row for each task: the md5 of the text that it embedded,
--       the vector and the time. A task that closes keeps its row, and
--       `closed_at` starts its 90 days. The daily prune deletes a row whose
--       `closed_at` is more than 90 days old. The table holds NO tenant text:
--       a key, an md5, a vector, times and a count only. Only
--       gateway/routes/projects/task_vectors.py writes and reads it.
-- Why:  WS-SF SF-1 (task 4307), spec project-docs/specs/software_factory.md
--       §3.1. The spec gives two seams. This is the per-app vector table in
--       the shape of 279_crm_note_vectors.sql. `kb_chunks` (273) cannot hold
--       a task: its `space_id` is NOT NULL, its `source_kind` CHECK takes only
--       `page`, `file` and `document`, and each read of it must join
--       `kb_pages` (tests/unit/test_kb_visibility_one_seam.py).
-- Depends on: 130_org_access_control.sql (organization), 146_projects.sql
--       (pm_tasks), 73_email_embeddings.sql (the `vector` extension).
--
-- Expand only (R6): one new table and its index. No rename, no drop, and no
-- change to an existing table. Old code names no new object.
-- Idempotent per infra/postgres/README.md: CREATE TABLE IF NOT EXISTS, CREATE
-- INDEX IF NOT EXISTS and an RLS block guarded on relforcerowsecurity. A
-- second run changes nothing.
-- Tenant-scoped (R5): `organization_id` with ENABLE and FORCE row level
-- security and one policy with USING and WITH CHECK, in the shape of
-- 279_crm_note_vectors.sql. `REFERENCES` comes before `DEFAULT`, because the
-- tenancy ratchet in tests/unit/test_tenancy_boundary.py matches the two with
-- no comma between. The foreign key is inline, never `ADD CONSTRAINT
-- <table>_org_fk`, because generated phase 3 adds that name.
-- The HNSW index is partial on `embedding IS NOT NULL`: a failed task keeps a
-- NULL vector, and the job never stores a zero vector.
-- The number is taken at build time (R1). Booked 537 on 2026-11-29. Check it
-- again at merge.
-- Pinned by tests/unit/test_task_vectors_r8.py, which finds this file by
-- CONTENT, never by number (R1).
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS pm_task_vectors (
    task_id          UUID NOT NULL
                     REFERENCES pm_tasks (id) ON DELETE CASCADE,
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- md5(coalesce(title, '') || E'\n' || coalesce(description, '')).
    content_md5      TEXT NOT NULL,
    -- NULL until a vector lands, and NULL after a failure.
    embedding        VECTOR(1536) NULL,
    embedded_at      TIMESTAMPTZ NULL,
    failures         SMALLINT NOT NULL DEFAULT 0,
    -- NULL while the task is open. Set when the task closes. The prune
    -- deletes the row 90 days after it.
    closed_at        TIMESTAMPTZ NULL,
    PRIMARY KEY (task_id),
    CONSTRAINT pm_task_vectors_failures_range CHECK (failures >= 0)
);

CREATE INDEX IF NOT EXISTS pm_task_vectors_embedding_idx
    ON pm_task_vectors USING hnsw (embedding vector_cosine_ops)
    WHERE embedding IS NOT NULL;

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('pm_task_vectors')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE pm_task_vectors ENABLE ROW LEVEL SECURITY;
        ALTER TABLE pm_task_vectors FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS pm_task_vectors_tenant_isolation ON pm_task_vectors;
        CREATE POLICY pm_task_vectors_tenant_isolation ON pm_task_vectors
            USING      (organization_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (organization_id = current_setting('app.tenant_id', true)::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE pm_task_vectors IS
    'WS-SF SF-1: the vector of one Bug or Ticket task, for search by meaning. '
    'A key, an md5, a vector, times and a count only, never tenant text. Only '
    'gateway/routes/projects/task_vectors.py writes and reads it. '
    'software_factory.md §3.1.';

-- The key names a task of the SAME organization (R5, the fence of
-- tests/unit/test_pm_fk_same_org_r8.py: `test_every_pm_key_has_a_guard`). The
-- job copies the org from the task row, so it never writes another org. The
-- trigger makes the database refuse it for any other writer. It fires on an
-- INSERT and on an UPDATE of the key or the org, so a cascade never calls it.
CREATE OR REPLACE FUNCTION pm_task_vectors_same_org() RETURNS trigger
LANGUAGE plpgsql AS $fn$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pm_tasks
         WHERE id = NEW.task_id AND organization_id = NEW.organization_id
    ) THEN
        RAISE EXCEPTION 'pm_task_vectors: the task is not a task of this organization'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pm_task_vectors_same_org ON pm_task_vectors;
CREATE TRIGGER pm_task_vectors_same_org
    BEFORE INSERT OR UPDATE OF organization_id, task_id
    ON pm_task_vectors
    FOR EACH ROW EXECUTE FUNCTION pm_task_vectors_same_org();

COMMIT;
