"""LOG-3 (task 7215, WS-39): no table and no writer goes round the change log.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.12, "The coverage
fence". It fails in four cases:

1. A ``pm_`` table of the real database has no log trigger for insert, update and
   delete, and :data:`EXEMPT` gives no reason. (R8)
2. A logged table has a column that is on neither list of :data:`COLUMNS`. (R8)
3. A module writes a logged table and is not in :data:`WRITERS`.
4. Code outside the migrations turns a trigger off, empties a ``pm_`` table, sets
   ``session_replication_role``, or names the log outside the known files.

**When it fails.** A new table: add the triggers, or give a reason in
:data:`EXEMPT`. A new column: put it in ``saved`` or ``left``. A ``left`` column
also needs a new ``pm_change_log_write`` that names it. A new writer: name who
acts (``bind_actor`` or ``acting_as``), then add the file. A job that binds
another organization inside a request must name itself, or the log keeps the
member of that request as the actor for a year.

Cases 3 and 4 read the source. They see a table name in SQL text, and in a call
of ``insert_row`` or ``update_row``. They cannot see a name that comes from a
variable. A database with no URL skips cases 1 and 2, and a skip is not a pass.
"""
from __future__ import annotations

import re
import subprocess
from functools import cache
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w

_ROOT = Path(__file__).resolve().parents[2]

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
}

_LOG4 = "waits for LOG-4 (task 7216)"
_LOG5 = "waits for LOG-5 (task 7217)"
_RUNS = "a record of agent runs, with its own history (§3.8a.6)"
_CYCLE = "cycles are not in the log (§3.8a.6)"
_GITHUB = "a GitHub mirror (§3.8a.6)"
_DERIVED = "the server derives it, and it can make it again"
_OWN = "a row is itself a record of one act, with its person and its time"
#: Not decided by §3.8a.6, so the list says it. Access or policy of a project.
_OPEN = "not decided in §3.8a.6: a rule or an access list, open for the owner (task 7162)"
#: Each ``pm_`` table with no log trigger, and the reason.
EXEMPT: dict[str, str] = {
    "pm_change_log": "the log itself",
    "pm_tasks": _LOG4, "pm_task_assignees": _LOG4,
    "pm_task_statuses": _LOG5, "pm_task_types": _LOG5, "pm_custom_fields": _LOG5,
    "pm_tags": _LOG5, "pm_task_links": _LOG5, "pm_recurrences": _LOG5,
    "pm_epic_contracts": _LOG5,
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
    "pm_project_authorities": _OPEN, "pm_agent_policies": _OPEN, "pm_agent_guidance": _OPEN,
    "pm_answer_stand_ins": _OPEN,
}

_P = "apps/services/gateway/gateway/routes/projects"
_REQUEST = "a request: the auth dependency binds the member"
#: Each file that writes a logged table, and how the log learns who acts.
WRITERS: dict[str, dict[str, str]] = {
    "pm_projects": {
        f"{_P}/admin.py": _REQUEST,
        f"{_P}/authority.py": f"{_REQUEST}, and the import and the member switch bind",
        f"{_P}/import_discard.py": f"{_REQUEST}, with acting_through('import')",
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/item_lens.py": _REQUEST,
        f"{_P}/personal.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/seal.py": _REQUEST,
        f"{_P}/templates.py": _REQUEST,
        f"{_P}/tree.py": _REQUEST,
        "evals/search_company/seed.py": "exempt: it seeds a test organization",
        "scripts/demo_seed/aroh_mfg/work.py": "exempt: it seeds a demo organization",
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
    },
    "pm_project_grants": {
        f"{_P}/authority.py": f"{_REQUEST}, and the import and the member switch bind",
        f"{_P}/core.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/item_lens.py": _REQUEST,
        f"{_P}/member_switch.py": "a script: acting_as(the person who runs it)",
        f"{_P}/tree.py": _REQUEST,
        "evals/search_company/seed.py": "exempt: it seeds a test organization",
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
    },
}

