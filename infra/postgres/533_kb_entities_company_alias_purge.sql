-- ============================================================================
-- 533_kb_entities_company_alias_purge.sql — no stored trace of org mail on a
-- CRM company entity (WS-KG KG-31b, Metorite task 4273).
--
-- What: two data statements on `kb_entities`, in one transaction.
--       1. Each `crm_companies` entity with an alias gets `aliases = '{}'`
--          and `updated_at = now()`.
--       2. Each `crm_companies` entity with no page is deleted.
-- Why:  project-docs/specs/knowledge_graph.md, the KG-31b row of §9, and
--       owner decision D236.2 (existence is data). Until KG-31b the KG-5
--       sweep (`graph._sync_domain_aliases`) called `ensure_entity` for a
--       company only when org mail came from the host of its website, and
--       it wrote that host as an alias. The directory answers `e.id`, so a
--       member who cannot read that mail saw a non-null id only on the
--       companies that mail matched. KG-31b deletes that writer. This file
--       removes what it wrote. A page-less row is deleted, not kept: an id
--       with no page tells the same fact. A row with a page stays, because a
--       member made the page, and it loses its aliases only. A by-ref call
--       makes a page-less row again on demand, with no alias.
--       The `domain_company` edges of `kb_links` stay. Each reader opens
--       both ends as the member (KG-31).
-- Depends on: 301_kb_entities.sql (the table, `updated_at`, FORCE RLS).
--       No foreign key names `kb_entities (id)`, so the delete cascades to
--       nothing (checked on 2026-11-29 in infra/postgres/ and the generated
--       phases). A Knowledge-owned entity (`ref_table = 'kb_entities'`) and
--       each other type keep their rows and their typed aliases.
--
-- Data only (R6): no table, no column, no index, no constraint and no
-- policy changes. The old gateway reads the same schema. It treats a
-- missing entity as `id` null, and it makes the row again on a by-ref call.
-- Idempotent: the UPDATE matches only a row with an alias, and the DELETE
-- only a row with no page. The first run leaves neither, so a second run
-- changes 0 rows. The NOTICE line names the two counts.
--
-- FORCE row level security. TWO ARMS, on the role of the runner, as 435
-- does. The runner of the box is a superuser and skips row security, so
-- one pair of statements reaches every org, and the file binds no tenant.
-- A runner that is not a superuser and has no BYPASSRLS meets FORCE RLS.
-- Then the file binds each org in turn, as 221, 413 and 435 do. The bind is
-- local to this transaction. ⚠️ A bind leaves `app.tenant_id` as '' for
-- the rest of the session (see 435). The test ladder runs as a superuser,
-- so it binds nothing.
--
-- The old sweep can run once more. The deploy applies this file before it
-- restarts the services, and the nightly `graph.sweep` of the old gateway
-- can run in that gap. It can then write a few rows with an alias again.
-- The check after the release finds them. A manual psql run of this file
-- (the ledger skips an applied file, so it is a production one-off)
-- removes them:
--     SELECT count(*) FROM kb_entities
--      WHERE ref_table = 'crm_companies'
--        AND (page_id IS NULL OR cardinality(aliases) > 0);
-- The answer must be 0. `visibility.alias_shown` hides each such alias in
-- the meantime, so no member sees one (KG-31).
--
-- Locks: ROW EXCLUSIVE on `kb_entities` and the locks of the changed rows.
-- No read waits. lock_timeout stops the file from waiting long on a busy
-- row, and the runner tries the whole file again on a lock timeout.
-- The number was booked with ~/lanes/reserve_migration.sh (R1). Check it
-- again at merge. tests/unit/test_kg31_sweep_alias_r8.py finds this file by
-- CONTENT (`kb_entities_company_alias_purge`), never by number.
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

DO $kb_entities_company_alias_purge$
DECLARE
    bypass  boolean;
    org     uuid;
    n       bigint;
    cleared bigint := 0;
    deleted bigint := 0;
BEGIN
    SELECT r.rolsuper OR r.rolbypassrls INTO bypass
      FROM pg_roles r WHERE r.rolname = current_user;
    IF bypass THEN
        -- One pair of statements, and no bind: row security does not bind
        -- this role, so each org is reached.
        UPDATE kb_entities SET aliases = '{}', updated_at = now()
         WHERE ref_table = 'crm_companies' AND cardinality(aliases) > 0;
        GET DIAGNOSTICS cleared = ROW_COUNT;
        DELETE FROM kb_entities
         WHERE ref_table = 'crm_companies' AND page_id IS NULL;
        GET DIAGNOSTICS deleted = ROW_COUNT;
    ELSE
        FOR org IN SELECT o.id FROM organization o LOOP
            PERFORM set_config('app.tenant_id', org::text, true);
            UPDATE kb_entities SET aliases = '{}', updated_at = now()
             WHERE organization_id = org
               AND ref_table = 'crm_companies' AND cardinality(aliases) > 0;
            GET DIAGNOSTICS n = ROW_COUNT;
            cleared := cleared + n;
            DELETE FROM kb_entities
             WHERE organization_id = org
               AND ref_table = 'crm_companies' AND page_id IS NULL;
            GET DIAGNOSTICS n = ROW_COUNT;
            deleted := deleted + n;
        END LOOP;
    END IF;
    RAISE NOTICE 'kb_entities_company_alias_purge: cleared % alias lists, deleted % entities',
        cleared, deleted;
END
$kb_entities_company_alias_purge$;

COMMIT;
