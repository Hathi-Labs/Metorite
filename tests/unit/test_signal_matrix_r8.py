"""SW-128 (task 4824): the actor-by-read matrix of "who answered" and "who waits".

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.4 and §5.13.6 (the
FMEA of task 4823). This file is the fence of the family (R7).

**The shape.** One agent run asks one question, addressed (``for``) to
:data:`ADDRESSEE`. Five actors then meet each read:

* ``member``: the run's member.
* ``addressee``: the person that the question names in ``for``.
* ``viewer``: another member who watches the task. No role, not named.
* ``admin``: a member with the role ``admin``. Not named, not in the circle.
* ``server``: a line that the server writes on a working run
  (``write_strand_line``, the line of the sweep). It answers no question.

Two halves.

1. **Reader cells.** The question is open. Each read answers "does it reach
   this person": For me, Waiting on me, the bell, analytics waiting "on whom",
   and the roll-up ``person``. The server line reads nothing, so it has no
   reader cells.
2. **Answerer cells.** The actor answers the question (a ``prompt``). For the
   server, the agent works (a thought), and the server writes its line. Then
   each read of the run: ``answer`` (``live_answer_sql``), ``state``,
   ``needs_agent``, the answer watcher's wake, and the edge ``author`` of the
   line. The wake runs the watcher's own rules: ``needs_agent`` lists the run,
   ``wanted()`` keeps it, and ``make_vet()`` passes it.

**Each cell holds its expected value.** A cell that is wrong on ``main`` is
``xfail(strict=True, raises=AssertionError)`` and names the slice and the task
that fix it. A fix that does not flip its cell fails here: ``strict`` turns an
XPASS red. The fix removes the mark in the same PR. Only the value check of a
cell raises ``AssertionError``. A failed step before it raises
:class:`MatrixSetupError`, also an ``assert`` inside a borrowed helper
(:func:`_setup_step`), so a broken setup can never pass as the known gap. A new actor or a new read gets a new row of
:data:`READER_CELLS` or :data:`ANSWER_CELLS`, so it cannot drift in silence.

**The fixtures.** The world of ``test_agent_ask_for_r8.py`` (``world``, ``w``),
on the promoted catalog as the NON-privileged app role, so FORCE RLS holds.
This file adds one epic over the task, for the roll-up. No second fixture set.

**Where the spec sets a value, the cell follows the spec.**

* ``answer`` and ``wake``: §5.13.3 item 1. "The run's member, or the addressee
  of that question" answered. So the admin's prompt is no answer, and no wake.
* ``bell``: SW-126, "the bell audience comes from the answer set", and FM 6.
  The bell reads the texts of For me, so it holds neither the watcher nor the
  admin role (owner answer ``7d33be22``, task 4828). A named admin gets one.
* analytics "on whom": FM 7. It must agree with the roll-up, so the matrix
  reads the roll-up's key ``person`` on both panels (:func:`_on_whom`).

**Open points that the cells record, with today's value.**

* ``member x answer``, ``wake``, ``state`` and ``needs_agent``: Q24 (task 4821)
  may refuse the member's answer to an addressed question. SW-121 then changes
  these four cells.
* ``admin x state`` and ``needs_agent``: the route takes the admin's prompt
  (D-EA-14), so the run reads ``answered``, while ``answer`` is empty. SW-121
  decides whether the route or the reads change.
* ``admin x for_me`` and ``waiting_on_me``: For me and Waiting on me leave the
  role out (``person_may_answer_sql``). An admin reads the Everyone tab.
  SW-126 (task 4828) reads "the bell, For me and the ask_on_task text read one
  audience text". So SW-126 sets these two cells and ``admin x bell`` together:
  with the role in that text, it changes these two cells to True. Without the
  role, ``admin x bell`` changes to False.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_signal_matrix_r8.py -v -rxs
"""

from __future__ import annotations

import importlib.util
import pathlib
import time
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")
pytest.importorskip("agent_edge", reason="agent edge not installed")

from agent_edge import tools as edge_tools
from gateway.db import tenant_session
from gateway.routes.projects import agent_runs
from sqlalchemy import text

