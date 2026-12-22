"""CH-TEAM-3a — the body of a team digest, the hermetic half (task 6434).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-3,
and Q-CHT-5. Code: ``gateway/team_channels/digest.py`` and
``routes/shell/prefs.digest_lines_off``. The R8 half, against a real
Postgres, is ``test_team_digest_r8.py``.

A fake session answers each statement by its table. It gives rows that the
SQL of a real database would not give, such as a task outside the scope, so
the Python cut is proved apart from the SQL cut.

Done-when of the slice → test:

| # | Test |
|---|---|
| 1. A private task never shows | ``test_dw1_a_task_in_a_private_tree_never_shows`` |
| 2. A task outside ``channel_read_scope`` never shows | ``test_dw2_a_row_outside_the_scope_never_shows``, ``test_dw2_a_scope_that_reads_no_task_gives_no_line`` |
| 3. A member with ``team_digest_line_off`` true has no line | ``test_dw3_a_member_with_the_line_off_has_no_line``, ``test_dw3_a_fault_of_the_prefs_read_hides_each_line`` |
| 4. The output holds no label key | ``test_dw4_the_body_holds_no_label_key`` |

Mutation table (R7). The build ran each mutation (2026-12-22).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``team_digest_body`` skips ``scope.task_row`` | ``test_dw2_a_row_outside_the_scope_never_shows`` |
| M2 | ``team_digest_body`` keeps the projects of a private tree | ``test_dw1_a_task_in_a_private_tree_never_shows`` |
| M3 | ``team_digest_body`` keeps the line of a member with the line off | ``test_dw3_a_member_with_the_line_off_has_no_line`` |
| M4 | the prefs fault falls through to a body with lines | ``test_dw3_a_fault_of_the_prefs_read_hides_each_line`` |
| M5 | the prefs fault returns a body with no ``withheld`` mark | ``test_dw3_a_fault_of_the_prefs_read_hides_each_line`` |
| M6 | the prefs read runs with no SAVEPOINT | ``test_dw3_a_fault_of_the_prefs_read_hides_each_line``, and the R8 ``test_r8_a_prefs_fault_leaves_the_transaction_usable`` |
"""

from __future__ import annotations

import ast
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.team_channels import digest
from gateway.team_channels.digest import (
    ITEMS_MAX,
    LABEL_KEYS,
    previous_working_day,
    team_digest_body,
)
from gateway.team_channels.read_scope import ChannelReadScope
from gateway.work_schedule import normalise_policy

_DIGEST = Path(digest.__file__)

ANA = "ana@alpha.example"
BEN = "ben@alpha.example"
CY = "cy@alpha.example"
P1 = str(uuid.uuid4())
P_PRIVATE = str(uuid.uuid4())
P_OUT = str(uuid.uuid4())
#: Tuesday. The last working day before it is Monday.
DAY = date(2026, 12, 22)


def _scope(projects: frozenset[str] = frozenset({P1, P_PRIVATE}),
           reason: str | None = None) -> ChannelReadScope:
    return ChannelReadScope(channel_id=str(uuid.uuid4()), reader=ANA,
                            participants_version=1, reason=reason, projects=projects)


def _task(who: str, project: str, title: str, *, done: bool = False, focus: bool = False,
          blocked: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        who=who, id=str(uuid.uuid4()), project_id=project, task_number=7, title=title,
        due_at=datetime(2026, 12, 22, 12, tzinfo=UTC), done=done, focus=focus,
        blocked=blocked, status="open", pill="behind", needs_help=True)


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return self._rows

    def fetchall(self) -> list[Any]:
        return self._rows

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None

    def first(self) -> Any:
        return self.fetchone()


