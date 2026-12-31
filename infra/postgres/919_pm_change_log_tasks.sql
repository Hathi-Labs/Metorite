-- ============================================================================
-- 919_pm_change_log_tasks.sql -- WS-39 LOG-4, task 7216
--
-- project-docs/specs/project_management_app.md §3.8a.5 to §3.8a.7 (D288).
-- pm_change_log (915) now also holds each change of a task and of its people.
--
-- 1. The three pure helpers of 915, with the same answers and less time.
-- 2. pm_change_log_write (915) again. ONE thing is new: the `delete` row of a
--    project also carries its statuses and its types.
-- 3. The read helpers for a parent that can be gone in the same transaction.
-- 4. pm_change_log_write_task, and the triggers of pm_tasks and pm_task_assignees.
--
-- A NEW COLUMN of pm_tasks or pm_task_assignees is saved by default. To leave one
-- out, add it to `c_left` in a new pm_change_log_write_task, and to the list in
-- tests/unit/test_pm_change_log_coverage_r8.py. The fence asks you to decide.
--
-- THE OFF SWITCH. The write has no flag (§3.8a.5 item 8). If a trigger breaks a
-- write, the operator runs the line of that trigger:
--
--   ALTER TABLE pm_tasks          DISABLE TRIGGER trg_pm_tasks_log_insert;
--   ALTER TABLE pm_tasks          DISABLE TRIGGER trg_pm_tasks_log_update;
--   ALTER TABLE pm_tasks          DISABLE TRIGGER trg_pm_tasks_log_delete;
--   ALTER TABLE pm_task_assignees DISABLE TRIGGER trg_pm_task_assignees_log_insert;
--   ALTER TABLE pm_task_assignees DISABLE TRIGGER trg_pm_task_assignees_log_update;
--   ALTER TABLE pm_task_assignees DISABLE TRIGGER trg_pm_task_assignees_log_delete;
--
-- R6: this file only adds objects and replaces four functions with wider or faster ones. Old
-- code meets the new triggers with no change. The number is taken at build time
-- (R1). Check it again at merge. The tests find this file by CONTENT.
--
-- Fences: tests/unit/test_pm_change_log_privacy_r8.py and
-- tests/unit/test_pm_change_log_coverage_r8.py (R8, both), and
-- tests/unit/test_pm_change_log_writers.py (the source).
-- ============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

-- ── 1. The three pure helpers of 915, faster ───────────────────────────────
-- The same answers. A bulk edit of tasks writes one statement for each task, so the
-- time of one log row counts here. An SQL function starts a query for each call, and
-- a plpgsql function returns at once when there is nothing to cut. For one task the
-- log took 0.9 ms before this, and about 0.4 ms after it (PostgreSQL 16, 2026-12-31).

-- One pass over the keys. Both sides are the same row type, so they hold the same keys.
CREATE OR REPLACE FUNCTION pm_change_log_sides(
    p_old jsonb, p_new jsonb, p_was_private boolean, p_now_private boolean
) RETURNS TABLE (ord integer, action text, old_side jsonb, new_side jsonb, private boolean)
LANGUAGE plpgsql IMMUTABLE ROWS 2 SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
    ord := 1;
    IF p_old IS NULL THEN
        action := 'create'; new_side := p_new; private := p_now_private;
        RETURN NEXT;
    ELSIF p_new IS NULL THEN
        action := 'delete'; old_side := p_old; private := p_was_private;
        RETURN NEXT;
    ELSIF p_old IS DISTINCT FROM p_new THEN
        SELECT jsonb_object_agg(e.key, e.value), jsonb_object_agg(e.key, p_new -> e.key)
          INTO old_side, new_side
          FROM jsonb_each(p_old) e WHERE e.value IS DISTINCT FROM p_new -> e.key;
        action := 'change'; private := p_was_private OR p_now_private;
        RETURN NEXT;
        IF p_was_private AND NOT p_now_private THEN
            ord := 2; action := 'became_shared'; private := false;
            old_side := NULL; new_side := p_new;
            RETURN NEXT;
        ELSIF p_now_private AND NOT p_was_private THEN
            ord := 2; action := 'became_private'; private := false;
            old_side := p_old; new_side := NULL;
            RETURN NEXT;
        END IF;
    END IF;
