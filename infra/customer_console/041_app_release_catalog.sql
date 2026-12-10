-- 041 — the app release catalog: the sources, the slug owners and the versions.
--
-- Spec: `project-docs/specs/app_store.md` §6.1, §6.2 and §6.3 (WS-STU
-- PUB-2a-4, task 5601). The writer is `customer_console/app_releases.py`.
--
-- ⚠️ Do not write a bare percent sign in this file. Migration 023 says why.
--
-- The catalog is operator data, not tenant data (§6). So these tables have
-- no `organization_id`, no RLS and no GRANT. The Console plane has no RLS by
-- design (001_customer_console.sql).
--
-- The ladder has no ledger, and each deploy replays each file. So each
-- statement is IF NOT EXISTS, and the file holds no CONCURRENTLY. The test
-- ladder runs each file in a transaction, and CONCURRENTLY fails there.
--
-- R6: expand only. Three new tables, and one new index on `control_audit`.
--
-- ⚠️ A CHECK or a column that a later file adds to these tables must be an
-- ALTER in that later file. A change to a CREATE TABLE here never reaches a
-- database that applied this file before.
--
-- Fences (R7): `tests/unit/test_app_release_ingest_r8.py` (R8) and
-- `tests/unit/test_app_release_ingest.py`.

-- One source of the catalog (§6.1). Trust follows `repository_id`, the
-- GitHub id of the repository, and never its name. `public_key` is the
-- base64 of the raw 32-byte Ed25519 key, for the proof `publisher_key` only.
-- `workflow_path` is for the proof `github_attestation`, which a later slice
-- checks. `app_root` is 'apps/{slug}' for a repository of many apps, or
-- empty for a repository of one app (G5). PUB-2b adds the admin route that
-- writes this table. `active` false stops the sync of the source.
CREATE TABLE IF NOT EXISTS app_release_source (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    repository_id BIGINT NOT NULL,
    tier          TEXT NOT NULL,
    publisher     TEXT NOT NULL,
    proof_type    TEXT NOT NULL,
    public_key    TEXT,
    workflow_path TEXT,
    app_root      TEXT NOT NULL DEFAULT '',
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_by    TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT app_release_source_repository_key UNIQUE (repository_id),
    CONSTRAINT app_release_source_repository_id_positive CHECK (repository_id > 0),
    CONSTRAINT app_release_source_tier_known CHECK (tier IN ('aroh', 'community')),
    CONSTRAINT app_release_source_proof_known
        CHECK (proof_type IN ('publisher_key', 'github_attestation', 'none')),
    CONSTRAINT app_release_source_app_root_known CHECK (app_root IN ('', 'apps/{slug}'))
);

-- The owner of each slug (§6.1 items 4 and 5, G11). The first source that
-- stages a slug writes this row. The primary key stops a second source.
CREATE TABLE IF NOT EXISTS app_release_slug (
    slug       TEXT PRIMARY KEY,
    source_id  BIGINT NOT NULL REFERENCES app_release_source (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One version of one app, with the bytes of its zip (§6.2, "The catalog
-- keeps the bytes"). A version never changes: UNIQUE (slug, version).
-- `release_json` holds the exact bytes that the ingest parsed and, for a
-- publisher key, verified. `signature` holds the bytes of release.json.sig,
-- or NULL for the proof `none`. `publisher` and `tier` are copies from the
-- source row at the ingest, so a later edit of the source row changes no
-- trust of a stored version. `components` and `deprecated` are JSON lists of
-- component keys, for the version rule of §6.2 step 9.
--
-- `state` admits 'staged' only. PUB-2b widens the named CHECK in its own
-- file, with a guarded block, as migration 040 does.
CREATE TABLE IF NOT EXISTS app_release_version (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug         TEXT NOT NULL REFERENCES app_release_slug (slug),
    version      TEXT NOT NULL,
    source_id    BIGINT NOT NULL REFERENCES app_release_source (id),
    tag          TEXT NOT NULL,
    commit_sha   TEXT NOT NULL,
    zip          BYTEA NOT NULL,
    sha256       TEXT NOT NULL,
    size         INTEGER NOT NULL,
    release_json BYTEA NOT NULL,
    signature    BYTEA,
    publisher    TEXT NOT NULL,
    tier         TEXT NOT NULL,
    proof_type   TEXT NOT NULL,
    key_id       TEXT,
    kit_version  TEXT NOT NULL,
    components   JSONB NOT NULL DEFAULT '[]'::jsonb,
    deprecated   JSONB NOT NULL DEFAULT '[]'::jsonb,
    state        TEXT NOT NULL DEFAULT 'staged',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT app_release_version_slug_version_key UNIQUE (slug, version),
    CONSTRAINT app_release_version_state_known CHECK (state IN ('staged')),
    CONSTRAINT app_release_version_tier_known CHECK (tier IN ('aroh', 'community')),
    CONSTRAINT app_release_version_sha256_hex CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT app_release_version_commit_hex CHECK (commit_sha ~ '^[0-9a-f]{40}$'),
    CONSTRAINT app_release_version_size_is_zip CHECK (size > 0 AND octet_length(zip) = size)
);

CREATE INDEX IF NOT EXISTS app_release_version_source_idx
    ON app_release_version (source_id);

-- The dedup read of the ingest audit (§6.2a item 4). Each refusal looks for
-- a row of its source and its release SHA-256 before it writes one. The
-- index is partial, so it holds the ingest rows only.
--
-- ⚠️ A plain CREATE INDEX blocks writes to `control_audit` while it scans.
-- The table is small, and the release applies the ladder before the Console
-- restarts. The test ladder runs each file in a transaction, so this file
-- holds no CONCURRENTLY.
CREATE INDEX IF NOT EXISTS control_audit_app_release_idx
    ON control_audit ((detail->>'source_id'), (detail->>'release_sha256'))
    WHERE action IN ('app_release.ingest_refused', 'app_release.refusals_capped');
