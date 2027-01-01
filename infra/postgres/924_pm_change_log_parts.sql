-- ============================================================================
-- 924_pm_change_log_parts.sql -- WS-39 LOG-5, task 7217
--
-- project-docs/specs/project_management_app.md §3.8a.5 to §3.8a.7 (D288).
-- pm_change_log (915) now also holds each change of a status, a type, a custom
-- field, a tag, a link, a repeat rule and an epic contract. By the owner's decision of
-- 2026-12-31 (task 7217) it also holds the pins of a project (pm_project_authorities), the
-- answer stand-ins, and the policies and the written rules for agents.
--
-- 1. pm_change_log_project_parts and pm_change_log_task_parts (923) again. The
--    `delete` row of a project also carries its fields, tags, repeat rules, pins,
--    policies and rules. The row of a task also carries its repeat rule and its epic
--    contract.
-- 2. The read helpers: the task that a row names, and what one row is about.
-- 3. pm_change_log_write_part, and the triggers of the eleven tables.
--
-- A NEW COLUMN of a table here is saved by default. To leave one out, add it to
-- `c_left` in a new pm_change_log_write_part, and to the list in
-- tests/unit/test_pm_change_log_coverage_r8.py. The fence asks you to decide.
--
-- THE OFF SWITCH. The write has no flag (§3.8a.5 item 8). If a trigger breaks a
-- write, the operator runs the line of that trigger. The name is
-- trg_<table>_log_<insert|update|delete>, for example:
--
--   ALTER TABLE pm_tags DISABLE TRIGGER trg_pm_tags_log_insert;
--   ALTER TABLE pm_tags DISABLE TRIGGER trg_pm_tags_log_update;
--   ALTER TABLE pm_tags DISABLE TRIGGER trg_pm_tags_log_delete;
--
-- The eleven tables are pm_task_statuses, pm_task_types, pm_custom_fields, pm_tags,
-- pm_task_links, pm_recurrences, pm_epic_contracts, pm_project_authorities,
-- pm_answer_stand_ins, pm_agent_policies and pm_agent_guidance.
--
-- R6: this file only adds objects, and it replaces two functions with wider ones.
-- Old code meets the new triggers with no change. The number is taken at build time
-- (R1). Check it again at merge. The tests find this file by CONTENT.
--
-- Fences: tests/unit/test_pm_change_log_parts_r8.py and
-- tests/unit/test_pm_change_log_coverage_r8.py (R8, both), and
-- tests/unit/test_pm_change_log_writers.py (the source).
-- ============================================================================

-- ⚠️ In its own transaction. An index build stops each write of the log until COMMIT,
-- and the triggers below wait for eleven more tables.
BEGIN;
SET LOCAL lock_timeout = '5s';
-- The story of a task finds the links that point AT it.
CREATE INDEX IF NOT EXISTS idx_pm_change_log_link_targets
    ON pm_change_log (organization_id, entity_key, seq) WHERE entity = 'link';
COMMIT;

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. What the row of a project and of a task carries ─────────────────────
-- The database removes these rows with their project or their task, and their own
-- triggers then write nothing. A policy and a rule for agents keep each version as a row,
-- so the project carries the newest one of each. A removed pin and a retired rule are not
-- in it, because each has its own row in the log.

