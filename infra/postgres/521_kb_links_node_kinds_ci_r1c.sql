-- ============================================================================
-- 521_kb_links_node_kinds_ci_r1c.sql - five more node kinds for the graph
-- (CI-R1c, D235)
-- ============================================================================
-- Spec: project-docs/specs/knowledge_graph.md §3.1a · Metorite task 4172 ·
-- R1 · R5 · R6 · R8.
-- R1: booked with ~/lanes/reserve_migration.sh on 2026-11-28, when main held
-- 516 as its highest file. Check the number again at merge.
--
-- What: both kind CHECKs of `kb_links` take five more node kinds:
--   project            pm_projects.id. The target CHECK already takes it.
--   calendar_event     calendar_entries.id.
--   document           kb_documents.id, an indexed Drive document.
--   connection_record  '<connection_id>:<record key>', a record of an outside
--                      API or database. source_id and target_id are TEXT.
--   studio_record      studio_records.id.
-- `NODE_KINDS` in packages/acb_common/acb_common/edge_vocabulary.py is the
-- list, and these CHECKs mirror it.
--
-- R6: expand only. Each value that a CHECK took before stays valid, so the
-- old code meets the new schema. No column changes. No row changes.
-- The runner commits each statement alone (scripts/apply_migrations.sh, no
-- --single-transaction). So each DROP and its ADD are ONE statement: a failed
-- ADD leaves the old CHECK in place, never no CHECK. Each CHECK is added NOT
-- VALID, then validated in its own statement, so the check of the old rows
-- holds a light lock (SHARE UPDATE EXCLUSIVE) and not an exclusive one.
--
-- Depends on: 355_kb_links_graph_edges.sql (the two CHECKs).
-- Pinned by: tests/unit/test_kg_links_writer.py, which reads the last
--   migration that sets each CHECK, by content, and
--   tests/unit/test_kg_node_kinds_r8.py (R8: each new kind writes).
-- ============================================================================

SET lock_timeout = '5s';

-- kb-graph-target-kinds: the old values of 272, the node kinds of §3.1, and
-- the five kinds of §3.1a.
ALTER TABLE kb_links
    DROP CONSTRAINT IF EXISTS kb_links_target_kind_check,
    ADD CONSTRAINT kb_links_target_kind_check
    CHECK (target_kind IN ('page', 'task', 'project', 'crm_record',
                           'email_thread', 'meeting', 'artifact', 'url',
                           'email', 'person', 'lead', 'deal', 'contact',
                           'company', 'whatsapp', 'entity',
                           'calendar_event', 'document', 'studio_record',
                           'connection_record')) NOT VALID;
ALTER TABLE kb_links VALIDATE CONSTRAINT kb_links_target_kind_check;

-- kb-graph-source-kinds: the node kinds of §3.1 and the five kinds of §3.1a.
ALTER TABLE kb_links
    DROP CONSTRAINT IF EXISTS kb_links_source_kind_check,
    ADD CONSTRAINT kb_links_source_kind_check
    CHECK (source_kind IS NULL
           OR source_kind IN ('task', 'email', 'person', 'lead', 'deal',
                              'contact', 'company', 'artifact', 'whatsapp',
                              'page', 'entity', 'meeting',
                              'project', 'calendar_event', 'document',
                              'studio_record', 'connection_record')) NOT VALID;
ALTER TABLE kb_links VALIDATE CONSTRAINT kb_links_source_kind_check;
