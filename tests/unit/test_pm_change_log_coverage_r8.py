"""LOG-3 (task 7215, WS-39): no table and no column goes round the change log.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.12, "The coverage
fence". It fails in four cases. This file holds cases 1 and 2, on a real
database (R8). ``test_pm_change_log_writers.py`` holds cases 3 and 4, on the
source.

1. A ``pm_`` table has no log trigger for insert, update and delete, and
   :data:`EXEMPT` gives no reason.
2. A logged table has a column that is on neither list of :data:`COLUMNS`.

**When it fails.** A new table: add the triggers, or give a reason in
:data:`EXEMPT`. A new column: put it in ``saved`` or ``left``. A ``left`` column
also needs a new trigger function (:data:`WRITTEN_BY`) that names it. With no database URL,
both cases skip, and a skip is not a pass.
"""
from __future__ import annotations

import re

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_pm_change_log_writers import WRITERS

#: Each logged table: the columns in the log, and the columns that stay out.
COLUMNS: dict[str, dict[str, set[str]]] = {
    "pm_projects": {
        "saved": {
            "id", "organization_id", "name", "description", "parent_project_id",
            "task_prefix", "status", "lead", "source", "created_by", "created_at",
            "archived_at", "archived_root_id", "personal_owner", "sealed_at",
            "archive_after_months", "close_after_months", "timezone", "kind", "icon",
            "icon_slot", "owns_statuses", "work_style"},
        "left": {"updated_at", "position", "clickup_id", "clickup_kind"},
    },
    "pm_project_grants": {
        "saved": {"id", "organization_id", "project_id", "subject", "role",
                  "created_by", "created_at"},
        "left": set(),
    },
    "pm_tasks": {
        "saved": {
            "id", "organization_id", "project_id", "root_project_id", "task_number",
            "parent_task_id", "type_id", "status_id", "title", "description", "importance",
            "leveraged", "estimate_mins", "start_date", "due_at", "completed_at", "tags",
            "created_by", "source", "created_at", "archived_at", "custom_fields",
            "recurrence_id", "recurrence_copy", "merged_into_task_id", "merged_at",
            "merged_by", "origin", "check_text", "goal_task_id", "agent_reviewer",
            "agent_review_requested_at"},
        "left": {"updated_at", "fields_at", "recurrence_spawned_at", "check_last_run_at",
                 "check_last_result", "check_last_evidence", "clickup_id",
                 "clickup_snapshot", "clickup_synced_at"},
    },
    "pm_task_assignees": {
        "saved": {"task_id", "assignee", "assigned_by", "assigned_at", "organization_id"},
        "left": set(),
    },
    "pm_task_statuses": {
        "saved": {"id", "project_id", "name", "color", "category", "is_default", "created_at",
                  "organization_id"},
        "left": {"position", "updated_at"},
    },
    "pm_task_types": {
        "saved": {"id", "project_id", "name", "icon", "color", "is_default", "is_system",
                  "created_at", "organization_id", "is_epic", "is_goal"},
        "left": {"updated_at"},
    },
    "pm_custom_fields": {
        "saved": {"id", "project_id", "field_key", "name", "description", "field_type",
                  "options", "created_by", "created_at", "organization_id", "required"},
        "left": {"position", "updated_at"},
    },
    "pm_tags": {
        "saved": {"id", "project_id", "name", "color", "description", "created_by",
                  "created_at", "organization_id"},
        "left": {"updated_at"},
    },
    "pm_task_links": {
        "saved": {"id", "source_task_id", "target_task_id", "link_type", "created_by",
                  "created_at", "organization_id", "note"},
        "left": {"note_read_at"},
    },
    "pm_recurrences": {
        "saved": {"id", "project_id", "freq", "interval", "weekdays", "day_of_month",
                  "month_of_year", "anchor", "until_at", "max_occurrences",
                  "created_by", "created_at", "organization_id"},
        "left": {"occurrences_made", "updated_at"},
    },
    "pm_epic_contracts": {
        "saved": {"task_id", "organization_id", "outcome", "acceptance", "out_of_scope",
                  "risk_tier", "appetite_credits", "appetite_review_hours", "workstream",
                  "spec_link", "updated_by", "created_at"},
        "left": {"updated_at"},
    },
    "pm_project_authorities": {
        "saved": {"id", "organization_id", "project_id", "page_id", "page_version", "pinned_by",
                  "pinned_at", "state", "removed_by", "removed_at"},
        "left": set(),
    },
    "pm_answer_stand_ins": {
        "saved": {"id", "organization_id", "giver", "stand_in", "created_at", "created_via",
                  "expires_at", "revoked_at", "revoked_by"},
        "left": set(),
    },
    "pm_agent_policies": {
        "saved": {"id", "organization_id", "scope_kind", "project_id", "scope_ref", "tier",
                  "key", "value", "version", "written_by", "written_at"},
        "left": set(),
    },
    "pm_agent_guidance": {
        "saved": {"id", "organization_id", "project_id", "kind", "rule_key", "version", "body",
                  "written_by", "written_at", "source_page_id", "source_page_version",
                  "level", "state", "proposed_by"},
        "left": {"quote"},
    },
}

#: The trigger function that writes each logged table.
WRITTEN_BY = {
    "pm_projects": "pm_change_log_write", "pm_project_grants": "pm_change_log_write",
    "pm_tasks": "pm_change_log_write_task", "pm_task_assignees": "pm_change_log_write_task",
    **dict.fromkeys(("pm_task_statuses", "pm_task_types", "pm_custom_fields", "pm_tags",
                     "pm_task_links", "pm_recurrences", "pm_epic_contracts",
                     "pm_project_authorities", "pm_answer_stand_ins", "pm_agent_policies",
                     "pm_agent_guidance"),
                    "pm_change_log_write_part"),
}