CREATE OR REPLACE FUNCTION pm_change_log_project_parts(p_project uuid) RETURNS jsonb
LANGUAGE sql STABLE SET search_path = public, pg_temp AS $fn$
    SELECT jsonb_build_object(
        'grants', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'subject', g.subject, 'role', g.role,
                       'created_by', g.created_by, 'created_at', g.created_at)
                   ORDER BY g.created_at, g.subject)
              FROM pm_project_grants g WHERE g.project_id = p_project), '[]'::jsonb),
        'statuses', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', s.id, 'name', s.name, 'category', s.category)
                   ORDER BY s.position, s.name)
              FROM pm_task_statuses s WHERE s.project_id = p_project), '[]'::jsonb),
        'types', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', y.id, 'name', y.name)
                   ORDER BY y.name)
              FROM pm_task_types y WHERE y.project_id = p_project), '[]'::jsonb),
        'fields', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', f.id, 'key', f.field_key, 'name', f.name,
                       'type', f.field_type, 'options', f.options)
                   ORDER BY f.position, f.name)
              FROM pm_custom_fields f WHERE f.project_id = p_project), '[]'::jsonb),
        'tags', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', t.id, 'name', t.name)
                   ORDER BY t.name)
              FROM pm_tags t WHERE t.project_id = p_project), '[]'::jsonb),
        'repeats', coalesce((
            SELECT jsonb_agg(to_jsonb(r) - ARRAY[
                       'organization_id', 'project_id', 'created_at', 'updated_at']
                   ORDER BY r.created_at, r.id)
              FROM pm_recurrences r WHERE r.project_id = p_project), '[]'::jsonb),
        'authorities', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'page_id', a.page_id, 'page_version', a.page_version, 'state', a.state,
                       'pinned_by', a.pinned_by, 'pinned_at', a.pinned_at)
                   ORDER BY a.pinned_at, a.id)
              FROM pm_project_authorities a
             WHERE a.project_id = p_project AND a.state <> 'removed'), '[]'::jsonb),
        'agent_policies', coalesce((
            SELECT jsonb_agg(to_jsonb(v) ORDER BY v.key, v.tier)
              FROM (SELECT DISTINCT ON (l.key, l.tier)
                           l.key, l.tier, l.value, l.version, l.written_by
                      FROM pm_agent_policies l WHERE l.project_id = p_project
                     ORDER BY l.key, l.tier, l.version DESC) v), '[]'::jsonb),
        'agent_guidance', coalesce((
            SELECT jsonb_agg(to_jsonb(v) ORDER BY v.kind, v.rule_key)
                       FILTER (WHERE v.state IS DISTINCT FROM 'retired')
              FROM (SELECT DISTINCT ON (d.kind, d.rule_key)
                           d.kind, d.rule_key, d.body, d.level, d.state, d.version, d.written_by
                      FROM pm_agent_guidance d WHERE d.project_id = p_project
                     ORDER BY d.kind, d.rule_key, d.version DESC) v), '[]'::jsonb))
$fn$;

-- `contract` and `repeat` are absent when the task has none. A shared row takes no
-- repeat rule from a private project (§3.8a.7 item 3). ⚠️ A delete of a tree can take
-- that project before this task, so pm_change_log_place reads the live project first and
-- its `delete` row after that.
CREATE OR REPLACE FUNCTION pm_change_log_task_parts(
    p_task uuid, p_repeat uuid, p_private boolean
) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $fn$
DECLARE
    v_parts jsonb;
    v_one   jsonb;
BEGIN
    SELECT jsonb_build_object('assignees', coalesce(jsonb_agg(jsonb_build_object(
               'assignee', a.assignee, 'assigned_by', a.assigned_by,
               'assigned_at', a.assigned_at) ORDER BY a.assigned_at, a.assignee), '[]'::jsonb))
      INTO v_parts
      FROM pm_task_assignees a WHERE a.task_id = p_task;
    SELECT to_jsonb(c) - ARRAY['task_id', 'organization_id', 'updated_at'] INTO v_one
      FROM pm_epic_contracts c WHERE c.task_id = p_task;
    IF FOUND THEN
        v_parts := v_parts || jsonb_build_object('contract', v_one);
    END IF;
    IF p_repeat IS NOT NULL THEN
        SELECT to_jsonb(r) - ARRAY['organization_id', 'updated_at'] INTO v_one
          FROM pm_recurrences r
         WHERE r.id = p_repeat AND (p_private OR NOT (
               SELECT q.private FROM pm_change_log_place(r.organization_id, r.project_id) q));
        IF FOUND THEN
            v_parts := v_parts || jsonb_build_object('repeat', v_one);
        END IF;
    END IF;
    RETURN v_parts;
END
$fn$;

-- ── 2. What a row is about ─────────────────────────────────────────────────

