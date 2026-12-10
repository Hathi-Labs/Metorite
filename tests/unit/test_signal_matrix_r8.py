"""SW-128 (task 4824): the actor-by-read matrix of "who answered" and "who waits".

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.4 and §5.13.6 (the
FMEA of task 4823). This file is the fence of the family (R7).

**The shape.** One agent run asks one question, addressed (``for``) to
:data:`ADDRESSEE`. Six actors then meet each read:

* ``member``: the run's member.
* ``addressee``: the person that the question names in ``for``.
* ``viewer``: another member who watches the task. No role, not named.
* ``admin``: a member with the role ``admin``. Not named, not in the circle.
* ``server``: a line that the server writes on a working run
  (``write_strand_line``, the line of the sweep). It answers no question.
* ``also_for`` (SW-121f, task 5042): a second person that the question names
  in ``also_for``, beside :data:`ADDRESSEE` in ``for``. A watcher with no
  role. Only the question of this actor names them. With the flag off,
  ``also_for`` gives no right (the dark rule of SW-121f), so the route
  refuses them as it refuses the viewer. With the flag on, they answer as
  ``addressee``. For me lists the question for them in both modes. With the
  flag on, Waiting on me lists it too (SW-121e). The bell never reaches them
  (D249: the bell follows ``for``).
* ``stand_in`` (SW-121e, task 5041): an admin whom :data:`ADDRESSEE` chose as
  a stand-in (an active record of ``pm_answer_stand_ins``). With the flag
  off the record gives nothing, and the admin reads as ``admin``. With the
  flag on, the stand-in answers for the addressee, and For me, Waiting on me
  and the bell reach them (Q24d).

Two halves.

1. **Reader cells.** The question is open. Each read answers "does it reach
   this person": For me, Waiting on me, the bell, analytics waiting "on whom",
   and the roll-up ``person``. SW-121e adds ``can_answer`` of the list: the
   value on the row that the person reads (For me, or Everyone for a role
   holder), False with no row. The server line reads nothing, so it has no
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

**Two modes (SW-121d, task 5040, spec §5.13.8).** ``off`` is ``main``:
``AGENT_ANSWER_ADDRESSEE_ORGS`` names no org. ``on`` names the org in it and
in ``AGENT_QUESTIONS_ORGS``. SW-121e: ``on`` also names the org in
``AGENT_ANSWER_STAND_INS_ORGS``, so the ``stand_in`` cells can be True. With the flag on, only the addressee answers an
addressed question (Q24, D249). The route refuses the member and the admin
(403 ``answer_addressee_only``), so the run stays ``awaiting``, and neither has
an ``author`` cell. Analytics waiting names the addressee (FM 7). With the
flag off it names the run's member, as on ``main``, and the two cells hold
that value with no gap mark: the flip changes them, not a slice.
``addressee x wake`` is True in both modes: the vet reads ``steers`` (true
with the flag on), else the person in ``for`` (SW-120).

**SW-121e (task 5041, Q24d).** With the flag on, For me, Waiting on me and the
bell read ``agent_runs.answer_right_sql``, the reader twin of
``answer_right``. So ``member`` reads False in the three, and ``stand_in``
reads True. ``test_the_reader_twin_agrees_with_answer_right`` holds the
parity of the two texts for each actor in both modes. The gone addressee
(SW-121e2, task 5834) is not here.

**Open points that the cells record, with today's value.**

* ``member x answer``, ``wake``, ``state`` and ``needs_agent`` (mode ``off``):
  the member answers an addressed question, as on ``main``. Mode ``on`` holds
  the rule of Q24.
* ``admin x state`` and ``needs_agent`` (mode ``off``): the route takes the
  admin's prompt (D-EA-14), so the run reads ``answered``, while ``answer`` is
  empty. Mode ``on`` refuses it, so the run reads ``awaiting``.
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
    SECOND,
    WATCHER,
    _ask_for,
    _bells,
    _mine,
    _person,
    _role,
    watch,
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

#: The six actors. ``server`` is a line of the server, not a person.
ACTORS: dict[str, str | None] = {
    "member": MEMBER,
    "addressee": ADDRESSEE,
    "viewer": WATCHER,
    "admin": NAMED_ADMIN,
    "server": None,
    "also_for": SECOND,
    "stand_in": "sw121e-stand-in@askfor.test",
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

#: The two modes of ``AGENT_ANSWER_ADDRESSEE_ORGS`` (SW-121d).
MODES = ("off", "on")


def _cell(actor: str, read: str, expected: Any, gap: tuple[str, int] | None = None,
          why: str = "", *, mode: str = "off") -> Any:
    marks = [_gap(gap[0], gap[1], why)] if gap else []
    return pytest.param(mode, actor, read, expected, marks=marks,
                        id=f"{mode}-{actor}-{read}")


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
    # SW-121f: `why` of For me reads the second named person.
    _cell("also_for", "for_me", True),
    # SW-121e: with the flag off, the record gives nothing. An admin reads
    # Everyone, not For me.
    _cell("stand_in", "for_me", False),
    # Waiting on me (filters.agent_focus_clause("waiting"), the strip count).
    _cell("member", "waiting_on_me", True),
    _cell("addressee", "waiting_on_me", True),
    _cell("viewer", "waiting_on_me", False),
    _cell("admin", "waiting_on_me", False),
    # SW-121f: Waiting on me reads the answer set, which leaves also_for out
    # with the flag off. SW-121e moves it onto answer_right.
    _cell("also_for", "waiting_on_me", False),
    _cell("stand_in", "waiting_on_me", False),
    # The bell (agent_runs._comment). Expected: the answer set (SW-126).
    _cell("member", "bell", True),
    _cell("addressee", "bell", True),
    # SW-126 (task 4828, owner answer 7d33be22): the bell reads the texts of
    # For me, so a watcher gets none, and a role holder gets none unless named.
    _cell("viewer", "bell", False),
    _cell("admin", "bell", False),
    # SW-121f: the bell does not add the second named person (narrowed out).
    _cell("also_for", "bell", False),
    _cell("stand_in", "bell", False),
    # Analytics waiting "on whom" (analytics_waiting.questions_sql). SW-121
    # fixed FM 7 behind AGENT_ANSWER_ADDRESSEE_ORGS, so mode "on" holds the
    # fix (_ON_READERS). With the flag off the row names the run's member, as
    # on main. The flip, not a slice, changes these two cells, so they carry
    # no gap mark (SW-121d).
    _cell("member", "analytics_on_whom", True),
    _cell("addressee", "analytics_on_whom", False),
    _cell("viewer", "analytics_on_whom", False),
    _cell("admin", "analytics_on_whom", False),
    _cell("also_for", "analytics_on_whom", False),
    _cell("stand_in", "analytics_on_whom", False),
    # The roll-up `person` (rollup._waits).
    _cell("member", "rollup_person", False),
    _cell("addressee", "rollup_person", True),
    _cell("viewer", "rollup_person", False),
    _cell("admin", "rollup_person", False),
    _cell("also_for", "rollup_person", False),
    _cell("stand_in", "rollup_person", False),
    # SW-121e: `can_answer` of the list. With the flag off it is the answer
    # set of D-EA-14 plus the role test: the member, the addressee, and each
    # role holder on Everyone. The second named person reads False (the
    # known gap of SW-121f), and the viewer has no row.
    _cell("member", "can_answer", True),
    _cell("addressee", "can_answer", True),
    _cell("viewer", "can_answer", False),
    _cell("admin", "can_answer", True),
    _cell("also_for", "can_answer", False),
    _cell("stand_in", "can_answer", True),
]

#: SW-121d. The reader cells with the flag on. Analytics waiting names the
#: addressee, as the roll-up does (FM 7), so its two marks are gone.
#: SW-121e (Q24d). For me, Waiting on me and the bell read the reader twin of
#: ``answer_right``: the addressee, the second named person (not the bell,
#: D249) and the stand-in. The run's member reads none of the three, and
#: ``can_answer`` follows the rule, so the role test gives nothing here.
_ON_READERS: dict[tuple[str, str], Any] = {
    ("member", "analytics_on_whom"): False,
    ("addressee", "analytics_on_whom"): True,
    ("member", "for_me"): False,
    ("member", "waiting_on_me"): False,
    ("member", "bell"): False,
    ("also_for", "waiting_on_me"): True,
    ("also_for", "bell"): False,
    ("stand_in", "for_me"): True,
    ("stand_in", "waiting_on_me"): True,
    ("stand_in", "bell"): True,
    ("member", "can_answer"): False,
    ("admin", "can_answer"): False,
    ("also_for", "can_answer"): True,
    ("stand_in", "can_answer"): True,
}
READER_CELLS += [
    _cell(p.values[1], p.values[2],
          _ON_READERS.get((p.values[1], p.values[2]), p.values[3]), mode="on")
    for p in list(READER_CELLS)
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

    _cell("addressee", "answer", True),  # SW-120 (task 4819) fixed FM 1.
    _cell("addressee", "state", "answered"),
    _cell("addressee", "needs_agent", "answered"),
    # SW-121d (task 5040) fixed FM 4: with steers null, the vet passes the
    # person in `for` too (SW-120).
    _cell("addressee", "wake", True),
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

    # SW-121f: the dark rule. With the flag off, also_for gives no right, so
    # the route refuses the watcher that it names, as on main.
    _cell("also_for", "answer", False),
    _cell("also_for", "state", "awaiting"),
    _cell("also_for", "needs_agent", None),
    _cell("also_for", "wake", False),

    # SW-121e: with the flag off, the record gives nothing. The route takes
    # the prompt of the admin by the role test, as for `admin`.
    _cell("stand_in", "answer", False),
    _cell("stand_in", "state", "answered"),
    _cell("stand_in", "needs_agent", "answered"),
    _cell("stand_in", "wake", False),
    _cell("stand_in", "author", "person"),
]

#: SW-121d. The answerer cells with the flag on (Q24, D249). The route refuses
#: the member, the viewer and the admin (403), so the run stays ``awaiting``,
#: and none of the three has an ``author`` cell. Only the addressee answers.
ANSWER_CELLS += [
    _cell("member", "answer", False, mode="on"),
    _cell("member", "state", "awaiting", mode="on"),
    _cell("member", "needs_agent", None, mode="on"),
    _cell("member", "wake", False, mode="on"),

    _cell("addressee", "answer", True, mode="on"),
    _cell("addressee", "state", "answered", mode="on"),
    _cell("addressee", "needs_agent", "answered", mode="on"),
    _cell("addressee", "wake", True, mode="on"),
    _cell("addressee", "author", "person", mode="on"),

    _cell("viewer", "answer", False, mode="on"),
    _cell("viewer", "state", "awaiting", mode="on"),
    _cell("viewer", "needs_agent", None, mode="on"),
    _cell("viewer", "wake", False, mode="on"),

    _cell("admin", "answer", False, mode="on"),
    _cell("admin", "state", "awaiting", mode="on"),
    _cell("admin", "needs_agent", None, mode="on"),
    _cell("admin", "wake", False, mode="on"),

    _cell("server", "answer", False, mode="on"),
    _cell("server", "state", "working", mode="on"),
    _cell("server", "needs_agent", None, mode="on"),
    _cell("server", "wake", False, mode="on"),
    _cell("server", "author", "system", mode="on"),

    # SW-121f (Q24g choice (d)): the second named person answers as the
    # addressee, so the answer steers and wakes the watcher.
    _cell("also_for", "answer", True, mode="on"),
    _cell("also_for", "state", "answered", mode="on"),
    _cell("also_for", "needs_agent", "answered", mode="on"),
    _cell("also_for", "wake", True, mode="on"),
    _cell("also_for", "author", "person", mode="on"),

    # SW-121a (the cells deferred to SW-121e): the stand-in answers for the
    # addressee with the stamp `stand_in`, so the answer steers and wakes.
    _cell("stand_in", "answer", True, mode="on"),
    _cell("stand_in", "state", "answered", mode="on"),
    _cell("stand_in", "needs_agent", "answered", mode="on"),
    _cell("stand_in", "wake", True, mode="on"),
    _cell("stand_in", "author", "person", mode="on"),
]

#: SW-121d. The actors that the route refuses (403), by mode.
REFUSED: dict[str, frozenset[str]] = {
    "off": frozenset({"viewer", "also_for"}),
    "on": frozenset({"member", "viewer", "admin"}),
}


# ═══════════════════════════════════════════════════════════════════════════
# The world: the ask_for world, plus one epic over its task (the roll-up)
# ═══════════════════════════════════════════════════════════════════════════


@pytest.fixture
def m(ask_for_w):  # noqa: F811 — a fixture
    """The world of ``test_agent_ask_for_r8.py``, with the answer field on and
    the task under an epic. The epic is made once for the module."""
    w = ask_for_w
    if getattr(w, "stand_in", None) is None:
        stand_in = ACTORS["stand_in"]
        b.member(w.p, w.org, stand_in)
        _role(w.p, w.org, stand_in, "admin")
        w.stand_in = _person(stand_in, w.org, roles=("admin",))
    with w.p.admin_engine.begin() as c:
        # SW-121e. One active record: the addressee lets the stand-in answer.
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
        c.execute(text(
            "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in)"
            " VALUES (CAST(:o AS uuid), :g, :s)"),
            {"o": w.org, "g": ADDRESSEE, "s": ACTORS["stand_in"]})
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


def _mode(w: Any, monkeypatch: Any, mode: str) -> None:
    """SW-121d. Mode "on" names the org in ``AGENT_ANSWER_ADDRESSEE_ORGS`` and
    in ``AGENT_QUESTIONS_ORGS``. Mode "off" leaves the flag empty, as on
    ``main``, and the world keeps ``AGENT_QUESTIONS_ORGS`` at ``*``."""
    from acb_common import get_settings
    from gateway.routes.projects import filters

    settings = get_settings()
    if mode == "on":
        monkeypatch.setattr(settings, "agent_questions_orgs", str(w.org))
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", str(w.org))
        monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", str(w.org))
    else:
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "")
        monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "")
    _need(filters.answer_addressee_only(str(w.org)) is (mode == "on"), mode)
    _need(filters.answer_stand_ins_on(str(w.org)) is (mode == "on"), mode)


def _user(w: Any, actor: str) -> Any:
    return {"member": w.member, "addressee": w.lead, "viewer": w.watcher,
            "admin": w.named_admin, "also_for": w.second, "stand_in": w.stand_in}[actor]


async def _ask(w: Any, call: Any, actor: str | None = None) -> tuple[str, dict[str, Any]]:
    """Ask the one question. SW-121f: for the actor ``also_for`` only, the
    question names :data:`SECOND` in ``also_for``, who then watches the task."""
    also = ACTORS["also_for"] if actor == "also_for" else None
    with _setup_step():
        if also is not None:
            watch(w, also)
        run, asked = await _ask_for(w, call, ADDRESSEE, also=also)
    _need(asked.status_code == 201, asked.text)
    question = asked.json()["activity"]
    _need(question["content"].get("for") == ADDRESSEE, question)
    _need(question["content"].get("also_for") == also, question)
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
    panels must agree, so the key is the roll-up's ``person``. With the flag
    off the row has no ``person``, and it names only the run's ``member`` (§6.8
    E2, the member that the agent works for), which a reader takes as "on
    whom". SW-121 adds ``person`` with the flag on."""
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