class _FakeDB:
    """Answers each statement of the digest by the table that it reads."""

    def __init__(self, *, tasks: list[SimpleNamespace] | None = None,
                 prefs: list[tuple[str, Any]] | None = None,
                 members: tuple[str, ...] = (ANA, BEN, CY),
                 private: frozenset[str] = frozenset({P_PRIVATE}),
                 prefs_fail: bool = False) -> None:
        self.tasks = tasks or []
        self.prefs = prefs or []
        self.members = members
        self.private = private
        self.prefs_fail = prefs_fail
        self.sql: list[tuple[str, dict[str, Any]]] = []
        #: The events of each SAVEPOINT: ``open``, ``release`` or ``rollback``.
        self.savepoints: list[str] = []
        self._depth = 0

    @asynccontextmanager
    async def begin_nested(self):
        self.savepoints.append("open")
        self._depth += 1
        try:
            yield self
        except BaseException:
            self.savepoints.append("rollback")
            raise
        else:
            self.savepoints.append("release")
        finally:
            self._depth -= 1

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _Result:
        sql, p = str(stmt), dict(params or {})
        self.sql.append((sql, p))
        if "FROM user_settings" in sql:
            self.prefs_in_savepoint = self._depth > 0
            if self.prefs_fail:
                raise RuntimeError("database away")
            return _Result(self.prefs)
        if "FROM app_user" in sql:
            return _Result([SimpleNamespace(who=m, display_name=m.split("@")[0].title())
                            for m in self.members if m in p["people"]])
        if "FROM org_settings" in sql:
            return _Result([])
        if "WITH RECURSIVE anc" in sql:
            owner = "ana@alpha.example" if p["pid"] in self.private else None
            return _Result([SimpleNamespace(personal_owner=owner)] if owner else [])
        if "FROM pm_tasks t" in sql:
            return _Result(list(self.tasks))
        raise AssertionError(f"an unknown statement: {sql[:80]}")

    def task_reads(self) -> list[dict[str, Any]]:
        return [p for s, p in self.sql if "FROM pm_tasks t" in s]


def _line(body: dict[str, Any], who: str) -> dict[str, Any]:
    [line] = [x for x in body["lines"] if x["person"] == who]
    return line


def _titles(line: dict[str, Any], section: str) -> list[str]:
    return [t["title"] for t in line[section]["items"]]


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


# ── The done-when list ──────────────────────────────────────────────────────

async def test_dw1_a_task_in_a_private_tree_never_shows() -> None:
    """Done-when 1: a scope project in a private tree is out of the read, and
    a row of it that comes back anyway is out of the body."""
    db = _FakeDB(tasks=[_task(ANA, P1, "Team work", focus=True),
                        _task(ANA, P_PRIVATE, "Private work", focus=True, done=True)])
    body = await team_digest_body(db, _scope(), [ANA], DAY)
    line = _line(body, ANA)
    assert _titles(line, "focus") == ["Team work"]
    assert line["done"] == {"count": 0, "items": []}
    [read] = db.task_reads()
    assert read["projects"] == [P1]


async def test_dw2_a_row_outside_the_scope_never_shows() -> None:
    """Done-when 2: a row of a project that the scope does not hold never
    shows, and no count holds it. It stands for the assignee arm of the
    reader's own read, which the digest does not use."""
    db = _FakeDB(tasks=[_task(BEN, P1, "In scope", blocked=True),
                        _task(BEN, P_OUT, "Out of scope", blocked=True, focus=True,
                              done=True)])
    body = await team_digest_body(db, _scope(), [BEN], DAY)
    line = _line(body, BEN)
    assert _titles(line, "blocked") == ["In scope"]
    assert line["blocked"]["count"] == 1
    assert line["focus"]["count"] == 0 and line["done"]["count"] == 0
    assert P_OUT not in db.task_reads()[0]["projects"]


@pytest.mark.parametrize("scope", [
    _scope(reason="paused:outsider"),
    _scope(reason="no_policy"),
    _scope(projects=frozenset()),
])
async def test_dw2_a_scope_that_reads_no_task_gives_no_line(scope: ChannelReadScope) -> None:
    db = _FakeDB(tasks=[_task(ANA, P1, "Team work", focus=True)])
    body = await team_digest_body(db, scope, [ANA, BEN], DAY)
    assert body["lines"] == []
    assert db.sql == []