-- The task that a link or a contract names: the live row first, then its `delete` row
-- of this transaction. With neither one, private with no name (§3.8a.7 item 2). It
-- always gives one row.
CREATE OR REPLACE FUNCTION pm_change_log_task_place(p_org uuid, p_task uuid)
RETURNS TABLE (title text, ref text, project uuid, place text, private boolean, owner text)
LANGUAGE plpgsql STABLE ROWS 1 SET search_path = public, pg_temp AS $fn$
BEGIN
    SELECT left(t.title, 1000), '#' || t.task_number, t.project_id
      INTO title, ref, project
      FROM pm_tasks t WHERE t.id = p_task;
    IF FOUND THEN
        SELECT p.name, p.private, p.owner INTO place, private, owner
          FROM pm_change_log_place(p_org, project) p;
    ELSE
        SELECT l.labels ->> 'title', l.labels ->> 'ref', l.project_id,
               l.labels ->> 'project', l.is_private, l.private_owner
          INTO title, ref, project, place, private, owner
          FROM pm_change_log l
         WHERE l.organization_id = p_org AND l.task_id = p_task
           AND l.entity = 'task' AND l.action = 'delete'
           AND l.tx_id = (pg_current_xact_id()::text)::bigint
         ORDER BY l.seq DESC LIMIT 1;
        IF NOT FOUND THEN
            private := true;
        END IF;
    END IF;
    RETURN NEXT;
END
$fn$;

-- The kind, the ids, the names and the private answer of one row of a table. A row
-- with no project belongs to the whole organization, so it is shared.
CREATE OR REPLACE FUNCTION pm_change_log_part(p_table text, p_org uuid, p_row jsonb)
RETURNS TABLE (entity text, entity_key text, project uuid, task uuid, labels jsonb,
               private boolean, owner text)
LANGUAGE plpgsql STABLE ROWS 1 SET search_path = public, pg_temp AS $fn$
DECLARE
    v_one record;
    v_two record;
BEGIN
    IF p_table IN ('pm_task_links', 'pm_epic_contracts') THEN
        task := (p_row ->> CASE p_table WHEN 'pm_task_links' THEN 'source_task_id'
                                        ELSE 'task_id' END)::uuid;
        SELECT * INTO v_one FROM pm_change_log_task_place(p_org, task);
        project := v_one.project; private := v_one.private; owner := v_one.owner;
        labels := jsonb_build_object(
            'title', v_one.title, 'ref', v_one.ref, 'project', v_one.place);
        IF p_table = 'pm_epic_contracts' THEN
            entity := 'contract';
        ELSE
            -- The key is the other task, so its story finds this row too.
            entity := 'link'; entity_key := p_row ->> 'target_task_id';
            SELECT * INTO v_two FROM pm_change_log_task_place(p_org, entity_key::uuid);
            labels := labels || jsonb_build_object(
                'link', p_row ->> 'link_type', 'target', v_two.title, 'target_ref', v_two.ref);
            private := private OR v_two.private;
            owner := coalesce(owner, v_two.owner);
        END IF;
    ELSE
        entity := CASE p_table
            WHEN 'pm_task_statuses' THEN 'status' WHEN 'pm_task_types' THEN 'type'
            WHEN 'pm_custom_fields' THEN 'field' WHEN 'pm_tags' THEN 'tag'
            WHEN 'pm_recurrences' THEN 'repeat' WHEN 'pm_project_authorities' THEN 'authority'
            WHEN 'pm_answer_stand_ins' THEN 'stand_in' WHEN 'pm_agent_policies' THEN 'policy'
            WHEN 'pm_agent_guidance' THEN 'guidance' ELSE p_table END;
        project := (p_row ->> 'project_id')::uuid;
        -- The key is the page, the person who may answer, or the lane, member or box of a
        -- policy. A page has its own readers, so the row holds its id and no title.
        entity_key := coalesce(p_row ->> 'page_id', p_row ->> 'stand_in', p_row ->> 'scope_ref');
        labels := jsonb_build_object('title', left(coalesce(
            p_row ->> 'name', p_row ->> 'freq', p_row ->> 'giver', p_row ->> 'key',
            p_row ->> 'kind'), 1000));
        IF project IS NULL THEN
            private := false;
        ELSE
            SELECT * INTO v_one FROM pm_change_log_place(p_org, project);
            private := v_one.private; owner := v_one.owner;
            labels := labels || jsonb_build_object('project', v_one.name);
        END IF;
    END IF;
    labels := jsonb_strip_nulls(labels);
    RETURN NEXT;