END
$fn$;

CREATE OR REPLACE FUNCTION pm_change_log_short(p_side jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
    IF p_side IS NULL OR octet_length(p_side::text) <= 100000 THEN
        RETURN p_side;
    END IF;
    RETURN (SELECT jsonb_object_agg(e.key, CASE
                WHEN jsonb_typeof(e.value) = 'string'
                    THEN to_jsonb(left(e.value #>> '{}', 100000))
                WHEN length(e.value::text) <= 100000 THEN e.value
                WHEN jsonb_typeof(e.value) = 'object'
                    THEN (SELECT jsonb_object_agg(k, NULL) FROM jsonb_object_keys(e.value) k)
                ELSE '[]'::jsonb END)
              FROM jsonb_each(p_side) e);
END
$fn$;

CREATE OR REPLACE FUNCTION pm_change_log_cut(p_old jsonb, p_new jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
    IF coalesce(octet_length(p_old::text), 0) <= 100000
       AND coalesce(octet_length(p_new::text), 0) <= 100000 THEN
        RETURN NULL;
    END IF;
    RETURN (SELECT jsonb_object_agg(s.key, s.len) FROM (
                SELECT e.key, max(length(e.value #>> '{}')) AS len
                  FROM (SELECT * FROM jsonb_each(p_old)
                        UNION ALL SELECT * FROM jsonb_each(p_new)) e
                 GROUP BY e.key) s
             WHERE s.len > 100000);
END
$fn$;

-- ── 2. The writer of projects and grants, with the lanes of a project ──────

-- What the `delete` row of a project carries, because the database removes these rows
-- after it, and the lanes before the tasks that use them. A later slice replaces this
-- small function, and not the trigger function.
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
              FROM pm_task_types y WHERE y.project_id = p_project), '[]'::jsonb))
$fn$;

CREATE OR REPLACE FUNCTION pm_change_log_write() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp SET jit = off AS $fn$
DECLARE
    -- §3.8a.6: each other column is saved, a new one too. The fence asks the
    -- author of a new column to decide.
    c_left    constant text[] := ARRAY['updated_at', 'position', 'clickup_id', 'clickup_kind'];
    -- A reused connection gives '' for a setting that is not set, so NULLIF.
    v_actor   text := left(nullif(current_setting('app.actor', true), ''), 320);
    v_behalf  text := left(nullif(current_setting('app.on_behalf_of', true), ''), 320);
    v_stamp   text := left(nullif(current_setting('app.stamp', true), ''), 400);
    v_channel text := coalesce(nullif(current_setting('app.channel', true), ''), 'direct');
    v_project record;
    v_old     jsonb;
BEGIN
    IF v_channel NOT IN ('app', 'chat', 'agent', 'import', 'automation', 'direct') THEN
        v_channel := 'app';
    END IF;

    IF TG_OP = 'DELETE' THEN
        -- The tenant itself is gone, so there is nothing to keep (168).
        IF NOT EXISTS (SELECT 1 FROM organization o WHERE o.id = OLD.organization_id) THEN
            RETURN OLD;
        END IF;
        v_old := to_jsonb(OLD) - c_left;
        IF TG_TABLE_NAME = 'pm_projects' THEN
            v_old := v_old || pm_change_log_project_parts(OLD.id);
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'project', OLD.id, OLD.id, 'delete', v_actor, v_behalf,
                v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_build_object('title', left(OLD.name, 1000), 'status', OLD.status,
                                   'type', OLD.kind),
                pm_change_log_cut(v_old, NULL),
                OLD.personal_owner IS NOT NULL OR OLD.sealed_at IS NOT NULL,
                lower(OLD.personal_owner));
        ELSE
            SELECT p.name, p.personal_owner, p.sealed_at INTO v_project
              FROM pm_projects p WHERE p.id = OLD.project_id;
            -- No project means a cascade. The row of the project holds the grant.
            IF NOT FOUND THEN
                RETURN OLD;
            END IF;
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, entity_key, project_id, action, actor,
                on_behalf_of, channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'grant', OLD.id, OLD.subject, OLD.project_id, 'delete',
                v_actor, v_behalf, v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_build_object('project', left(v_project.name, 1000)),
                pm_change_log_cut(v_old, NULL),
                v_project.personal_owner IS NOT NULL OR v_project.sealed_at IS NOT NULL,
                lower(v_project.personal_owner));
        END IF;
        RETURN OLD;
    END IF;

    -- INSERT and UPDATE. A statement that changed no row costs one test.
    -- The FULL JOIN is for a direct fix that changes an id: it gives a delete
    -- row and a create row, and no change is lost.
    IF TG_TABLE_NAME = 'pm_projects' THEN
        IF TG_OP = 'INSERT' THEN
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, after, labels, cut, is_private, private_owner
            )
            SELECT n.organization_id, 'project', n.id, n.id, 'create', v_actor, v_behalf,
                   v_channel, v_stamp, pm_change_log_short(j.side),
                   jsonb_build_object('title', left(n.name, 1000), 'status', n.status,
                                      'type', n.kind),
                   pm_change_log_cut(NULL, j.side),
                   n.personal_owner IS NOT NULL OR n.sealed_at IS NOT NULL,
                   lower(n.personal_owner)
              FROM new_rows n
             CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
             ORDER BY n.id;
        ELSE
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, action, actor, on_behalf_of,
                channel, stamp, before, after, labels, cut, is_private, private_owner
            )
            SELECT r.org, 'project', r.id, r.id, s.action, v_actor, v_behalf,
                   v_channel, v_stamp, pm_change_log_short(s.old_side),
                   pm_change_log_short(s.new_side),
                   -- The shared row of a project that became private names only
                   -- what the team saw.
                   CASE WHEN s.new_side IS NULL THEN r.old_labels ELSE r.new_labels END,
                   pm_change_log_cut(s.old_side, s.new_side), s.private,
                   CASE WHEN s.private THEN r.owner END
              FROM (
                SELECT coalesce(n.id, o.id) AS id,
                       coalesce(n.organization_id, o.organization_id) AS org,
                       CASE WHEN o.id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                       CASE WHEN n.id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side,
                       jsonb_build_object('title', left(o.name, 1000), 'status', o.status,
                                          'type', o.kind) AS old_labels,
                       jsonb_build_object('title', left(n.name, 1000), 'status', n.status,
                                          'type', n.kind) AS new_labels,
                       o.personal_owner IS NOT NULL OR o.sealed_at IS NOT NULL AS was_private,
                       n.personal_owner IS NOT NULL OR n.sealed_at IS NOT NULL AS now_private,
                       lower(coalesce(n.personal_owner, o.personal_owner)) AS owner
                  FROM old_rows o FULL JOIN new_rows n ON n.id = o.id
              ) r
             CROSS JOIN LATERAL pm_change_log_sides(
                 r.old_side, r.new_side, r.was_private, r.now_private) s
             WHERE EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
             ORDER BY r.id, s.ord;
        END IF;
    ELSIF TG_OP = 'INSERT' THEN
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, action, actor,
            on_behalf_of, channel, stamp, after, labels, cut, is_private, private_owner
        )
        SELECT n.organization_id, 'grant', n.id, n.subject, n.project_id, 'create', v_actor,
               v_behalf, v_channel, v_stamp, pm_change_log_short(j.side),
               CASE WHEN p.id IS NULL THEN '{}'::jsonb
                    ELSE jsonb_build_object('project', left(p.name, 1000)) END,
               pm_change_log_cut(NULL, j.side),
               -- In doubt, private (§3.8a.7 item 2).
               p.id IS NULL OR p.personal_owner IS NOT NULL OR p.sealed_at IS NOT NULL,
               lower(p.personal_owner)
          FROM new_rows n
          LEFT JOIN pm_projects p ON p.id = n.project_id
         CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
         ORDER BY n.id;
    ELSE
        INSERT INTO pm_change_log (
            organization_id, entity, entity_id, entity_key, project_id, action, actor,
            on_behalf_of, channel, stamp, before, after, labels, cut, is_private, private_owner
        )
        SELECT r.org, 'grant', r.id,
               CASE WHEN s.new_side IS NULL THEN r.old_subject ELSE r.new_subject END,
               CASE WHEN s.new_side IS NULL THEN r.old_project ELSE r.new_project END,
               s.action, v_actor, v_behalf, v_channel, v_stamp,
               pm_change_log_short(s.old_side), pm_change_log_short(s.new_side),
               CASE WHEN s.new_side IS NULL THEN r.old_labels ELSE r.new_labels END,
               pm_change_log_cut(s.old_side, s.new_side), s.private,
               CASE WHEN s.private THEN r.owner END
          FROM (
            SELECT coalesce(n.id, o.id) AS id,
                   coalesce(n.organization_id, o.organization_id) AS org,
                   o.subject AS old_subject, n.subject AS new_subject,
                   o.project_id AS old_project, n.project_id AS new_project,
                   CASE WHEN o.id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                   CASE WHEN n.id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side,
                   jsonb_strip_nulls(jsonb_build_object('project', left(po.name, 1000)))
                       AS old_labels,
                   jsonb_strip_nulls(jsonb_build_object('project', left(pn.name, 1000)))
                       AS new_labels,
                   po.id IS NULL OR po.personal_owner IS NOT NULL
                       OR po.sealed_at IS NOT NULL AS was_private,
                   pn.id IS NULL OR pn.personal_owner IS NOT NULL
                       OR pn.sealed_at IS NOT NULL AS now_private,
                   lower(coalesce(pn.personal_owner, po.personal_owner)) AS owner
              FROM old_rows o FULL JOIN new_rows n ON n.id = o.id
              LEFT JOIN pm_projects po ON po.id = o.project_id
              LEFT JOIN pm_projects pn ON pn.id = n.project_id
          ) r
         CROSS JOIN LATERAL pm_change_log_sides(
             r.old_side, r.new_side, r.was_private, r.now_private) s
         WHERE EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
         ORDER BY r.id, s.ord;
    END IF;
    RETURN NULL;