_RUNS = "a record of agent runs, with its own history (§3.8a.6)"
_CYCLE = "cycles are not in the log (§3.8a.6)"
_GITHUB = "a GitHub mirror (§3.8a.6)"
_DERIVED = "the server derives it, and it can make it again"
_OWN = "a row is itself a record of one act, with its person and its time"
#: Each ``pm_`` table with no log trigger, and the reason.
EXEMPT: dict[str, str] = {
    "pm_change_log": "the log itself",
    "pm_activities": "the feed of members, and comments are not in the log (§3.8a.6)",
    "pm_task_attachments": "files are not in the log (§3.8a.6)",
    "pm_task_watchers": "watchers are not in the log (§3.8a.6)",
    "pm_project_watchers": "watchers are not in the log (§3.8a.6)",
    "pm_task_personal": "a personal plan is not in the log (§3.8a.6)",
    "pm_views": "views are not in the log (§3.8a.6)",
    "pm_view_task_positions": "views are not in the log (§3.8a.6)",
    "pm_view_user_state": "views are not in the log (§3.8a.6)",
    "pm_cycles": _CYCLE, "pm_cycle_tasks": _CYCLE, "pm_cycle_capacity": _CYCLE,
    "pm_cycle_committed": _CYCLE,
    "pm_agent_runs": _RUNS, "pm_agent_run_activities": _RUNS, "pm_agent_run_notices": _RUNS,
    "pm_agent_run_seen": _RUNS, "pm_agent_run_starts": _RUNS, "pm_agent_run_strands": _RUNS,
    "pm_agent_run_log": _RUNS,
    "pm_agent_dispatches": _RUNS, "pm_agent_dispatch_runs": _RUNS,
    "pm_github_issues": _GITHUB, "pm_github_repos": _GITHUB, "pm_github_writeback": _GITHUB,
    "pm_release_events": _GITHUB,
    "pm_task_refs": "links to outside pages, and the feed names each one",
    "pm_task_counters": _DERIVED, "pm_task_vectors": _DERIVED,
    "pm_alignment_findings": _DERIVED,
    "pm_task_tombstones": "the record of deleted tasks for the sync of clients",
    "pm_notifications": "a message to one member",
    "pm_import_runs": _OWN, "pm_member_switch_runs": _OWN, "pm_plan_applies": _OWN,
    "pm_template_applies": _OWN, "pm_project_updates": _OWN, "pm_decisions": _OWN,
    "pm_sequence_reservations": _OWN,
    "pm_project_sequences": "a counter, and pm_sequence_reservations records each number",
    "pm_intake": "a request before it is a task",
    "pm_templates": "a template holds no project work",
    "pm_reports": "a report is made from the work", "pm_report_recipients":
        "the list of readers of a report",
}

def test_the_lists_agree() -> None:
    assert set(WRITERS) == set(COLUMNS) == set(WRITTEN_BY)
    assert not set(COLUMNS) & set(EXEMPT), "a logged table is not exempt"
    assert all(reason.strip() for reason in EXEMPT.values())


# ── Cases 1 and 2: the real catalog ─────────────────────────────────────────


@pytest.fixture(scope="module")
def catalog():
    """A read-only connection to a copy of the full ladder."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    name = f"{admin_url.database}_logcoverage"
    w._clone_promoted_database(admin_url, name)
    engine = create_engine(admin_url.set(database=name), future=True)
    with engine.connect() as c:
        yield c
    engine.dispose()
    w._drop_database(admin_url, name)


@w._DB_GATE
def test_1_each_table_has_its_triggers_or_a_reason(catalog) -> None:
    tables = set(catalog.execute(text(
        "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')"
        " AND c.relname LIKE 'pm\\_%'")).scalars())
    # tgtype: 4 INSERT, 8 DELETE, 16 UPDATE. `O` is a trigger that is on.
    logged: dict[str, int] = {}
    for table, writer, kind in catalog.execute(text(
            "SELECT t.tgrelid::regclass::text, p.proname, t.tgtype FROM pg_trigger t"
            " JOIN pg_proc p ON p.oid = t.tgfoid"
            " WHERE p.proname LIKE 'pm\\_change\\_log\\_write%' AND t.tgenabled = 'O'")):
        assert WRITTEN_BY[table] == writer
        logged[table] = logged.get(table, 0) | (kind & 28)
    # A table with only some of the three events fails here too.
    assert logged == dict.fromkeys(COLUMNS, 28)
    assert tables - set(logged) - set(EXEMPT) == set(), (
        "a new pm_ table: give it log triggers, or a reason in EXEMPT")
    assert set(EXEMPT) - tables == set(), "this table exists no more"


@w._DB_GATE
@pytest.mark.parametrize("table", sorted(COLUMNS))
def test_2_each_column_of_a_logged_table_is_decided(catalog, table) -> None:
    real = set(catalog.execute(text(
        "SELECT attname FROM pg_attribute WHERE attrelid = CAST(:t AS regclass)"
        " AND attnum > 0 AND NOT attisdropped"), {"t": table}).scalars())
    lists = COLUMNS[table]
    assert not lists["saved"] & lists["left"]
    assert real == lists["saved"] | lists["left"], "put the new column on one list"
    source = catalog.execute(text(
        "SELECT prosrc FROM pg_proc WHERE proname = :f"), {"f": WRITTEN_BY[table]}).scalar_one()
    named = re.search(r"c_left\s+constant text\[\] := ARRAY\[([^\]]*)\]", source)
    assert named, "the trigger function names its left-out columns in c_left"
    assert real & set(re.findall(r"'(\w+)'", named.group(1))) == lists["left"]