END
$fn$;

-- ── 3. The writer ──────────────────────────────────────────────────────────
-- The rules of pm_change_log_write (915) hold here too: the rights of the writer,
-- no RETURNING, and `jit = off`.
CREATE OR REPLACE FUNCTION pm_change_log_write_part() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp SET jit = off AS $fn$
DECLARE
    -- §3.8a.6. A new order of the lanes changes only `position`. `note_read_at` says
    -- that somebody read a note, and `occurrences_made` counts the repeats. The row of
    -- the next task shows a repeat. ⚠️ `quote` holds the words of a page, and a page has
    -- its own readers. A shared row must not keep them for a year.
    c_left    constant text[] := ARRAY[
        'updated_at', 'position', 'note_read_at', 'occurrences_made', 'quote'];
    v_actor   text := left(nullif(current_setting('app.actor', true), ''), 320);
    v_behalf  text := left(nullif(current_setting('app.on_behalf_of', true), ''), 320);
    v_stamp   text := left(nullif(current_setting('app.stamp', true), ''), 400);
    v_channel text := coalesce(nullif(current_setting('app.channel', true), ''), 'direct');
    v_table   constant text := TG_TABLE_NAME;
    v_part    record;
    v_row     jsonb;
BEGIN
    IF v_channel NOT IN ('app', 'chat', 'agent', 'import', 'automation', 'direct') THEN
        v_channel := 'app';
    END IF;

    IF TG_OP = 'DELETE' THEN
        -- The tenant itself is gone, so there is nothing to keep (168).
        IF NOT EXISTS (SELECT 1 FROM organization o WHERE o.id = OLD.organization_id) THEN
            RETURN OLD;
        END IF;
        v_row := to_jsonb(OLD);
        -- No parent means a cascade, and the row of the parent holds this one. A link
        -- has two parents, and one that stays is enough for a row.
        IF v_table = 'pm_task_links' THEN
            IF NOT EXISTS (SELECT 1 FROM pm_tasks t WHERE t.id IN (
                    (v_row ->> 'source_task_id')::uuid, (v_row ->> 'target_task_id')::uuid)) THEN
                RETURN OLD;
            END IF;
        ELSIF v_table = 'pm_epic_contracts' THEN
            IF NOT EXISTS (SELECT 1 FROM pm_tasks t
                            WHERE t.id = (v_row ->> 'task_id')::uuid) THEN
                RETURN OLD;
            END IF;
        ELSIF v_row ->> 'project_id' IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM pm_projects p WHERE p.id = (v_row ->> 'project_id')::uuid) THEN
            RETURN OLD;
        END IF;
        SELECT * INTO v_part FROM pm_change_log_part(v_table, OLD.organization_id, v_row);
        v_row := v_row - c_left;
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, task_id, action, actor,
            on_behalf_of, channel, stamp, before, labels, cut, is_private, private_owner
        ) VALUES (
            OLD.organization_id, v_part.entity,
            coalesce(v_row ->> 'id', v_row ->> 'task_id')::uuid, v_part.entity_key,
            v_part.project, v_part.task, 'delete', v_actor, v_behalf, v_channel, v_stamp,
            pm_change_log_short(v_row), v_part.labels, pm_change_log_cut(v_row, NULL),
            v_part.private, v_part.owner);
        RETURN OLD;
    END IF;

    IF TG_OP = 'INSERT' THEN
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, task_id, action, actor,
            on_behalf_of, channel, stamp, after, labels, cut, is_private, private_owner
        )
        SELECT r.org, k.entity, r.id, k.entity_key, k.project, k.task, 'create', v_actor,
               v_behalf, v_channel, v_stamp, pm_change_log_short(r.side - c_left), k.labels,
               pm_change_log_cut(NULL, r.side - c_left), k.private, k.owner
          FROM (SELECT n.organization_id AS org, to_jsonb(n) AS side,
                       coalesce(to_jsonb(n) ->> 'id', to_jsonb(n) ->> 'task_id')::uuid AS id
                  FROM new_rows n) r
         CROSS JOIN LATERAL pm_change_log_part(v_table, r.org, r.side) k
         ORDER BY r.id;
        RETURN NULL;
    END IF;

    -- A statement that touched no row still starts this trigger.
    IF NOT EXISTS (SELECT 1 FROM new_rows) THEN
        RETURN NULL;
    END IF;
    -- The FULL JOIN is for a direct fix that changes an id: it gives a delete row and
    -- a create row, and no change is lost.
    INSERT INTO pm_change_log (
        organization_id, entity, entity_id, entity_key, project_id, task_id, action, actor,
        on_behalf_of, channel, stamp, before, after, labels, cut, is_private, private_owner
    )
    SELECT r.org, k.entity, r.id, k.entity_key, k.project, k.task, s.action, v_actor,
           v_behalf, v_channel, v_stamp, pm_change_log_short(s.old_side),
           pm_change_log_short(s.new_side), k.labels,
           pm_change_log_cut(s.old_side, s.new_side), s.private,
           CASE WHEN s.private THEN coalesce(kn.owner, ko.owner) END
      FROM (
        SELECT coalesce(n.id, o.id) AS id, coalesce(n.org, o.org) AS org,
               o.side AS old_side, n.side AS new_side
          FROM (SELECT organization_id AS org, to_jsonb(a) AS side,
                       coalesce(to_jsonb(a) ->> 'id', to_jsonb(a) ->> 'task_id')::uuid AS id
                  FROM old_rows a) o
          FULL JOIN (SELECT organization_id AS org, to_jsonb(b) AS side,
                       coalesce(to_jsonb(b) ->> 'id', to_jsonb(b) ->> 'task_id')::uuid AS id
                  FROM new_rows b) n ON n.id = o.id
        OFFSET 0
      ) r
      LEFT JOIN LATERAL (SELECT q.* FROM pm_change_log_part(v_table, r.org, r.old_side) q
                          WHERE r.old_side IS NOT NULL) ko ON true
      LEFT JOIN LATERAL (SELECT q.* FROM pm_change_log_part(v_table, r.org, r.new_side) q
                          WHERE r.new_side IS NOT NULL) kn ON true
     CROSS JOIN LATERAL pm_change_log_sides(
         r.old_side - c_left, r.new_side - c_left,
         coalesce(ko.private, kn.private), coalesce(kn.private, ko.private)) s
     -- The row that keeps only the old side names only what the team saw.
     CROSS JOIN LATERAL (SELECT ko.* WHERE s.new_side IS NULL
                         UNION ALL SELECT kn.* WHERE s.new_side IS NOT NULL) k
     WHERE r.old_side - c_left IS DISTINCT FROM r.new_side - c_left
       AND EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
     ORDER BY r.id, s.ord;
    RETURN NULL;