async def test_dw3_a_member_with_the_line_off_has_no_line() -> None:
    """Done-when 3: Ben set the line off under another spelling of his
    address, as the string ``"true"``. He has no line, and his tasks are not
    read."""
    db = _FakeDB(tasks=[_task(ANA, P1, "Ana work", focus=True)],
                 prefs=[(BEN, {"team_digest_line_off": "true"}),
                        (ANA, {"team_digest_line_off": False})])
    body = await team_digest_body(db, _scope(), [ANA, "Ben@Alpha.example"], DAY)
    assert [x["person"] for x in body["lines"]] == [ANA]
    assert db.task_reads()[0]["people"] == [ANA]


async def test_dw3_a_fault_of_the_prefs_read_hides_each_line() -> None:
    """Done-when 3, the fault: no line, and no task read after the fault.
    The body says ``withheld``, so CH-TEAM-3b can tell it from "nothing to
    say" and skip the post (review P2-2). The read ran in a SAVEPOINT, and
    the fault rolled back to it."""
    db = _FakeDB(tasks=[_task(ANA, P1, "Ana work", focus=True)], prefs_fail=True)
    body = await team_digest_body(db, _scope(), [ANA, BEN], DAY)
    assert body["lines"] == []
    assert body["withheld"] is True
    assert db.task_reads() == []
    assert db.prefs_in_savepoint is True
    assert db.savepoints == ["open", "rollback"]


async def test_a_body_with_no_fault_is_not_withheld() -> None:
    """An empty body of a good read is "nothing to say", not withheld."""
    db = _FakeDB(tasks=[_task(ANA, P1, "Ana work", focus=True)])
    body = await team_digest_body(db, _scope(), [ANA], DAY)
    assert body["withheld"] is False and body["lines"]
    assert db.prefs_in_savepoint is True
    assert db.savepoints == ["open", "release"]
    everyone_off = _FakeDB(prefs=[(ANA, {"team_digest_line_off": True})])
    body = await team_digest_body(everyone_off, _scope(), [ANA], DAY)
    assert body["lines"] == [] and body["withheld"] is False
    body = await team_digest_body(_FakeDB(), _scope(reason="no_policy"), [ANA], DAY)
    assert body["lines"] == [] and body["withheld"] is False


async def test_dw4_the_body_holds_no_label_key() -> None:
    """Done-when 4: the rows carry ``status``, ``pill`` and ``needs_help``,
    and none reaches the body. No score either."""
    db = _FakeDB(tasks=[_task(ANA, P1, "Done one", done=True),
                        _task(ANA, P1, "Focus one", focus=True),
                        _task(BEN, P1, "Blocked one", blocked=True)])
    body = await team_digest_body(db, _scope(), [ANA, BEN], DAY)
    assert not _keys(body) & set(LABEL_KEYS)
    assert {"pill", "status", "needs_help", "help_reasons"} <= set(LABEL_KEYS)
    for line in body["lines"]:
        assert set(line) == {"person", "name", "done", "focus", "blocked"}
        for section in ("done", "focus", "blocked"):
            for task in line[section]["items"]:
                assert set(task) == set(digest.TASK_KEYS)


# ── The rest of the body ────────────────────────────────────────────────────

async def test_each_count_comes_from_the_rows_that_pass() -> None:
    tasks = [_task(ANA, P1, f"Focus {n}", focus=True) for n in range(ITEMS_MAX + 2)]
    tasks.append(_task(ANA, P_OUT, "Hidden", focus=True))
    body = await team_digest_body(_FakeDB(tasks=tasks), _scope(), [ANA], DAY)
    line = _line(body, ANA)
    assert line["focus"]["count"] == ITEMS_MAX + 2
    assert len(line["focus"]["items"]) == ITEMS_MAX


async def test_a_task_can_be_in_focus_and_blocked() -> None:
    db = _FakeDB(tasks=[_task(ANA, P1, "Both", focus=True, blocked=True)])
    line = _line(await team_digest_body(db, _scope(), [ANA], DAY), ANA)
    assert _titles(line, "focus") == ["Both"] and _titles(line, "blocked") == ["Both"]