from tests.unit import _agent_board_r8 as b
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    CREATOR,
    LEAD,
    MEMBER,
    NAMED_ADMIN,
    WATCHER,
    _ask_for,
    _bells,
    _mine,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_runs_r8 import _act, _session, _start
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

#: The person that the question names in ``for``. The lead of the project is in
#: the circle, and holds no role.
ADDRESSEE = LEAD

#: The five actors. ``server`` is a line of the server, not a person.
ACTORS: dict[str, str | None] = {
    "member": MEMBER,
    "addressee": ADDRESSEE,
    "viewer": WATCHER,
    "admin": NAMED_ADMIN,
    "server": None,
}

_WATCHER_PATH = (pathlib.Path(__file__).resolve().parents[2]
                 / "scripts" / "home_server" / "answer_watcher.py")


class MatrixSetupError(Exception):
    """A step before the value check of a cell failed. It is not an
    ``AssertionError``, so an xfail cell never takes it as its gap."""


def _need(ok: Any, detail: Any) -> None:
    if not ok:
        raise MatrixSetupError(detail)


class _setup_step:
    """Turns an ``AssertionError`` of a borrowed helper (``_start``, ``_mine``)
    into :class:`MatrixSetupError`."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, kind: Any, exc: Any, _tb: Any) -> None:
        if kind is not None and issubclass(kind, AssertionError):
            raise MatrixSetupError(str(exc)) from exc


def _watcher() -> Any:
    """The box answer watcher, loaded from its file as its own test loads it."""
    spec = importlib.util.spec_from_file_location("answer_watcher_matrix", _WATCHER_PATH)
    _need(spec is not None and spec.loader is not None, _WATCHER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _gap(slice_id: str, task: int, why: str) -> Any:
    """A cell that is wrong on main. The slice that fixes it must flip it."""
    return pytest.mark.xfail(strict=True, raises=AssertionError,
                              reason=f"{slice_id} task {task}: {why}")


SW120 = ("SW-120", 4819)
SW121 = ("SW-121", 4825)
SW123 = ("SW-123", 4826)
SW126 = ("SW-126", 4828)


def _cell(actor: str, read: str, expected: Any, gap: tuple[str, int] | None = None,
          why: str = "") -> Any:
    marks = [_gap(gap[0], gap[1], why)] if gap else []
    return pytest.param(actor, read, expected, marks=marks, id=f"{actor}-{read}")


# ═══════════════════════════════════════════════════════════════════════════
# The cells
# ═══════════════════════════════════════════════════════════════════════════

#: Reader cells: the question is open, and ``for`` names :data:`ADDRESSEE`.
#: The value is True when the read reaches (or names) the actor.
READER_CELLS = [
    # For me (agent_questions.questions_sql, scope=mine).
    _cell("member", "for_me", True),
    _cell("addressee", "for_me", True),
    _cell("viewer", "for_me", False),
    _cell("admin", "for_me", False),
    # Waiting on me (filters.agent_focus_clause("waiting"), the strip count).
    _cell("member", "waiting_on_me", True),
    _cell("addressee", "waiting_on_me", True),
    _cell("viewer", "waiting_on_me", False),
    _cell("admin", "waiting_on_me", False),
    # The bell (agent_runs._comment). Expected: the answer set (SW-126).
    _cell("member", "bell", True),
    _cell("addressee", "bell", True),
    # SW-126 (task 4828, owner answer 7d33be22): the bell reads the texts of
    # For me, so a watcher gets none, and a role holder gets none unless named.
    _cell("viewer", "bell", False),
    _cell("admin", "bell", False),
    # Analytics waiting "on whom" (analytics_waiting.questions_sql).
    _cell("member", "analytics_on_whom", False, SW121,
          "analytics waiting names the run's member, not the addressee (FM 7)"),
    _cell("addressee", "analytics_on_whom", True, SW121,
          "analytics waiting names the run's member, not the addressee (FM 7)"),
    _cell("viewer", "analytics_on_whom", False),
    _cell("admin", "analytics_on_whom", False),
    # The roll-up `person` (rollup._waits).
    _cell("member", "rollup_person", False),
    _cell("addressee", "rollup_person", True),
    _cell("viewer", "rollup_person", False),
    _cell("admin", "rollup_person", False),
]

#: Answerer cells: the actor answers the open question, or the server writes
#: its line. Each read is of the run after that act.
#:
#: * ``answer``: True when the run's ``answer`` is the actor's prompt.
#: * ``state`` and ``needs_agent``: the value on the run.
#: * ``wake``: the box watcher starts a session: ``needs_agent`` lists the run
#:   and its vet passes.
#: * ``author``: the edge ``author`` of the actor's line.
ANSWER_CELLS = [
    _cell("member", "answer", True),  # Q24 (task 4821) may change it, in SW-121.
    _cell("member", "state", "answered"),
    _cell("member", "needs_agent", "answered"),
    _cell("member", "wake", True),
    _cell("member", "author", "person"),

    _cell("addressee", "answer", True, SW120,
          "live_answer_sql counts a prompt by the run's member only (FM 1)"),
    _cell("addressee", "state", "answered"),
    _cell("addressee", "needs_agent", "answered"),
    _cell("addressee", "wake", True, SW121,
          "the watcher vet passes a prompt by the run's member only (FM 4)"),
    _cell("addressee", "author", "person"),

    # The route refuses the watcher (403), so nothing moves.
    _cell("viewer", "answer", False),
    _cell("viewer", "state", "awaiting"),
    _cell("viewer", "needs_agent", None),
    _cell("viewer", "wake", False),

    # §5.13.3 item 1: the admin's prompt is no answer. The route takes it.
    _cell("admin", "answer", False),
    _cell("admin", "state", "answered"),
    _cell("admin", "needs_agent", "answered"),
    _cell("admin", "wake", False),
    _cell("admin", "author", "person"),

    # A server line on a working run is no answer, and no person's line.
    _cell("server", "answer", False),
    _cell("server", "state", "working"),
    _cell("server", "needs_agent", None),
    _cell("server", "wake", False),
    # SW-123 (task 4826, PR 3355) fixed FM 9. It merged nine minutes after
    # this matrix, so the strict xfail turned main red. The cell passes now.
    _cell("server", "author", "system"),
]


# ═══════════════════════════════════════════════════════════════════════════
# The world: the ask_for world, plus one epic over its task (the roll-up)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.fixture
def m(ask_for_w):  # noqa: F811 — a fixture
    """The world of ``test_agent_ask_for_r8.py``, with the answer field on and
    the task under an epic. The epic is made once for the module."""
    w = ask_for_w
    if getattr(w, "epic", None) is None:
        with w.p.admin_engine.begin() as c:
            kind = c.execute(text(
                "INSERT INTO pm_task_types (project_id, name, organization_id, is_epic)"
                " VALUES (CAST(:p AS uuid), :n, CAST(:o AS uuid), true) RETURNING id"),
                {"p": w.proj["root"], "o": w.org, "n": f"SW128 {uuid.uuid4().hex[:8]}"},
            ).scalar()
        w.epic = b.task(w.p, w.org, CREATOR, w.proj, title="The release epic")
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_tasks SET type_id = CAST(:k AS uuid)"
                           " WHERE id = CAST(:e AS uuid)"), {"k": str(kind), "e": w.epic})
            c.execute(text("UPDATE pm_tasks SET parent_task_id = CAST(:e AS uuid)"
                           " WHERE id = CAST(:t AS uuid)"), {"e": w.epic, "t": w.task})
    return w


@pytest.fixture(autouse=True)
def _answer_flag(monkeypatch):
    """The run's ``answer`` field ships behind ``agent_answer_change_enabled``."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_answer_change_enabled", True)