END
$fn$;

-- ── 3. Parents that can be gone ────────────────────────────────────────────
-- The `delete` rows of the projects that THIS transaction deleted. The task trigger
-- calls it two or three times for each task of a project delete, so it needs its own
-- index. ⚠️ idx_pm_change_log_deletes (915) also holds the rows of the tasks that are
-- gone already. With that one, a delete takes time that grows with the SQUARE of the
-- number of tasks. The organization test stays: inside a cascade the function runs
-- below row security (§3.8a.5 item 3).
CREATE INDEX IF NOT EXISTS idx_pm_change_log_gone_projects
    ON pm_change_log (organization_id, tx_id)
    WHERE action = 'delete' AND entity = 'project';

CREATE OR REPLACE FUNCTION pm_change_log_gone_projects(p_org uuid)
RETURNS TABLE (project uuid, row_before jsonb, private boolean, owner text)
LANGUAGE sql STABLE ROWS 2 SET search_path = public, pg_temp AS $fn$
    SELECT l.project_id, l.before, l.is_private, l.private_owner
      FROM pm_change_log l
     WHERE l.organization_id = p_org
       AND l.action = 'delete' AND l.entity = 'project'
       AND l.tx_id = (pg_current_xact_id()::text)::bigint
     ORDER BY l.seq