async def test_a_person_who_is_not_an_active_member_has_no_line() -> None:
    db = _FakeDB(tasks=[_task(ANA, P1, "Ana work", focus=True)], members=(ANA,))
    body = await team_digest_body(db, _scope(), [ANA, "stranger@else.example"], DAY)
    assert [x["person"] for x in body["lines"]] == [ANA]


async def test_a_person_with_no_task_has_an_empty_line() -> None:
    body = await team_digest_body(_FakeDB(), _scope(), [CY], DAY)
    line = _line(body, CY)
    assert line["name"] == "Cy"
    assert all(line[s] == {"count": 0, "items": []} for s in ("done", "focus", "blocked"))


async def test_the_read_binds_the_day_and_the_last_working_day() -> None:
    db = _FakeDB(tasks=[])
    body = await team_digest_body(db, _scope(), [ANA], date(2026, 12, 21))  # Monday
    assert body["since"] == "2026-12-18"  # Friday
    [read] = db.task_reads()
    assert read["today"] == date(2026, 12, 21) and read["since"] == date(2026, 12, 18)


def test_the_last_working_day_follows_the_week_and_the_holidays() -> None:
    policy = normalise_policy({"working_days": [1, 2, 3, 4, 5],
                               "holidays": ["2026-12-25"]})
    assert previous_working_day(policy, date(2026, 12, 22)) == date(2026, 12, 21)
    assert previous_working_day(policy, date(2026, 12, 21)) == date(2026, 12, 18)
    assert previous_working_day(policy, date(2026, 12, 28)) == date(2026, 12, 24)
    sundays = normalise_policy({"working_days": [7]})
    assert previous_working_day(sundays, date(2026, 12, 22)) == date(2026, 12, 20)


# ── The structure ───────────────────────────────────────────────────────────

def _sql_strings() -> list[str]:
    tree = ast.parse(_DIGEST.read_text(encoding="utf-8"))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def test_the_module_writes_no_sql_count() -> None:
    """D-CHT-4: no count in the SQL. Each count is ``len`` of the rows."""
    for value in _sql_strings():
        assert "count(" not in value.lower(), value[:80]
    assert "count(" not in digest._rows_sql().lower()


def test_the_rules_of_the_pulse_are_called_not_copied() -> None:
    """Focus and blocked come from the pulse code. The digest holds no link
    type and no copy of the focus window."""
    from gateway.routes.projects.analytics import blocked_clause
    from gateway.routes.projects.analytics_pulse import _FOCUS_WHEN

    sql = digest._rows_sql()
    assert _FOCUS_WHEN in sql and blocked_clause() in sql
    source = _DIGEST.read_text(encoding="utf-8")
    assert "'blocks'" not in source and "BETWEEN" not in source


async def test_the_read_binds_each_name_that_its_sql_holds() -> None:
    """A fake agrees with any SQL (R8). This holds the one thing that it can:
    each bind of the read has a value, so the read cannot fail at the first
    real database for a missing bind."""
    from sqlalchemy import text

    db = _FakeDB(tasks=[])
    await team_digest_body(db, _scope(), [ANA], DAY)
    [(sql, params)] = [(s, p) for s, p in db.sql if "FROM pm_tasks t" in s]
    assert set(text(sql).compile().params) <= set(params)


def test_the_read_names_the_bound_org_and_the_scope_projects() -> None:
    sql = digest._rows_sql()
    assert "t.organization_id = CAST(NULLIF(current_setting('app.tenant_id'" in sql
    assert "t.project_id = ANY(CAST(:projects AS uuid[]))" in sql
    tree = ast.parse(_DIGEST.read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                for a in n.names}
    # The reader's own read has the assignee arm (audit, 2026-12-22).
    assert not imported & {"task_visibility_clause", "load_open_where", "resolve_visibility_for"}
