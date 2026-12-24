-- ============================================================================
-- 646_data_sets.sql — the dataset store (WS-DATA slice DATA-2a, task 5408).
--
-- What:
--   1. `data_sets`: one row for each dataset. A dataset is a copy of rows
--      that the platform fetched for one member. The model never reads the
--      rows (datasets.md §0). The handle `dset_<32 hex>` is the key.
--   2. `data_set_rows`: the rows of a dataset, one jsonb object each, in the
--      order of the fetch (`ord`).
-- Why:  WS-DATA slice DATA-2a (task 5408, epic 5398). Spec
--       project-docs/specs/datasets.md §5.1 to §5.4 and §11.2.
--
-- ── The tables ─────────────────────────────────────────────────────────────
--
--   * Each table has the tenant `organization_id` (ON DELETE CASCADE, so the
--     org purge removes every row) and FORCE RLS on the pattern of 633, with
--     NULLIF in USING and WITH CHECK. The generated phases carry both.
--   * `organization_id` defaults to `app.tenant_id`, as `artifacts` does.
--   * The key of a row to its set is `(organization_id, data_set_id)`. A
--     foreign key check skips RLS, and this key keeps a row in the org of
--     its set. ON DELETE CASCADE: a delete of a set deletes its rows.
--   * `connection_id` names the source connection by its id
--     (`integration_connections.id`), never by its name. It has no foreign
--     key. The disconnect of a connection deletes its sets through the one
--     writer (`gateway/datasets/store.py`), called by `connections/store.py`.
--   * `connection_consent_id` pins the `consent_id` of the connection at the
--     fetch. Each connect writes a new consent id (WS-STU I9b-2). So a
--     reconnect under the same name reads none of the old sets.
--   * Only `gateway/datasets/store.py` runs SQL on the two tables. The member
--     purge reaches `data_sets` through that module (`purge_member`).
--
-- ── Expand only (R6) ───────────────────────────────────────────────────────
--
--   * Two new tables and their indexes. No old code reads or writes them.
--
-- Idempotent: CREATE TABLE IF NOT EXISTS, CREATE INDEX IF NOT EXISTS, and the
--   RLS block only while FORCE is off. A second run changes nothing.
-- Never wait for the lock: the file sets `lock_timeout` first. Each table is
--   new and empty.
-- Depends on: 130_org_access_control.sql (`organization`).
-- The number was taken at build time (R1). Check it again at merge.
-- Fences: tests/unit/test_datasets_r8.py (R8, finds this file by CONTENT),
--   tests/unit/test_datasets_store.py, tests/unit/test_tenant_coverage.py,
--   tests/unit/test_tenancy_boundary.py, tests/unit/test_org_purge_tenant.py,
--   tests/unit/test_admin_member_purge.py.
-- ============================================================================

SET lock_timeout = '5s';

-- ── 1. The sets ────────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS data_sets (
    -- The handle: `dset_` and 32 random hex characters.
    id                     TEXT PRIMARY KEY,
    organization_id        UUID NOT NULL
                           REFERENCES organization (id) ON DELETE CASCADE
                           DEFAULT current_setting('app.tenant_id', true)::uuid,
    -- The member who asked for the fetch, in lower case. Only this member
    -- reads the set (D12).
    member_email           TEXT NOT NULL,
    source_kind            TEXT NOT NULL,
    -- The source connection (`integration_connections.id`). NULL for a file.
    connection_id          UUID NULL,
    -- The `consent_id` of that connection at the fetch.
    connection_consent_id  UUID NULL,
    -- The op of the source, such as `list_invoices`.
    op                     TEXT NULL,
    args                   JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- The name, type, label and meaning ref of each column (datasets.md §6.1).
    columns                JSONB NOT NULL DEFAULT '[]'::jsonb,
    row_count              INTEGER NOT NULL DEFAULT 0,
    -- The bytes of the row JSON, as the writer counts them.
    bytes                  BIGINT NOT NULL DEFAULT 0,
    state                  TEXT NOT NULL DEFAULT 'fetching',
    -- The bound that stopped the fetch, such as `rows`. NULL for no stop.
    stopped_by             TEXT NULL,
    thread_id              TEXT NULL,
    run_id                 TEXT NULL,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at             TIMESTAMPTZ NOT NULL,
    CONSTRAINT data_sets_handle CHECK (id ~ '^dset_[0-9a-f]{32}$'),
    CONSTRAINT data_sets_member CHECK (
        member_email = lower(member_email) AND char_length(member_email) BETWEEN 3 AND 320),
    CONSTRAINT data_sets_source_kind CHECK (source_kind IN ('api', 'mcp', 'file')),
    CONSTRAINT data_sets_connection CHECK (
        (source_kind = 'file') = (connection_id IS NULL)),
    CONSTRAINT data_sets_op CHECK (op IS NULL OR char_length(op) BETWEEN 1 AND 200),
    CONSTRAINT data_sets_args CHECK (jsonb_typeof(args) = 'object'),
    CONSTRAINT data_sets_columns CHECK (jsonb_typeof(columns) = 'array'),
    CONSTRAINT data_sets_counts CHECK (row_count >= 0 AND bytes >= 0),
    CONSTRAINT data_sets_state CHECK (state IN ('fetching', 'ready', 'partial', 'failed')),
    CONSTRAINT data_sets_stopped_by CHECK (
        stopped_by IS NULL OR stopped_by ~ '^[a-z][a-z0-9_]{0,39}$'),
    CONSTRAINT data_sets_life CHECK (expires_at > created_at)
);