def _user(w: Any, actor: str) -> Any:
    return {"member": w.member, "addressee": w.lead, "viewer": w.watcher,
            "admin": w.named_admin}[actor]


async def _ask(w: Any, call: Any) -> tuple[str, dict[str, Any]]:
    with _setup_step():
        run, asked = await _ask_for(w, call, ADDRESSEE)
    _need(asked.status_code == 201, asked.text)
    question = asked.json()["activity"]
    _need(question["content"].get("for") == ADDRESSEE, question)
    return run, question


# ═══════════════════════════════════════════════════════════════════════════
# The reads
# ═══════════════════════════════════════════════════════════════════════════


async def _for_me(w: Any, call: Any, actor: str, run: str) -> bool:
    with _setup_step():
        rows = await _mine(call, _user(w, actor))
    return run in [r["run_id"] for r in rows]


async def _waiting_on_me(w: Any, call: Any, actor: str, run: str) -> bool:
    got = await call(_user(w, actor), "GET", f"/projects/{w.proj['id']}/agent-summary")
    _need(got.status_code == 200, got.text)
    return got.json()["waiting_on_you"] == 1


async def _bell(w: Any, call: Any, actor: str, run: str) -> bool:
    return ACTORS[actor] in _bells(w)


def _on_whom(row: dict[str, Any]) -> str | None:
    """The person that an analytics question row waits on. FM 7: the two
    panels must agree, so the key is the roll-up's ``person``. Today the row has
    no ``person``, and it names only the run's ``member`` (§6.8 E2, the member
    that the agent works for), which a reader takes as "on whom"."""
    return row["person"] if "person" in row else row.get("member")