$fn$;

-- The name and the private answer of a project: the live row first, then its
-- `delete` row of this transaction. With neither one, private with no owner
-- (§3.8a.7 item 2). It always gives one row.
CREATE OR REPLACE FUNCTION pm_change_log_place(p_org uuid, p_project uuid)
RETURNS TABLE (name text, private boolean, owner text)
LANGUAGE plpgsql STABLE ROWS 1 SET search_path = public, pg_temp AS $fn$
BEGIN
    SELECT left(p.name, 1000), p.personal_owner IS NOT NULL OR p.sealed_at IS NOT NULL,
           lower(p.personal_owner)
      INTO name, private, owner
      FROM pm_projects p WHERE p.id = p_project;
    IF NOT FOUND THEN
        SELECT left(g.row_before ->> 'name', 1000), g.private, g.owner
          INTO name, private, owner
          FROM pm_change_log_gone_projects(p_org) g WHERE g.project = p_project LIMIT 1;
        IF NOT FOUND THEN
            name := NULL; private := true; owner := NULL;
        END IF;
    END IF;
    RETURN NEXT;
END
$fn$;

-- The name of a status (`statuses`) or of a type (`types`). A task can use the
-- lane of a parent project, so the fallback reads each `delete` row of this
-- transaction. A shared row takes no name from a private project, live or gone.
CREATE OR REPLACE FUNCTION pm_change_log_lane(
    p_org uuid, p_list text, p_id uuid, p_private boolean
) RETURNS text
LANGUAGE plpgsql STABLE SET search_path = public, pg_temp AS $fn$
DECLARE
    v_name text;