-- The target of the key of `data_set_rows`.
CREATE UNIQUE INDEX IF NOT EXISTS data_sets_org_id_key
    ON data_sets (organization_id, id);

-- The quota of a member, the oldest set of a member and the member purge.
CREATE INDEX IF NOT EXISTS data_sets_member_idx
    ON data_sets (organization_id, member_email, created_at);

-- The disconnect delete.
CREATE INDEX IF NOT EXISTS data_sets_connection_idx
    ON data_sets (organization_id, connection_id)
    WHERE connection_id IS NOT NULL;

-- The sweep of expired sets and the bytes of an org.
CREATE INDEX IF NOT EXISTS data_sets_expires_idx
    ON data_sets (organization_id, expires_at);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('data_sets')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE data_sets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE data_sets FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS data_sets_tenant_isolation ON data_sets;
        CREATE POLICY data_sets_tenant_isolation ON data_sets
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE data_sets IS
    'DATA-2a (task 5408): one dataset of one member, with the handle dset_<32 hex>. '
    'Only gateway/datasets/store.py reads or writes it. The member purge, the '
    'disconnect of its connection and the sweep at expires_at delete it. '
    'datasets.md §5.2.';

COMMIT;

-- ── 2. The rows ────────────────────────────────────────────────────────────

BEGIN;

CREATE TABLE IF NOT EXISTS data_set_rows (
    organization_id  UUID NOT NULL
                     REFERENCES organization (id) ON DELETE CASCADE
                     DEFAULT current_setting('app.tenant_id', true)::uuid,
    data_set_id      TEXT NOT NULL,
    -- The place of the row in the fetch, from 0.
    ord              INTEGER NOT NULL,
    row              JSONB NOT NULL,
    PRIMARY KEY (data_set_id, ord),
    CONSTRAINT data_set_rows_set
        FOREIGN KEY (organization_id, data_set_id)
        REFERENCES data_sets (organization_id, id) ON DELETE CASCADE,
    CONSTRAINT data_set_rows_ord CHECK (ord >= 0),
    CONSTRAINT data_set_rows_object CHECK (jsonb_typeof(row) = 'object')
);

DO $rls$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_class
         WHERE oid = to_regclass('data_set_rows')
           AND relrowsecurity
           AND relforcerowsecurity
    ) THEN
        ALTER TABLE data_set_rows ENABLE ROW LEVEL SECURITY;
        ALTER TABLE data_set_rows FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS data_set_rows_tenant_isolation ON data_set_rows;
        CREATE POLICY data_set_rows_tenant_isolation ON data_set_rows
            USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
    END IF;
END
$rls$;

COMMENT ON TABLE data_set_rows IS
    'DATA-2a (task 5408): the rows of one dataset, one jsonb object each. Only '
    'gateway/datasets/store.py reads or writes it. A delete of the set deletes '
    'its rows. datasets.md §5.2.';

COMMIT;