async def _analytics_on_whom(w: Any, call: Any, actor: str, run: str) -> bool:
    body = {"project_id": w.proj["id"], "config": {
        "sections": ["waiting"], "weeks": 12, "skip_current_week": False}}
    got = await call(w.named_admin, "POST", "/projects/reports/preview", body)
    _need(got.status_code == 200, got.text)
    rows = [r for r in got.json()["sections"]["waiting"]["questions"] if r["run_id"] == run]
    _need(len(rows) == 1, rows)
    # §6.8 E2: ``member`` names the member that the agent works for. A fix of
    # FM 7 adds the person waited on and keeps this key as it is.
    _need(rows[0].get("member") == MEMBER, rows[0])
    return _on_whom(rows[0]) == ACTORS[actor]


async def _rollup_person(w: Any, call: Any, actor: str, run: str) -> bool:
    got = await call(w.named_admin, "GET", f"/projects/tasks/{w.epic}")
    _need(got.status_code == 200, got.text)
    items = [i for i in got.json()["rollup"]["waits"]["items"] if i["run_id"] == run]
    _need(len(items) == 1, items)
    return items[0]["person"] == ACTORS[actor]


READERS = {
    "for_me": _for_me,
    "waiting_on_me": _waiting_on_me,
    "bell": _bell,
    "analytics_on_whom": _analytics_on_whom,
    "rollup_person": _rollup_person,
}