BEGIN
    IF p_id IS NULL THEN
        RETURN NULL;
    ELSIF p_list = 'statuses' THEN
        SELECT s.name INTO v_name FROM pm_task_statuses s
         WHERE s.id = p_id AND (p_private OR NOT EXISTS (
               SELECT 1 FROM pm_projects p WHERE p.id = s.project_id
                  AND (p.personal_owner IS NOT NULL OR p.sealed_at IS NOT NULL)));
    ELSE
        SELECT y.name INTO v_name FROM pm_task_types y
         WHERE y.id = p_id AND (p_private OR NOT EXISTS (
               SELECT 1 FROM pm_projects p WHERE p.id = y.project_id
                  AND (p.personal_owner IS NOT NULL OR p.sealed_at IS NOT NULL)));
    END IF;
    IF v_name IS NULL THEN
        SELECT e.value ->> 'name' INTO v_name
          FROM pm_change_log_gone_projects(p_org) g
         CROSS JOIN LATERAL jsonb_array_elements(g.row_before -> p_list) e
         WHERE (p_private OR NOT g.private) AND e.value ->> 'id' = p_id::text
         LIMIT 1;
    END IF;
    RETURN left(v_name, 1000);
END
$fn$;

-- What the log row of a task carries from its other tables. LOG-5 replaces this small
-- function, and it uses the other three values: the organization, the repeat rule and
-- the private answer of the row.
CREATE OR REPLACE FUNCTION pm_change_log_task_parts(
    p_org uuid, p_task uuid, p_repeat uuid, p_private boolean
) RETURNS jsonb
LANGUAGE sql STABLE SET search_path = public, pg_temp AS $fn$
    SELECT jsonb_build_object('assignees', coalesce(jsonb_agg(jsonb_build_object(
               'assignee', a.assignee, 'assigned_by', a.assigned_by,
               'assigned_at', a.assigned_at) ORDER BY a.assigned_at, a.assignee), '[]'::jsonb))
      FROM pm_task_assignees a WHERE a.task_id = p_task
$fn$;

-- ── 4. The writer of tasks and of their people ─────────────────────────────
-- The rules of pm_change_log_write (915) hold here too: the rights of the writer,
-- no RETURNING, and `jit = off`.
CREATE OR REPLACE FUNCTION pm_change_log_write_task() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp SET jit = off AS $fn$
DECLARE
    -- §3.8a.6. A comment moves only `updated_at`, so it writes no row. No name
    -- here is a column of pm_task_assignees.
    c_left    constant text[] := ARRAY['updated_at', 'fields_at', 'recurrence_spawned_at',
        'check_last_run_at', 'check_last_result', 'check_last_evidence',
        'clickup_id', 'clickup_snapshot', 'clickup_synced_at'];
    v_actor   text := left(nullif(current_setting('app.actor', true), ''), 320);
    v_behalf  text := left(nullif(current_setting('app.on_behalf_of', true), ''), 320);
    v_stamp   text := left(nullif(current_setting('app.stamp', true), ''), 400);
    v_channel text := coalesce(nullif(current_setting('app.channel', true), ''), 'direct');
    v_task    record;
    v_place   record;
    v_old     jsonb;
    v_twice   boolean;