async def _can_answer(w: Any, call: Any, actor: str, run: str) -> bool:
    """SW-121e. ``can_answer`` of the row that the actor reads: For me, or
    Everyone for a role holder. False when no list gives the actor the row."""
    user = _user(w, actor)
    with _setup_step():
        rows = await _mine(call, user)
    if agent_runs.holds_answer_role(user):
        got = await call(user, "GET", "/projects/agent-questions?scope=everyone")
        _need(got.status_code == 200, got.text)
        rows = [*rows, *got.json()["rows"]]
    found = {bool(r["can_answer"]) for r in rows if r["run_id"] == run}
    _need(len(found) <= 1, found)
    return found.pop() if found else False


READERS = {
    "for_me": _for_me,
    "waiting_on_me": _waiting_on_me,
    "bell": _bell,
    "analytics_on_whom": _analytics_on_whom,
    "rollup_person": _rollup_person,
    "can_answer": _can_answer,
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
@pytest.mark.parametrize(("mode", "actor", "read", "expected"), READER_CELLS)
async def test_reader_cell(m, monkeypatch, mode: str, actor: str, read: str,
                           expected: Any) -> None:
    _mode(m, monkeypatch, mode)
    async with _session(m.p) as call:
        run, _question = await _ask(m, call, actor)
        got = await READERS[read](m, call, actor, run)
    assert got == expected, f"{actor} x {read}: got {got!r}, want {expected!r}"


@_DB_GATE
@pytest.mark.parametrize(("mode", "actor", "read", "expected"), ANSWER_CELLS)
async def test_answer_cell(m, monkeypatch, mode: str, actor: str, read: str,
                           expected: Any) -> None:
    _mode(m, monkeypatch, mode)
    async with _session(m.p) as call:
        if actor == "server":
            run = await _server_line(m, call)
            mine = None
        else:
            run, _question = await _ask(m, call, actor)
            sent = await _act(call, _user(m, actor), run, type="prompt", selected=["pg"])
            refused = actor in REFUSED[mode]
            _need(sent.status_code == (403 if refused else 201), sent.text)
            if refused and mode == "on":
                # The 403 of the rule table (rule 5), never another refusal.
                detail = sent.json().get("detail")
                _need(isinstance(detail, dict)
                      and detail.get("error") == "answer_addressee_only", sent.text)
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


@_DB_GATE
@pytest.mark.parametrize("mode", MODES)
async def test_the_reader_twin_agrees_with_answer_right(m, monkeypatch, mode: str) -> None:
    """SW-121e. ``answer_right`` (the write side) and ``answer_right_sql`` (its
    reader twin, through ``person_may_answer_sql``) agree for each actor, in
    both modes. The role test is the one arm that the SQL never holds, so
    ``role`` reads as no reason. The bell reads the role of a stand-in from
    the database, and it must agree with the session. Only ``also_for``
    differs there, by D249."""
    _mode(m, monkeypatch, mode)
    people = [a for a in ACTORS if ACTORS[a] is not None]
    async with _session(m.p) as call:
        run, _question = await _ask(m, call, "also_for")
    got: dict[str, tuple[Any, Any, Any]] = {}
    async with (tenant_engine_scope(m.p.app_url.render_as_string(hide_password=False)),
                tenant_session(m.org) as db):
        row = (await db.execute(text("SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                                {"r": run})).fetchone()
        question = await agent_runs._newest_open_question(db, run)
        _need(row is not None and question is not None, run)
        for actor in people:
            user = _user(m, actor)
            right = await agent_runs.answer_right(db, row, question, user)
            rule = agent_runs.session_reader_rule(user)
            reason = (await db.execute(text(
                f"SELECT {agent_runs.answer_right_sql('r', rule=rule)}"
                " FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid)"),
                {"rid": run, "me": ACTORS[actor]})).scalar()
            bell_rule = agent_runs._bell_rule(row, "me")
            binds = {"rid": run, "me": ACTORS[actor]}
            if bell_rule.stand_ins:
                binds["stand_in_ranks"] = sorted(agent_runs.STAND_IN_ROLES)
            bell = (await db.execute(text(
                f"SELECT {agent_runs.person_may_answer_sql('r', rule=bell_rule)}"
                " FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid)"), binds)).scalar()
            got[actor] = (right, reason, bell)
    for actor, (right, reason, bell) in got.items():
        named = None if right in (None, "role") else right
        twin = None if reason is None else agent_runs.ANSWER_RIGHT_OF_REASON.get(reason, reason)
        assert twin == named, (mode, actor, right, reason)
        if not (mode == "on" and actor == "also_for"):
            assert bool(bell) == (named is not None), (mode, actor, right, bell)
    # The rule of the mode, read through the twin.
    if mode == "on":
        assert {a: got[a][0] for a in people} == {
            "member": None, "addressee": "addressee", "viewer": None, "admin": None,
            "also_for": "addressee", "stand_in": "stand_in"}
        assert got["also_for"][2] is False
    else:
        assert got["member"][0] == "member" and got["stand_in"][0] == "role"


def test_every_actor_has_a_row_for_every_read() -> None:
    """A new actor or a new read must get its cells, in each mode. The server
    line reads nothing, so it has no reader cells. An actor that the route
    refuses (403) writes nothing, so it has no author cell."""
    def cells(table: list[Any], mode: str) -> list[tuple[str, str]]:
        return [(p.values[1], p.values[2]) for p in table if p.values[0] == mode]

    assert {p.values[0] for p in READER_CELLS + ANSWER_CELLS} == set(MODES)
    readers = {(a, r) for a in ACTORS if a != "server" for r in READERS}
    reads = ("answer", "state", "needs_agent", "wake", "author")
    for mode in MODES:
        got = cells(READER_CELLS, mode)
        assert len(got) == len(set(got)) and set(got) == readers, mode
        answers = {(a, r) for a in ACTORS for r in reads} - {
            (a, "author") for a in REFUSED[mode]}
        got = cells(ANSWER_CELLS, mode)
        assert len(got) == len(set(got)) and set(got) == answers, mode


def test_the_flag_on_mode_holds_the_rule_of_q24() -> None:
    """SW-121d. The cells that the spec names for mode "on", and the gaps
    that it closes. A cell that keeps a mark in mode "on" fails here."""
    on = {(p.values[1], p.values[2]): p for p in READER_CELLS + ANSWER_CELLS
          if p.values[0] == "on"}
    want = {("member", "answer"): False, ("member", "state"): "awaiting",
            ("member", "wake"): False, ("admin", "state"): "awaiting",
            ("addressee", "wake"): True, ("member", "analytics_on_whom"): False,
            ("addressee", "analytics_on_whom"): True,
            # SW-121f: the second named person answers with the flag on.
            ("also_for", "answer"): True, ("also_for", "wake"): True}
    for key, value in want.items():
        assert on[key].values[3] == value, key
    assert not [k for k, p in on.items() if p.marks], "mode on holds no gap"
    off = {(p.values[1], p.values[2]): p for p in READER_CELLS + ANSWER_CELLS
           if p.values[0] == "off"}
    assert off[("addressee", "wake")].values[3] is True and not off[("addressee", "wake")].marks
    # The two analytics marks are gone in both modes. Mode "off" reads main.
    for actor in ("member", "addressee"):
        assert not off[(actor, "analytics_on_whom")].marks
    assert off[("member", "analytics_on_whom")].values[3] is True
    # SW-121e (Q24d): the narrowed For me, Waiting on me and bell, and the
    # stand-in cells of SW-121a.
    want = {("member", "for_me"): False, ("member", "waiting_on_me"): False,
            ("member", "bell"): False, ("stand_in", "for_me"): True,
            ("stand_in", "waiting_on_me"): True, ("stand_in", "bell"): True,
            ("also_for", "waiting_on_me"): True, ("also_for", "bell"): False,
            ("stand_in", "answer"): True, ("stand_in", "wake"): True,
            ("admin", "can_answer"): False, ("member", "can_answer"): False,
            ("addressee", "can_answer"): True, ("stand_in", "can_answer"): True,
            ("also_for", "can_answer"): True}
    for key, value in want.items():
        assert on[key].values[3] == value, key
    # Mode "off" keeps the value of main for each changed cell.
    main = {("member", "for_me"): True, ("member", "waiting_on_me"): True,
            ("member", "bell"): True, ("also_for", "waiting_on_me"): False,
            ("also_for", "bell"): False, ("stand_in", "for_me"): False,
            ("stand_in", "waiting_on_me"): False, ("stand_in", "bell"): False,
            ("admin", "can_answer"): True, ("member", "can_answer"): True}
    for key, value in main.items():
        assert off[key].values[3] == value, key


def test_every_gap_names_a_slice_and_a_task() -> None:
    for p in READER_CELLS + ANSWER_CELLS:
        for mark in p.marks:
            if mark.name == "xfail":
                assert mark.kwargs["strict"] is True
                assert mark.kwargs["raises"] is AssertionError
                slices = {f"{sid} task {num}:" for sid, num in (SW120, SW121, SW123, SW126)}
                assert any(mark.kwargs["reason"].startswith(x) for x in slices), mark.kwargs