#: The files that may name a word of case 4, and the words that each one names.
KNOWN: dict[str, set[str]] = {
    "infra/staging/minimise.sql": {"session_replication_role", "TRUNCATE pm_", "pm_change_log"},
    "scripts/aroh/sql_test.sh": {"session_replication_role"},
    "apps/services/gateway/gateway/routes/admin/members.py": {"pm_change_log"},
}
_WORDS: dict[str, re.Pattern[str]] = {
    "DISABLE TRIGGER": re.compile(r"\bDISABLE\s+TRIGGER\b", re.I),
    "TRUNCATE pm_": re.compile(r"\bTRUNCATE\b[^;\"']*?\bpm_\w+", re.I),
    "session_replication_role": re.compile(r"\bsession_replication_role\b"),
    "pm_change_log": re.compile(r"\bpm_change_log\b"),
    "app.change_log_all": re.compile(r"\bapp\.change_log_all\b"),
}


@cache
def _sources() -> dict[str, str]:
    """Each tracked source file that can send SQL. No test, and no migration."""
    names = subprocess.run(
        ["git", "ls-files", "-z", "--", "*.py", "*.sh", "*.sql", "*.mjs", "*.js", "*.ts",
         "*.yml", "*.yaml", "*.service", "*.ps1"],
        cwd=_ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    out = {}
    for name in filter(None, names):
        if name.startswith(("tests/", "infra/postgres/")) or ".test." in name:
            continue
        path = _ROOT / name
        if path.is_file():
            out[name] = path.read_text(encoding="utf-8", errors="replace")
    return out


def _writes(table: str, source: str) -> bool:
    sql = (rf"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO|COPY)\s+(?:ONLY\s+)?"
           rf"(?:public\.)?\"?{table}\b")
    call = rf"\b(?:insert_row|update_row)\(\s*\w+,\s*[\"']{table}[\"']"
    return bool(re.search(sql, source, re.I) or re.search(call, source))


def _words(source: str) -> set[str]:
    return {word for word, pattern in _WORDS.items() if pattern.search(source)}


# ── Cases 3 and 4: the source ───────────────────────────────────────────────


def test_the_lists_agree() -> None:
    assert set(WRITERS) == set(COLUMNS)
    assert not set(COLUMNS) & set(EXEMPT), "a logged table is not exempt"
    assert all(reason.strip() for reason in EXEMPT.values())


@pytest.mark.parametrize("table", sorted(COLUMNS))
def test_3_each_writer_of_a_logged_table_is_known(table) -> None:
    found = {name for name, source in _sources().items() if _writes(table, source)}
    assert found - set(WRITERS[table]) == set(), (
        f"a new writer of {table}. Name who acts, then add the file to WRITERS")
    assert set(WRITERS[table]) - found == set(), "this file writes the table no more"


def test_4_no_code_goes_round_the_log() -> None:
    found = {name: words for name, source in _sources().items() if (words := _words(source))}
    assert found == KNOWN


@pytest.mark.parametrize("source, writes, words", [
    ('insert_row(\n    db, "pm_projects", {', True, set()),
    ("await update_row(db, 'pm_projects', pid, v)", True, set()),
    ("DELETE FROM public.pm_projects p WHERE", True, set()),
    ("UPDATE pm_projects_old SET x", False, set()),
    ("SELECT * FROM pm_projects", False, set()),
    ("ALTER TABLE pm_projects DISABLE  TRIGGER x", False, {"DISABLE TRIGGER"}),
    ("TRUNCATE organization, pm_tasks", False, {"TRUNCATE pm_"}),
    ("SELECT set_config('app.change_log_all', 'on', true)", False, {"app.change_log_all"}),
])
def test_the_scan_sees_each_shape(source, writes, words) -> None:
    assert (_writes("pm_projects", source), _words(source)) == (writes, words)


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
    for table, kind in catalog.execute(text(
            "SELECT t.tgrelid::regclass::text, t.tgtype FROM pg_trigger t"
            " WHERE t.tgfoid = 'pm_change_log_write'::regproc AND t.tgenabled = 'O'")):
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
        "SELECT prosrc FROM pg_proc WHERE oid = 'pm_change_log_write'::regproc")).scalar_one()
    named = re.search(r"c_left\s+constant text\[\] := ARRAY\[([^\]]*)\]", source)
    assert named, "the trigger function names its left-out columns in c_left"
    assert real & set(re.findall(r"'(\w+)'", named.group(1))) == lists["left"]