BEGIN
    IF v_channel NOT IN ('app', 'chat', 'agent', 'import', 'automation', 'direct') THEN
        v_channel := 'app';
    END IF;

    IF TG_OP = 'DELETE' THEN
        -- The tenant itself is gone, so there is nothing to keep (168).
        IF NOT EXISTS (SELECT 1 FROM organization o WHERE o.id = OLD.organization_id) THEN
            RETURN OLD;
        END IF;
        v_old := to_jsonb(OLD) - c_left;
        IF TG_TABLE_NAME = 'pm_tasks' THEN
            SELECT * INTO v_place
              FROM pm_change_log_place(OLD.organization_id, OLD.project_id);
            v_old := v_old || pm_change_log_task_parts(
                OLD.organization_id, OLD.id, OLD.recurrence_id, v_place.private);
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, task_id, action, actor,
                on_behalf_of, channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'task', OLD.id, OLD.project_id, OLD.id, 'delete',
                v_actor, v_behalf, v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_strip_nulls(jsonb_build_object(
                    'title', left(OLD.title, 1000), 'ref', '#' || OLD.task_number,
                    'project', v_place.name,
                    'status', pm_change_log_lane(
                        OLD.organization_id, 'statuses', OLD.status_id, v_place.private),
                    'type', pm_change_log_lane(
                        OLD.organization_id, 'types', OLD.type_id, v_place.private))),
                pm_change_log_cut(v_old, NULL), v_place.private, v_place.owner);
        ELSE
            SELECT k.title, k.task_number, k.project_id INTO v_task
              FROM pm_tasks k WHERE k.id = OLD.task_id;
            -- No task means a cascade. The row of the task holds its people.
            IF NOT FOUND THEN
                RETURN OLD;
            END IF;
            SELECT * INTO v_place
              FROM pm_change_log_place(OLD.organization_id, v_task.project_id);
            INSERT INTO pm_change_log (
                organization_id, entity, entity_key, project_id, task_id, action, actor,
                on_behalf_of, channel, stamp, before, labels, cut, is_private, private_owner
            ) VALUES (
                OLD.organization_id, 'assignee', OLD.assignee, v_task.project_id, OLD.task_id,
                'delete', v_actor, v_behalf, v_channel, v_stamp, pm_change_log_short(v_old),
                jsonb_strip_nulls(jsonb_build_object(
                    'title', left(v_task.title, 1000), 'ref', '#' || v_task.task_number,
                    'project', v_place.name)),
                pm_change_log_cut(v_old, NULL), v_place.private, v_place.owner);
        END IF;
        RETURN OLD;
    END IF;

    IF TG_TABLE_NAME = 'pm_tasks' THEN
        IF TG_OP = 'INSERT' THEN
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, task_id, action, actor,
                on_behalf_of, channel, stamp, after, labels, cut, is_private, private_owner
            )
            SELECT n.organization_id, 'task', n.id, n.project_id, n.id, 'create', v_actor,
                   v_behalf, v_channel, v_stamp, pm_change_log_short(j.side),
                   jsonb_strip_nulls(jsonb_build_object(
                       'title', left(n.title, 1000), 'ref', '#' || n.task_number,
                       'project', p.name,
                       'status', pm_change_log_lane(
                           n.organization_id, 'statuses', n.status_id, p.private),
                       'type', pm_change_log_lane(
                           n.organization_id, 'types', n.type_id, p.private))),
                   pm_change_log_cut(NULL, j.side), p.private, p.owner
              FROM new_rows n
             CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
             CROSS JOIN LATERAL pm_change_log_place(n.organization_id, n.project_id) p
             ORDER BY n.id;
        ELSE
            -- A statement that touched no task still starts this trigger.
            IF NOT EXISTS (SELECT 1 FROM new_rows) THEN
                RETURN NULL;
            END IF;
            -- ⚠️ One statement can change a task TWICE. Three keys of pm_tasks point at
            -- pm_tasks with ON DELETE SET NULL (parent, goal, merged into), and a delete
            -- can use two of them on one task. Then both versions are in the two
            -- transition tables. A version that is in both is a step in between, so the
            -- first and the last version stay, and the task gets one row.
            SELECT count(*) > count(DISTINCT n.id) INTO v_twice FROM new_rows n;
            INSERT INTO pm_change_log (
                organization_id, entity, entity_id, project_id, task_id, action, actor,
                on_behalf_of, channel, stamp, before, after, labels, cut, is_private,
                private_owner
            )
            SELECT r.org, 'task', r.id,
                   CASE WHEN s.new_side IS NULL THEN r.old_project ELSE r.new_project END,
                   r.id, s.action, v_actor, v_behalf, v_channel, v_stamp,
                   pm_change_log_short(s.old_side), pm_change_log_short(x.new_side),
                   CASE WHEN s.new_side IS NULL THEN
                       jsonb_strip_nulls(jsonb_build_object(
                           'title', left(r.old_title, 1000), 'ref', '#' || r.old_number,
                           'project', CASE WHEN po.private IS NULL THEN pn.name
                                           ELSE po.name END,
                           'status', pm_change_log_lane(
                               r.org, 'statuses', r.old_status, s.private),
                           'type', pm_change_log_lane(r.org, 'types', r.old_type, s.private)))
                   ELSE
                       jsonb_strip_nulls(jsonb_build_object(
                           'title', left(r.new_title, 1000), 'ref', '#' || r.new_number,
                           'project', pn.name,
                           'status', pm_change_log_lane(
                               r.org, 'statuses', r.new_status, s.private),
                           'type', pm_change_log_lane(r.org, 'types', r.new_type, s.private)))
                   END,
                   pm_change_log_cut(s.old_side, x.new_side), s.private,
                   CASE WHEN s.private THEN coalesce(pn.owner, po.owner) END
              FROM (
                SELECT coalesce(n.id, o.id) AS id,
                       coalesce(n.organization_id, o.organization_id) AS org,
                       o.project_id AS old_project, n.project_id AS new_project,
                       o.title AS old_title, n.title AS new_title,
                       o.task_number AS old_number, n.task_number AS new_number,
                       o.status_id AS old_status, n.status_id AS new_status,
                       o.type_id AS old_type, n.type_id AS new_type,
                       n.recurrence_id AS new_repeat,
                       CASE WHEN o.id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                       CASE WHEN n.id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side
                  FROM (SELECT * FROM old_rows a WHERE NOT v_twice OR NOT EXISTS (
                            SELECT 1 FROM new_rows b
                             WHERE b.id = a.id AND to_jsonb(b) = to_jsonb(a))) o
                  FULL JOIN (SELECT * FROM new_rows a WHERE NOT v_twice OR NOT EXISTS (
                            SELECT 1 FROM old_rows b
                             WHERE b.id = a.id AND to_jsonb(b) = to_jsonb(a))) n
                    ON n.id = o.id
                -- ⚠️ Load-bearing. Without it the planner folds this query into the outer
                -- one, and it builds both JSON copies again at each use.
                OFFSET 0
              ) r
             CROSS JOIN LATERAL pm_change_log_place(r.org, r.new_project) pn
             -- A task that did not move reads its project once.
              LEFT JOIN LATERAL (
                  SELECT q.* FROM pm_change_log_place(r.org, r.old_project) q
                   WHERE r.old_project IS DISTINCT FROM r.new_project) po ON true
             CROSS JOIN LATERAL pm_change_log_sides(
                 r.old_side, r.new_side, coalesce(po.private, pn.private), pn.private) s
             -- The team that now sees the task also reads who already had it.
             CROSS JOIN LATERAL (SELECT CASE WHEN s.action = 'became_shared'
                 THEN s.new_side || pm_change_log_task_parts(r.org, r.id, r.new_repeat, false)
                 ELSE s.new_side END AS new_side) x
             WHERE r.old_side IS DISTINCT FROM r.new_side
               AND EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
             ORDER BY r.id, s.ord;
        END IF;
    ELSIF TG_OP = 'INSERT' THEN
        INSERT INTO pm_change_log (
            organization_id, entity, entity_key, project_id, task_id, action, actor,
            on_behalf_of, channel, stamp, after, labels, cut, is_private, private_owner
        )
        SELECT n.organization_id, 'assignee', n.assignee, k.project_id, n.task_id, 'create',
               v_actor, v_behalf, v_channel, v_stamp, pm_change_log_short(j.side),
               jsonb_strip_nulls(jsonb_build_object(
                   'title', left(k.title, 1000), 'ref', '#' || k.task_number,
                   'project', p.name)),
               pm_change_log_cut(NULL, j.side), p.private, p.owner
          FROM new_rows n
          LEFT JOIN LATERAL (SELECT t.title, t.task_number, t.project_id
                               FROM pm_tasks t WHERE t.id = n.task_id OFFSET 0) k ON true
         CROSS JOIN LATERAL (SELECT to_jsonb(n) - c_left AS side) j
         CROSS JOIN LATERAL pm_change_log_place(n.organization_id, k.project_id) p
         ORDER BY n.task_id, n.assignee;
    ELSE
        -- The key is the task and the person. So a merge that gives a person to another
        -- task writes a `delete` row there and a `create` row here, each with the
        -- private answer of its own task.
        INSERT INTO pm_change_log (
            organization_id, entity, entity_key, project_id, task_id, action, actor,
            on_behalf_of, channel, stamp, before, after, labels, cut, is_private, private_owner
        )
        SELECT r.org, 'assignee', r.assignee, k.project_id, r.task_id, s.action,
               v_actor, v_behalf, v_channel, v_stamp,
               pm_change_log_short(s.old_side), pm_change_log_short(s.new_side),
               jsonb_strip_nulls(jsonb_build_object(
                   'title', left(k.title, 1000), 'ref', '#' || k.task_number,
                   'project', p.name)),
               pm_change_log_cut(s.old_side, s.new_side), s.private, p.owner
          FROM (
            SELECT coalesce(n.organization_id, o.organization_id) AS org,
                   coalesce(n.task_id, o.task_id) AS task_id,
                   coalesce(n.assignee, o.assignee) AS assignee,
                   CASE WHEN o.task_id IS NOT NULL THEN to_jsonb(o) - c_left END AS old_side,
                   CASE WHEN n.task_id IS NOT NULL THEN to_jsonb(n) - c_left END AS new_side
              FROM old_rows o
              FULL JOIN new_rows n ON n.task_id = o.task_id AND n.assignee = o.assignee
          ) r
          LEFT JOIN LATERAL (SELECT t.title, t.task_number, t.project_id
                               FROM pm_tasks t WHERE t.id = r.task_id OFFSET 0) k ON true
         CROSS JOIN LATERAL pm_change_log_place(r.org, k.project_id) p
         CROSS JOIN LATERAL pm_change_log_sides(
             r.old_side, r.new_side, p.private, p.private) s
         WHERE r.old_side IS DISTINCT FROM r.new_side
           AND EXISTS (SELECT 1 FROM organization g WHERE g.id = r.org)
         ORDER BY r.task_id, r.assignee, s.ord;
    END IF;
    RETURN NULL;