END
$fn$;

DO $do$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['pm_task_statuses', 'pm_task_types', 'pm_custom_fields',
                             'pm_tags', 'pm_task_links', 'pm_recurrences',
                             'pm_epic_contracts', 'pm_project_authorities',
                             'pm_answer_stand_ins', 'pm_agent_policies',
                             'pm_agent_guidance'] LOOP
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER %I AFTER INSERT ON %I REFERENCING NEW TABLE AS new_rows'
            ' FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_part()',
            'trg_' || t || '_log_insert', t);
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER %I AFTER UPDATE ON %I REFERENCING OLD TABLE AS old_rows'
            ' NEW TABLE AS new_rows'
            ' FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_part()',
            'trg_' || t || '_log_update', t);
        EXECUTE format(
            'CREATE OR REPLACE TRIGGER %I BEFORE DELETE ON %I'
            ' FOR EACH ROW EXECUTE FUNCTION pm_change_log_write_part()',
            'trg_' || t || '_log_delete', t);
    END LOOP;
END
$do$;

COMMENT ON TABLE pm_change_log IS
    'WS-39 LOG-3 to LOG-5: one change of one project, grant, task or assignee, or of a '
    'status, type, field, tag, link, repeat rule, epic contract, pinned page, answer '
    'stand-in, agent policy or agent rule. Kept for one year, also after a delete. Only the trigger functions pm_change_log_write, '
    'pm_change_log_write_task and pm_change_log_write_part write it. '
    'project_management_app.md §3.8a.';

COMMIT;