async def _server_line(w: Any, call: Any) -> str:
    """A working run: the agent starts it and posts a thought. Then the server
    writes the strand line of the sweep through the real writer, in its own
    committed tenant session, as the sweep writes it. Returns the run id."""
    with _setup_step():
        run = (await _start(w, call, user=w.agent, task=w.task))["id"]
    thought = await _act(call, w.agent, run, type="thought", body="Working on it.")
    _need(thought.status_code == 201, thought.text)
    async with (tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)),
                tenant_session(w.org) as db):
        row = (await db.execute(text("SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                                {"r": run})).fetchone()
        _need(row is not None, run)
        await agent_runs.write_strand_line(db, row, "SW-128: a line of the server.")
    return run


async def _run_read(w: Any, call: Any, run: str) -> dict[str, Any]:
    got = await call(w.agent, "GET", f"/projects/agent-runs/{run}")
    _need(got.status_code == 200, got.text)
    return got.json()


async def _needs_agent_ids(w: Any, call: Any) -> list[str]:
    """The runs that ``list_agent_runs needs_agent=true`` gives the watcher."""
    got = await call(w.agent, "GET", "/projects/agent-runs?needs_agent=true")
    _need(got.status_code == 200, got.text)
    return got.json()["rows"]


def _wake(listed: list[dict[str, Any]], body: dict[str, Any], monkeypatch: Any) -> bool:
    """The box watcher's own rules over the edge shape of the run: the run is in
    ``needs_agent`` (``fetch_runs``), ``wanted()`` keeps it, and the vet of
    ``make_vet()`` passes it. ``_rpc`` serves the edge projection of the run's
    activities, so the vet reads what ``get_agent_run`` gives a real watcher.
    The clock is past the quiet window, as the next tick of the watcher sees it."""
    aw = _watcher()
    rows = [edge_tools.agent_run(r) for r in listed if r["id"] == body["run"]["id"]]
    if not rows:
        return False
    msg = {"result": {"structuredContent": {
        "activities": [edge_tools.run_activity(a) for a in body["activities"]],
        "cursor": None,
    }}}

    def rpc(_token: str, _sid: Any, _rid: int, name: str, _args: dict[str, Any]) -> Any:
        _need(name == "get_agent_run", name)
        return msg

    monkeypatch.setattr(aw, "_rpc", rpc)
    kept = aw.wanted(rows, time.time() + aw.QUIET_S + 3600)
    return bool(kept) and aw.make_vet("token", "sid")(kept[0])


# ═══════════════════════════════════════════════════════════════════════════
# The matrix
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
@pytest.mark.parametrize(("actor", "read", "expected"), READER_CELLS)
async def test_reader_cell(m, actor: str, read: str, expected: Any) -> None:
    async with _session(m.p) as call:
        run, _question = await _ask(m, call)
        got = await READERS[read](m, call, actor, run)
    assert got == expected, f"{actor} x {read}: got {got!r}, want {expected!r}"


@_DB_GATE
@pytest.mark.parametrize(("actor", "read", "expected"), ANSWER_CELLS)
async def test_answer_cell(m, monkeypatch, actor: str, read: str, expected: Any) -> None:
    async with _session(m.p) as call:
        if actor == "server":
            run = await _server_line(m, call)
            mine = None
        else:
            run, _question = await _ask(m, call)
            sent = await _act(call, _user(m, actor), run, type="prompt", selected=["pg"])
            _need(sent.status_code == (403 if actor == "viewer" else 201), sent.text)
            mine = sent.json()["activity"]["id"] if sent.status_code == 201 else None
        body = await _run_read(m, call, run)
        listed = await _needs_agent_ids(m, call)
    the_run = body["run"]
    acts = body["activities"]
    if read == "answer":
        answer = the_run.get("answer")
        got: Any = bool(answer and mine and answer["id"] == mine)
    elif read == "state":
        got = the_run["state"]
    elif read == "needs_agent":
        got = the_run["needs_agent"]
    elif read == "wake":
        got = _wake(listed, body, monkeypatch)
    elif read == "author":
        if actor == "server":
            lines = [a for a in acts if (a.get("content") or {}).get("system")]
        else:
            lines = [a for a in acts if a["id"] == mine]
        _need(len(lines) == 1, lines)
        got = edge_tools.run_activity(lines[0])["author"]
    else:  # pragma: no cover — a new read needs its branch here
        raise MatrixSetupError(f"unknown read {read}")
    assert got == expected, f"{actor} x {read}: got {got!r}, want {expected!r}"


def test_every_actor_has_a_row_for_every_read() -> None:
    """A new actor or a new read must get its cells. The server line reads
    nothing, so it has no reader cells. The viewer writes nothing (403), so it
    has no author cell."""
    def cells(table: list[Any]) -> set[tuple[str, str]]:
        return {(p.values[0], p.values[1]) for p in table}

    readers = {(a, r) for a in ACTORS if a != "server" for r in READERS}
    assert cells(READER_CELLS) == readers
    reads = ("answer", "state", "needs_agent", "wake", "author")
    answers = {(a, r) for a in ACTORS for r in reads} - {("viewer", "author")}
    assert cells(ANSWER_CELLS) == answers


def test_every_gap_names_a_slice_and_a_task() -> None:
    for p in READER_CELLS + ANSWER_CELLS:
        for mark in p.marks:
            if mark.name == "xfail":
                assert mark.kwargs["strict"] is True
                assert mark.kwargs["raises"] is AssertionError
                slices = {f"{sid} task {num}:" for sid, num in (SW120, SW121, SW123, SW126)}
                assert any(mark.kwargs["reason"].startswith(x) for x in slices), mark.kwargs