END
$fn$;

CREATE OR REPLACE TRIGGER trg_pm_tasks_log_insert
    AFTER INSERT ON pm_tasks REFERENCING NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_task();
CREATE OR REPLACE TRIGGER trg_pm_tasks_log_update
    AFTER UPDATE ON pm_tasks REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_task();
CREATE OR REPLACE TRIGGER trg_pm_tasks_log_delete
    BEFORE DELETE ON pm_tasks
    FOR EACH ROW EXECUTE FUNCTION pm_change_log_write_task();

CREATE OR REPLACE TRIGGER trg_pm_task_assignees_log_insert
    AFTER INSERT ON pm_task_assignees REFERENCING NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_task();
CREATE OR REPLACE TRIGGER trg_pm_task_assignees_log_update
    AFTER UPDATE ON pm_task_assignees REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
    FOR EACH STATEMENT EXECUTE FUNCTION pm_change_log_write_task();
CREATE OR REPLACE TRIGGER trg_pm_task_assignees_log_delete
    BEFORE DELETE ON pm_task_assignees
    FOR EACH ROW EXECUTE FUNCTION pm_change_log_write_task();

COMMENT ON TABLE pm_change_log IS
    'WS-39 LOG-3 and LOG-4: one change of one project, grant, task or assignee, kept for '
    'one year, also after a delete. Only the trigger functions pm_change_log_write and '
    'pm_change_log_write_task write it. project_management_app.md §3.8a.';

COMMIT;
