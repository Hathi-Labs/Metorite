"""LOG-3 (task 7215, WS-39): no writer goes round the change log.

Cases 3 and 4 of the coverage fence (§3.8a.12 of
``project-docs/specs/project_management_app.md``). They read the source and need
no database. ``test_pm_change_log_coverage_r8.py`` holds cases 1 and 2.

3. A module writes a logged table and is not in :data:`WRITERS`.
4. Code outside the migrations turns a trigger off, empties a ``pm_`` table, sets
   ``session_replication_role``, or names the log outside the known files.

**When it fails.** Name who acts (``bind_actor`` or ``acting_as``), then add the
file. A job that binds another organization inside a request must name itself, or
the log keeps the member of that request as the actor for a year.

They see a table name in SQL text, and in a call of ``insert_row`` or
``update_row``. They cannot see a name that comes from a variable.
"""
from __future__ import annotations

import re
import subprocess
from functools import cache
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]

_R = "apps/services/gateway/gateway/routes"
_P = f"{_R}/projects"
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
    "pm_tasks": {
        "apps/services/email_ingestion/email_ingestion/imap_threads.py":
            "a job: each caller binds system:email",
        "apps/services/gateway/gateway/failures/sync.py": "a job: acting_as its own name",
        "apps/services/gateway/gateway/github_issues.py": "a job: session_actor",
        f"{_P}/activities.py": _REQUEST,
        f"{_P}/admin.py": _REQUEST,
        f"{_P}/agent_review.py": _REQUEST,
        f"{_P}/automation.py": "a workflow step: routes/workflows/service.py binds its name",
        f"{_P}/batch.py": _REQUEST,
        f"{_P}/bulk.py": _REQUEST,
        f"{_P}/cascade.py": _REQUEST,
        f"{_P}/checks.py": _REQUEST,
        f"{_P}/core.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/custom_fields.py": _REQUEST,
        f"{_P}/epic_tag_move.py": "a script: acting_as its own name",
        f"{_P}/import_discard.py": f"{_REQUEST}, with acting_through('import')",
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/intake.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/item_lens.py": _REQUEST,
        f"{_P}/merge.py": _REQUEST,
        f"{_P}/move.py": _REQUEST,
        f"{_P}/personal.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/recurrence.py": "the act that closed the task: its actor stays",
        f"{_P}/tags.py": _REQUEST,
        f"{_P}/tasks.py": _REQUEST,
        f"{_P}/tree.py": _REQUEST,
        "evals/search_company/seed.py": "exempt: it seeds a test organization",
        "scripts/demo_seed/aroh_mfg/work.py": "exempt: it seeds a demo organization",
        "scripts/restore_db.sh": "exempt: a note in words, and it writes no task",
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
        "workbench/control_plane/src/app/projects/lib/deleteCopy.ts":
            "exempt: a note in words, and it writes no task",
    },
    # ⚠️ `merge.py` also moves the people of a task, in a request. It takes the name
    # of the table from its list `_MOVE`, so this scan cannot see it.
    "pm_task_assignees": {
        f"{_P}/bulk.py": _REQUEST,
        f"{_P}/core.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/personal.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/recurrence.py": "the act that closed the task: its actor stays",
        f"{_P}/tasks.py": _REQUEST,
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
    },
    "pm_task_statuses": {
        f"{_P}/admin.py": _REQUEST,
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/intake.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/personal.py": f"{_REQUEST}, and each job that calls it binds a name",
        f"{_P}/templates.py": _REQUEST,
        f"{_P}/tree.py": _REQUEST,
        "evals/search_company/seed.py": "exempt: it seeds a test organization",
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
    },
    "pm_task_types": {
        f"{_P}/admin.py": _REQUEST,
        f"{_P}/import_writer.py": "a job: it binds the admin and the channel import",
        f"{_P}/templates.py": _REQUEST,
        f"{_P}/tree.py": _REQUEST,
    },
    "pm_custom_fields": {
        f"{_P}/custom_fields.py": _REQUEST,
        f"{_P}/templates.py": _REQUEST,
    },
    "pm_tags": {
        f"{_P}/tags.py": _REQUEST,
        f"{_P}/templates.py": _REQUEST,
        "scripts/seed_projects_local.sql": "exempt: it seeds a local database",
    },
    "pm_task_links": {f"{_P}/merge.py": _REQUEST, f"{_P}/relations.py": _REQUEST},
    "pm_recurrences": {
        f"{_P}/recurrence.py": "a request, or the act that closed the task: its actor stays"},
    "pm_epic_contracts": {f"{_P}/epic_contract.py": _REQUEST},
    "pm_project_authorities": {f"{_P}/authorities.py": _REQUEST},
    "pm_answer_stand_ins": {f"{_P}/answer_stand_ins.py": _REQUEST},
    "pm_agent_policies": {f"{_R}/agent_policies.py": _REQUEST},
    # `project_rules_propose.py` writes through `project_rules.py`, in a request.
    "pm_agent_guidance": {f"{_R}/agent_guidance.py": _REQUEST,
                          f"{_R}/project_rules.py": _REQUEST},
}

#: The files that may name a word of case 4, and the words that each one names.
KNOWN: dict[str, set[str]] = {
    "infra/staging/minimise.sql": {"session_replication_role", "TRUNCATE pm_", "pm_change_log"},
    "scripts/aroh/sql_test.sh": {"session_replication_role"},
    "apps/services/gateway/gateway/routes/admin/members.py": {"pm_change_log"},
    "scripts/pm_change_log.py": {"pm_change_log", "app.change_log_all"},
    "apps/services/gateway/gateway/change_log_prune.py": {"pm_change_log", "app.change_log_all"},
    # LOG-6: THE one reader of the app. It never sets `app.change_log_all`.
    "apps/services/gateway/gateway/routes/projects/change_log.py": {"pm_change_log"},
    # Task 7485, Aroh only: the record is off there until Ishaan says yes. It turns the
    # triggers off after a stop on the table, and it removes no row.
    "deploy/gcp/change_record.sh": {"pm_change_log", "app.change_log_all", "DISABLE TRIGGER"},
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


@pytest.mark.parametrize("table", sorted(WRITERS))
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


def test_5_each_part_of_the_log_sorts_after_the_part_that_it_replaces() -> None:
    """Each file puts functions of the file before it again. In another order, the
    short versions win, and the log loses rows with no error (the verifier of LOG-5
    measured it). A renumber at a merge can change the order."""
    def number(name: str) -> int:
        [found] = (_ROOT / "infra/postgres").glob(f"*_{name}.sql")
        return int(found.name.split("_")[0])

    order = [number(n) for n in ("pm_change_log", "pm_change_log_tasks", "pm_change_log_parts")]
    assert order == sorted(order)
