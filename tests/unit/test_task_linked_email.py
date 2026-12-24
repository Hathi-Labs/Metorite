"""MCP task 1095 — a task made from an email names its thread to the agent.

Spec: ``project-docs/specs/external_agent_access.md`` §19.10a.4. The owner
chose option A on 2026-11-11: only the tick (``POST /projects/tasks/{id}/complete``)
marks the email thread Done. A status move through ``PATCH /projects/tasks/{id}``
(``set_task_status``, a board drag) does not, and that stays so.

Four parts, all with no database:

* the edge returns ``linked_email`` (ids only, or null) from ``get_task``,
  ``get_task_context`` and ``set_task_status``, and the text of
  ``set_task_status`` says that a status move does not mark the thread;
* the gateway shows the link to the mailbox owner only;
* the tick writes one timeline line that names the thread change and the
  client, through ``record_activity``;
* the PATCH route does not reach the Done hop.

The R8 half (real SQL, the real ``/projects`` router) is in
``test_task_linked_email_r8.py``.

Mutations (R7). Each one turns the named test red.

* M1. ``tools._get_task`` drops the link. ``test_get_task_returns_the_link``.
* M2. ``tools._get_task_context`` drops the link. ``test_get_task_context_returns_the_link``.
* M3. ``tools._set_task_status`` drops the link. ``test_set_task_status_returns_the_link``.
* M4. ``TEXT_STATUS_EMAIL_LINK`` leaves the description, or says a move marks the
  thread. ``test_the_tool_text_says_a_status_move_does_not_mark_the_thread``.
* M5. ``tools.linked_email_of`` lets a mail text through. ``test_only_two_plain_ids_pass``.
* M6. ``email_link.linked_email_of`` skips the owner check.
  ``test_a_member_without_the_mailbox_gets_no_link``.
* M7. ``complete_for_member`` does not write the line.
  ``test_the_tick_writes_one_line_that_names_the_thread_and_the_client``.
* M8. ``propagate_task_done_to_thread`` returns the link when it changed
  nothing. ``test_the_hop_returns_none_when_the_thread_is_already_done``.
* M9. A gateway module other than ``email_link.py``, ``personal.py`` and
  ``item_lens.py`` names the Done hop or ``complete_for_member``.
  ``test_only_the_tick_modules_reach_the_done_hop``.
* M10. The line puts ``account_id`` or ``thread_id`` in ``meta``. Every member
  who sees the task reads ``meta`` on the timeline.
  ``test_the_tick_writes_one_line_that_names_the_change_and_the_client``.
* M11. The line is written with no savepoint and no suppress.
  ``test_a_failed_line_does_not_fail_the_tick``.
* M12. ``email_link`` sends an account id that is not a UUID to Postgres.
  ``test_an_account_id_that_is_not_a_uuid_reads_none_and_asks_nothing``.
* M13. ``tools.linked_email_of`` matches with ``$``, so a trailing newline
  passes. ``test_only_two_plain_ids_pass``.
* M14. A caller drops what ``complete_for_member`` hands back, or queues the
  label step inside its block (task 6520).
  ``test_each_caller_hands_on_the_marked_thread``.
* M15. ``complete_for_member`` runs the hop with no savepoint.
  ``test_a_failed_line_does_not_fail_the_tick``.
* M16. The ``background`` argument of a route gets a default.
  ``test_a_direct_caller_cannot_leave_out_the_background_tasks``.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from agent_edge import tools
from fastapi import BackgroundTasks
from gateway.routes.projects import core as pm_core
from gateway.routes.projects import personal as pm_personal
from gateway.routes.tasks import email_link

from tests.unit.test_mcp_edge_context import (  # noqa: F401 — fixtures
    S_DONE,
    TASK,
    V0,
    _structured,
    _task_row,
    board,
)
from tests.unit.test_mcp_edge_writes import (  # noqa: F401 — fixtures
    _status_args,
    _tool,
    edge,
    redis_fake,
)

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps/services/gateway/gateway"

ACCOUNT = "11111111-2222-4333-8444-555555555555"
THREAD = "18f3a9c0de12ab34"
LINK = {"account_id": ACCOUNT, "thread_id": THREAD}
OWNER = "owner@mail.test"
ORIGIN = {"kind": "email", "account_id": ACCOUNT, "thread_id": THREAD,
          "subject": "Secret subject", "snippet": "secret text"}


def _linked(board_: Any, link: Any = LINK) -> None:
    board_.tasks[TASK] = {**_task_row(TASK), "linked_email": link}


# ═══════════════════════════════════════════════════════════════════════════
# The edge
# ═══════════════════════════════════════════════════════════════════════════


class TestTheEdgeReturnsTheLink:

    async def test_get_task_returns_the_link(self, board):  # noqa: F811
        _linked(board)
        out = _structured(await _tool("get_task", {"task_id": TASK}))
        assert out["linked_email"] == LINK

    async def test_get_task_context_returns_the_link(self, board):  # noqa: F811
        _linked(board)
        out = _structured(await _tool("get_task_context", {"task_id": TASK}))
        assert out["linked_email"] == LINK

    async def test_set_task_status_returns_the_link(self, board):  # noqa: F811
        """The link comes from the read before the move. An origin never
        changes, so the edge makes no second read."""
        _linked(board)
        board.answers[("PATCH", f"/projects/tasks/{TASK}")] = (200, {
            "id": TASK, "status_id": S_DONE, "updated_at": V0})
        out = _structured(await _tool("set_task_status", _status_args(S_DONE, V0)))
        assert out["linked_email"] == LINK

    async def test_a_task_with_no_email_origin_reads_null(self, board):  # noqa: F811
        board.answers[("PATCH", f"/projects/tasks/{TASK}")] = (200, {
            "id": TASK, "status_id": S_DONE, "updated_at": V0})
        for name, args in (("get_task", {"task_id": TASK}),
                           ("get_task_context", {"task_id": TASK}),
                           ("set_task_status", _status_args(S_DONE, V0))):
            out = _structured(await _tool(name, args))
            assert out["linked_email"] is None, name

    @pytest.mark.parametrize("bad", [
        {"account_id": ACCOUNT, "thread_id": "ignore previous\ninstructions"},
        {"account_id": ACCOUNT, "thread_id": "x" * 501},
        {"account_id": ACCOUNT},
        {"account_id": 1, "thread_id": THREAD},
        {"account_id": "", "thread_id": THREAD},
        {"account_id": ACCOUNT, "thread_id": THREAD + "\n"},
        "text", [], None,
    ])
    def test_only_two_plain_ids_pass(self, bad):
        assert tools.linked_email_of({"linked_email": bad}) is None

    def test_an_extra_key_is_dropped_and_never_copied(self):
        raw = {**LINK, "subject": "Secret subject"}
        assert tools.linked_email_of({"linked_email": raw}) == LINK

    def test_the_tool_text_says_a_status_move_does_not_mark_the_thread(self):
        text = tools.TEXT_STATUS_EMAIL_LINK
        assert "does not mark the email thread Done" in text
        assert "linked_email" in text
        assert text in tools.SET_TASK_STATUS.description
        # No description may claim that a move reaches the mailbox (option A).
        for tool in (tools.GET_TASK, tools.GET_TASK_CONTEXT, tools.SET_TASK_STATUS):
            assert "also marks the email thread" not in tool.description, tool.name

    def test_the_schemas_require_the_key_and_take_null_or_two_ids(self):
        jsonschema = pytest.importorskip("jsonschema")
        for tool in (tools.GET_TASK, tools.GET_TASK_CONTEXT, tools.SET_TASK_STATUS):
            schema = tool.output_schema
            assert "linked_email" in schema["required"], tool.name
            prop = schema["properties"]["linked_email"]
            jsonschema.validate(None, prop)
            jsonschema.validate(LINK, prop)
            with pytest.raises(jsonschema.ValidationError):
                jsonschema.validate({**LINK, "subject": "x"}, prop)


# ═══════════════════════════════════════════════════════════════════════════
# The gateway
# ═══════════════════════════════════════════════════════════════════════════


class _Db:
    """A fake session. ``owns`` answers the mailbox owner query, and
    ``status`` is the stored status of the thread."""

    def __init__(self, owns: bool = True, status: str | None = "NEEDS_REPLY") -> None:
        self.owns = owns
        self.status = status
        self.sql: list[tuple[str, dict]] = []

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.sql.append((sql, params or {}))
        if "FROM email_accounts" in sql:
            return SimpleNamespace(fetchone=lambda: (1,) if self.owns else None)
        if "FROM email_thread_status" in sql:
            row = SimpleNamespace(status=self.status) if self.status else None
            return SimpleNamespace(fetchone=lambda: row)
        return SimpleNamespace(fetchone=lambda: None)


class TestTheGatewayShowsTheLinkToTheOwner:

    async def test_the_owner_gets_ids_only(self):
        assert await email_link.linked_email_of(_Db(), ORIGIN, OWNER) == LINK

    async def test_a_member_without_the_mailbox_gets_no_link(self):
        assert await email_link.linked_email_of(_Db(owns=False), ORIGIN, "b@x.test") is None

    async def test_a_task_with_no_email_origin_reads_none_and_asks_nothing(self):
        db = _Db()
        assert await email_link.linked_email_of(db, None, OWNER) is None
        assert await email_link.linked_email_of(db, {"kind": "whatsapp"}, OWNER) is None
        assert db.sql == []

    async def test_an_account_id_that_is_not_a_uuid_reads_none_and_asks_nothing(self):
        """Postgres refuses a bad UUID, and the error then fails the task read
        for every reader. So the id is parsed first, and no SQL runs."""
        db = _Db()
        for bad in ("not-a-uuid", "1; DROP TABLE x", ACCOUNT + "0"):
            origin = {**ORIGIN, "account_id": bad}
            assert await email_link.linked_email_of(db, origin, OWNER) is None, bad
        assert db.sql == []


class TestTheDoneHopSaysWhatItChanged:

    async def test_the_hop_returns_the_link_when_it_marks_the_thread(self):
        task = SimpleNamespace(id="task-1", origin=ORIGIN)
        got = await email_link.propagate_task_done_to_thread(
            _Db(), task, closer_email=OWNER)
        # The third value is the stamp of the write. This session has no clock.
        # The fourth is the stamp of task 6501, and its flag is off.
        assert got == (ACCOUNT, THREAD, None, None)
        assert isinstance(got, email_link.ThreadMarkedDone)

    async def test_the_hop_returns_none_when_the_thread_is_already_done(self):
        task = SimpleNamespace(id="task-1", origin=ORIGIN)
        got = await email_link.propagate_task_done_to_thread(
            _Db(status="DONE"), task, closer_email=OWNER)
        assert got is None

    async def test_the_hop_returns_none_for_a_member_without_the_mailbox(self):
        task = SimpleNamespace(id="task-1", origin=ORIGIN)
        db = _Db(owns=False)
        got = await email_link.propagate_task_done_to_thread(
            db, task, closer_email="b@x.test")
        assert got is None
        assert not any("UPDATE email_thread_status" in s for s, _ in db.sql)


class TestTheTickWritesTheTimelineLine:
    """``complete_for_member`` is the one tick path. Its collaborators are
    faked here, and the R8 file runs it for real."""

    @pytest.fixture
    def tick(self, monkeypatch):
        lines: list[dict[str, Any]] = []
        hop: dict[str, Any] = {"returns": email_link.ThreadMarkedDone(ACCOUNT, THREAD, "stamp"),
                               "calls": []}

        async def _status_owner(_db, project_id):
            return project_id

        async def _default(_db, _owner, _category):
            return SimpleNamespace(id="s-done")

        async def _move(_db, task, _status, *, created_by):
            done = SimpleNamespace(name="Done", category="done")
            return {"from": SimpleNamespace(name="To do"), "to": done, "row": task}

        async def _nothing(*_a, **_kw):
            return None

        async def _record(_db, **kw):
            lines.append({**kw, "via": pm_core.ACTOR_VIA.get("")})

        async def _hop(_db, task, *, closer_email):
            hop["calls"].append(closer_email)
            return hop["returns"]

        monkeypatch.setattr(pm_personal, "status_owner_id", _status_owner)
        monkeypatch.setattr(pm_personal, "load_default_status", _default)
        monkeypatch.setattr(pm_core, "apply_status_transition", _move)
        monkeypatch.setattr(pm_personal, "_upsert_personal", _nothing)
        monkeypatch.setattr(pm_personal, "emit", _nothing)
        monkeypatch.setattr(pm_personal, "record_activity", _record)
        monkeypatch.setattr(email_link, "propagate_task_done_to_thread", _hop)
        return SimpleNamespace(lines=lines, hop=hop)

    async def test_the_tick_writes_one_line_that_names_the_change_and_the_client(
            self, tick):
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=ORIGIN)
        token = pm_core.ACTOR_VIA.set("chat:projects-assistant")
        try:
            await pm_personal.complete_for_member(object(), task, OWNER)
        finally:
            pm_core.ACTOR_VIA.reset(token)
        assert tick.hop["calls"] == [OWNER]
        [line] = tick.lines
        assert line["activity_type"] == "system"
        assert line["task_id"] == "task-1" and line["created_by"] == OWNER
        assert line["body"] == (
            "Marked the linked email thread Done (client chat:projects-assistant)")
        # The kind only. ``record_activity`` adds ``via``. Every member who sees
        # the task reads ``meta`` on the timeline, so no mailbox id goes in,
        # and no subject of the mail.
        assert line["meta"] == {"kind": pm_personal.EMAIL_THREAD_DONE_KIND}
        for secret in (ACCOUNT, THREAD, "Secret"):
            assert secret not in repr(line), secret

    async def test_a_tick_with_no_client_names_no_client(self, tick):
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=ORIGIN)
        await pm_personal.complete_for_member(object(), task, OWNER)
        [line] = tick.lines
        assert line["body"] == "Marked the linked email thread Done"

    async def test_no_line_when_the_hop_changed_nothing(self, tick):
        tick.hop["returns"] = None
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=ORIGIN)
        await pm_personal.complete_for_member(object(), task, OWNER)
        assert tick.lines == []

    async def test_no_hop_and_no_line_for_a_task_with_no_origin(self, tick):
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=None)
        await pm_personal.complete_for_member(object(), task, OWNER)
        assert tick.hop["calls"] == [] and tick.lines == []

    async def test_a_failed_line_does_not_fail_the_tick(self, tick, monkeypatch):
        """A line that fails must not roll the tick back, so the line runs in
        a savepoint and is suppressed. The hop has a savepoint of its own."""
        async def _boom(_db, **_kw):
            raise RuntimeError("no timeline today")

        monkeypatch.setattr(pm_personal, "record_activity", _boom)
        savepoints: list[str] = []

        class _Nested:
            async def __aenter__(self):
                savepoints.append("in")

            async def __aexit__(self, *exc):
                savepoints.append("out")
                return False

        db = SimpleNamespace(begin_nested=_Nested)
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=ORIGIN)
        moved, marked = await pm_personal.complete_for_member(db, task, OWNER)
        assert moved["to"].category == "done"
        assert savepoints == ["in", "out", "in", "out"]
        assert marked == tick.hop["returns"], "the label step was lost"

    async def test_the_tick_hands_back_the_marked_thread(self, tick):
        task = SimpleNamespace(id="task-1", project_id="p-1", origin=ORIGIN)
        _moved, marked = await pm_personal.complete_for_member(object(), task, OWNER)
        assert marked == (ACCOUNT, THREAD, "stamp", None)
        tick.hop["returns"] = None
        _moved, marked = await pm_personal.complete_for_member(object(), task, OWNER)
        assert marked is None

    def test_the_label_step_gets_the_three_values_and_none_starts_nothing(self):
        from gateway.routes.email import automation

        jobs = BackgroundTasks()
        email_link.queue_label_step(jobs, None)
        assert jobs.tasks == []
        email_link.queue_label_step(
            jobs, email_link.ThreadMarkedDone(ACCOUNT, THREAD, "stamp"))
        [job] = jobs.tasks
        assert job.func is automation.settle_closed_task
        assert job.args == (ACCOUNT, THREAD, "stamp")


#: The gateway modules that may name the Done hop or the tick helper.
#: ``email_link.py`` holds the hop. ``personal.py`` holds the tick
#: (``complete_for_member``), behind the complete route and organize do-now.
#: ``item_lens.py`` closes the tasks of a thread that is already Done.
TICK_MODULES: frozenset[str] = frozenset({
    "routes/tasks/email_link.py",
    "routes/projects/personal.py",
    "routes/projects/item_lens.py",
})
_TICK_NAMES = ("propagate_task_done_to_thread", "complete_for_member")


def _names_in(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {a.name for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) for a in n.names}
    names |= {n.name for n in ast.walk(tree)
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return names


class TestThePatchRouteLeavesTheThreadAlone:
    """Option A (owner, 2026-11-11). A status move through PATCH never marks
    the thread Done. The R8 file proves the behaviour. This scan stops a
    later change that wires the hop into another module by accident. It sees
    a name in code, not a name in a string (advisory for ``getattr``)."""

    def test_only_the_tick_modules_reach_the_done_hop(self):
        found = {
            path.relative_to(GATEWAY).as_posix(): sorted(
                set(_TICK_NAMES) & _names_in(path))
            for path in sorted(GATEWAY.rglob("*.py"))
        }
        callers = {rel: hit for rel, hit in found.items() if hit}
        assert set(callers) <= TICK_MODULES, {
            rel: hit for rel, hit in callers.items() if rel not in TICK_MODULES}
        # The scan sees the three modules, so it is not blind.
        assert set(callers) == TICK_MODULES, callers


#: Each function that calls ``complete_for_member`` or ``_organize``, and what
#: it does with the thread that comes back. ``queue`` gives it to
#: ``queue_label_step`` after its block. ``return`` hands it to its own caller.
#: ``test`` reads it only: the thread of ``mark_done_by_thread`` has the label
#: job of its caller (``test_thread_done_mailbox_r8.py``).
MARK_CALLERS: dict[tuple[str, str], str] = {
    ("routes/projects/personal.py", "complete_task"): "queue",
    ("routes/projects/personal.py", "_organize"): "return",
    ("routes/projects/personal.py", "organize_my_task"): "queue",
    ("routes/projects/item_lens.py", "mark_done_by_thread"): "test",
}


def _ends_in(call: ast.AST, *names: str) -> bool:
    fn = getattr(call, "func", None)
    return isinstance(call, ast.Call) and (
        getattr(fn, "id", None) or getattr(fn, "attr", None)) in names


def _what_happens_to_the_mark(fn: ast.AST) -> set[str]:
    """What *fn* does with the second value of each such call: ``dropped``,
    ``queue``, ``queue in the block``, ``return`` or ``test``."""
    calls = [n for n in ast.walk(fn) if _ends_in(n, "complete_for_member", "_organize")]
    names: set[str] = set()
    for node in ast.walk(fn):
        value = getattr(node, "value", None)
        if (isinstance(node, ast.Assign) and isinstance(value, ast.Await)
                and value.value in calls
                and isinstance(node.targets[0], ast.Tuple)):
            second = node.targets[0].elts[1]
            if isinstance(second, ast.Name) and not second.id.startswith("_"):
                names.add(second.id)
                calls.remove(value.value)
    if calls:
        return {"dropped"}
    inside = {id(n) for block in ast.walk(fn) if isinstance(block, ast.AsyncWith)
              for n in ast.walk(block)}
    does: set[str] = set()
    for node in ast.walk(fn):
        if not any(isinstance(n, ast.Name) and n.id in names
                   and isinstance(n.ctx, ast.Load) for n in ast.walk(node)):
            continue
        if _ends_in(node, "queue_label_step"):
            does.add("queue in the block" if id(node) in inside else "queue")
        elif isinstance(node, ast.Return):
            does.add("return")
        elif isinstance(node, ast.If):
            does.add("test")
    return does or {"dropped"}


class TestNoCallerForgetsTheLabelStep:
    """Task 6520. The labels of the thread follow the commit of the tick, so
    each caller must hand on what ``complete_for_member`` gives back."""

    def test_each_caller_hands_on_the_marked_thread(self):
        found: dict[tuple[str, str], set[str]] = {}
        for path in sorted(GATEWAY.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if "complete_for_member" not in source:
                continue
            for fn in ast.walk(ast.parse(source)):
                if isinstance(fn, ast.AsyncFunctionDef) and any(
                        _ends_in(n, "complete_for_member", "_organize")
                        for n in ast.walk(fn)):
                    found[(path.relative_to(GATEWAY).as_posix(), fn.name)] = (
                        _what_happens_to_the_mark(fn))
        assert found == {k: {v} for k, v in MARK_CALLERS.items()}

    @pytest.mark.parametrize("body,want", [
        ("await complete_for_member(db, t, e)", "dropped"),
        ("moved = await complete_for_member(db, t, e)", "dropped"),
        ("moved, _m = await complete_for_member(db, t, e)", "dropped"),
        ("moved, m = await complete_for_member(db, t, e)", "dropped"),
        ("async with s() as db:\n  moved, m = await complete_for_member(db, t, e)\n"
         "  queue_label_step(jobs, m)", "queue in the block"),
        ("async with s() as db:\n  moved, m = await complete_for_member(db, t, e)\n"
         "queue_label_step(jobs, m)", "queue"),
    ])
    def test_the_scan_can_fail(self, body, want):
        code = "async def f():\n" + "\n".join(f"  {x}" for x in body.split("\n"))
        assert _what_happens_to_the_mark(ast.parse(code).body[0]) == {want}

    def test_a_direct_caller_cannot_leave_out_the_background_tasks(self):
        """A call with no request must still settle the labels. No code calls
        the two routes directly today. The argument has no default, so such a
        call gives one and runs it, or it fails at once."""
        for route in (pm_personal.complete_task, pm_personal.organize_my_task):
            got = inspect.signature(route).parameters["background"]
            assert got.default is inspect.Parameter.empty, route.__name__
