"""SW-122 (task 4820): ``list_agent_runs waiting_on`` lists the runs that wait
on a named person, by the rule of For me, from one SQL text.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.6 (SW-122), §5.13.3
item 4 and §5.13.2 row 2. A supervisor reports a wait only from this read and
the PR state, never from a thought line.

The rule. ``GET /projects/agent-runs?waiting_on=P`` lists each run that For me
of P lists (``agent_runs.waits_on_sql``), inside the task visibility of the
CALLER. The caller can already read each such run through its task, so the
read never widens visibility (R5). With ``AGENT_QUESTIONS_ORGS`` off for the
org, For me answers 404, and so does ``waiting_on``.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. The world is the one of
``test_agent_ask_for_r8.py``. P is its watcher, and the caller is its admin,
who sees every task of P.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_waiting_on_r8.py -v -rs

**The mutations (R7).** Each one turns the named test red. ``R`` is
``routes/projects/agent_runs.py``, ``Q`` is
``routes/projects/agent_questions.py`` and ``E`` is ``agent_edge/tools.py``.

* M1. ``R`` ``list_my_agent_runs``: ignore ``waiting_on``.
  ``test_for_me_of_p_equals_waiting_on_p``.
* M2. ``R`` ``waits_on_sql``: drop the reason test (``IS NOT NULL``).
  ``test_for_me_of_p_equals_waiting_on_p``.
* M3. ``R`` ``list_my_agent_runs``: drop the task visibility clause with
  ``waiting_on``. ``test_a_hidden_task_never_leaks_through_waiting_on``.
* M4. ``R`` ``list_my_agent_runs``: bind ``waiting_on`` as given, not in lower
  case. ``test_waiting_on_in_mixed_case_matches``.
* M5. ``Q`` ``questions_sql``: stop reading ``waits_on_sql``.
  ``TestTheOneText::test_for_me_and_waiting_on_read_one_text``.
* M6. ``E`` ``_list_agent_runs``: drop ``waiting_on`` from the query.
  ``TestTheEdge::test_the_edge_sends_waiting_on``.
* M7. ``R`` ``list_my_agent_runs``: skip the flag test of For me.
  ``test_with_for_me_off_waiting_on_answers_404``.
* M8. ``R`` ``waits_on_sql``: drop the ``awaiting`` status test.
  ``test_a_run_that_is_not_awaiting_never_waits``.
* M9. ``R`` ``waits_on_sql``: drop ``open_question_sql``.
  ``test_an_awaiting_run_with_no_open_question_never_waits``.
* M10. ``E`` ``_list_agent_runs``: say "Task not found." on the 404 of
  ``waiting_on``. ``TestTheEdge::test_the_404_of_waiting_on_names_the_flag``.
* M11 (SW-121e, task 5041). ``R`` ``_waiting_on_clause``: read
  ``waits_on_sql`` with the rule of ``main``, or take the role of the named
  person from the session of the caller.
  ``test_with_the_rule_on_waiting_on_follows_answer_right``.
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")
pytest.importorskip("agent_edge", reason="agent edge not installed")

from acb_common import get_settings
from agent_edge import tools as edge_tools
from gateway.routes.projects import agent_questions, agent_runs

from tests.unit import _agent_board_r8 as b
from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    CREATOR,
    LEAD,
    MEMBER,
    NAMED_ADMIN,
    WATCHER,
    _ask_for,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_runs_r8 import _act, _principal, _seed_connection, _session
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

#: The person that the runs wait on.
P = WATCHER


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic: one text, and the edge
# ═══════════════════════════════════════════════════════════════════════════


class TestTheOneText:

    def test_for_me_and_waiting_on_read_one_text(self) -> None:
        """M5. For me and ``waiting_on`` call the same helper."""
        assert agent_runs.waits_on_sql("r") in agent_questions.questions_sql(
            "TRUE", SimpleNamespace(unrestricted=False, agent=None))
        source = inspect.getsource(agent_runs.list_my_agent_runs)
        assert "_waiting_on_clause(" in source
        assert "waits_on_sql(" in inspect.getsource(agent_runs._waiting_on_clause)

    def test_the_helper_holds_the_rule_of_for_me(self) -> None:
        sql = agent_runs.waits_on_sql("r", me="won")
        assert agent_runs.listed_question_sql("r", me="won") in sql
        assert f"{agent_runs.question_reason_sql('r', me='won')} IS NOT NULL" in sql
        assert ":me" not in sql


class TestTheEdge:

    async def test_the_edge_sends_waiting_on(self, monkeypatch) -> None:
        """M6. The edge passes the address to the gateway as given."""
        sent: list[Any] = []

        async def fake_get(ctx: Any, route: str, nf: Any, query: Any = None) -> Any:
            sent.append(list(query or []))
            return {"rows": [], "next_cursor": None}

        monkeypatch.setattr(edge_tools, "_get", fake_get)
        await edge_tools._list_agent_runs(SimpleNamespace(session=None),
                                          {"waiting_on": "Vijay@Example.com"})
        assert ("waiting_on", "Vijay@Example.com") in sent[0]

    async def test_the_404_of_waiting_on_names_the_flag(self, monkeypatch) -> None:
        """M10. The 404 of ``waiting_on`` says that For me is off, not that a
        task is missing."""
        texts: list[Any] = []

        async def fake_get(ctx: Any, route: str, nf: Any, query: Any = None) -> Any:
            texts.append(nf)
            return {"rows": [], "next_cursor": None}

        monkeypatch.setattr(edge_tools, "_get", fake_get)
        ctx = SimpleNamespace(session=None)
        await edge_tools._list_agent_runs(ctx, {"waiting_on": "p@example.com"})
        await edge_tools._list_agent_runs(ctx, {})
        assert texts == [edge_tools.TEXT_WAITS_OFF, edge_tools.TEXT_TASK_NOT_FOUND]

    def test_the_tool_takes_an_email_only(self) -> None:
        prop = edge_tools.LIST_AGENT_RUNS.input_schema["properties"]["waiting_on"]
        assert prop["type"] == "string" and prop["maxLength"] == edge_tools.MAX_ADDRESS_CHARS
        assert edge_tools.LIST_AGENT_RUNS.params["waiting_on"] == "waiting_on"
        assert "waiting_on" in edge_tools.LIST_AGENT_RUNS.description
        with pytest.raises(edge_tools.ToolError):
            edge_tools.check_input(edge_tools.LIST_AGENT_RUNS.input_schema,
                                   {"waiting_on": "not an email"})


# ═══════════════════════════════════════════════════════════════════════════
# R8: the world
# ═══════════════════════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def tasks(world):  # noqa: F811 — a fixture
    """One task for each case, as one task holds one open run. P gets an
    agent connection of its own."""
    p, org, proj = world.p, world.org, world.proj
    ns = SimpleNamespace(
        own=b.task(p, org, CREATOR, proj, title="P's own run"),
        created=b.task(p, org, P, proj, title="P created it"),
        assigned=b.task(p, org, CREATOR, proj, assignee=P, title="P is assigned"),
        other=b.task(p, org, CREATOR, proj, title="Asked of the lead"),
        answered=b.task(p, org, P, proj, title="Answered already"),
    )
    ns.p_agent = _principal(P, org, agent_connection=_seed_connection(p, org, P))
    return ns


@pytest.fixture
def w(ask_for_w, tasks):  # noqa: F811 — a fixture
    ask_for_w.t = tasks
    return ask_for_w


async def _asked(call: Any, user: Any, w: Any, task: str, named: str | None) -> str:
    """A run of *user* on *task* with one open question."""
    run, asked = await _ask_for(SimpleNamespace(agent=user), call, named, task=task)
    assert asked.status_code == 201, asked.text
    return run


async def _plant(w: Any, call: Any) -> dict[str, str]:
    """The runs of acceptance 1. Returns each run id by its case."""
    runs = {
        "asked_p": await _asked(call, w.agent, w, w.task, P),
        "p_own": await _asked(call, w.t.p_agent, w, w.t.own, None),
        "p_created": await _asked(call, w.agent, w, w.t.created, None),
        "p_assigned": await _asked(call, w.agent, w, w.t.assigned, None),
        "asked_lead": await _asked(call, w.agent, w, w.t.other, LEAD),
    }
    answered = await _asked(call, w.agent, w, w.t.answered, None)
    got = await _act(call, w.member, answered, type="prompt", selected=["pg"])
    assert got.status_code == 201, got.text
    runs["answered"] = answered
    return runs


async def _for_me(call: Any, user: Any) -> list[dict[str, Any]]:
    got = await call(user, "GET", "/projects/agent-questions?scope=mine&limit=200")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["counts"]["mine"] == len(body["rows"]), body
    return body["rows"]


async def _waiting_on(call: Any, user: Any, who: str | None) -> list[dict[str, Any]]:
    path = "/projects/agent-runs?limit=100"
    if who is not None:
        path += f"&waiting_on={who}"
    got = await call(user, "GET", path)
    assert got.status_code == 200, got.text
    assert got.json()["next_cursor"] is None
    return got.json()["rows"]


# ═══════════════════════════════════════════════════════════════════════════
# R8: the acceptance
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_for_me_of_p_equals_waiting_on_p(w) -> None:
    """Acceptance 1. The admin sees every task of P. So the runs of
    ``waiting_on=P`` are the runs of For me of P, as a set."""
    async with _session(w.p) as call:
        runs = await _plant(w, call)
        mine = {r["run_id"] for r in await _for_me(call, w.watcher)}
        listed = {r["id"] for r in await _waiting_on(call, w.named_admin, P)}
    expected = {runs[k] for k in ("asked_p", "p_own", "p_created", "p_assigned")}
    assert mine == expected, (mine, runs)
    assert listed == mine, (listed, mine, runs)


@_DB_GATE
@pytest.mark.parametrize("on", [False, True], ids=["flag_off", "flag_on"])
async def test_with_the_rule_on_waiting_on_follows_answer_right(w, monkeypatch, on) -> None:
    """SW-121e (Q24d). The question names :data:`LEAD`. :data:`NAMED_ADMIN`,
    who holds the role admin in the database, is a stand-in of the lead. The
    caller is the stand-in, so the session role is not the role of the named
    person. With both flags on, ``waiting_on`` of the stand-in lists the run,
    and ``waiting_on`` of the run's member does not. With the flags off, it is
    as on ``main``. For me agrees in both states."""
    from sqlalchemy import text

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "*" if on else "")
    monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "*" if on else "")
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
        c.execute(text(
            "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in)"
            " VALUES (CAST(:o AS uuid), :g, :s)"), {"o": w.org, "g": LEAD, "s": NAMED_ADMIN})
    try:
        async with _session(w.p) as call:
            run = await _asked(call, w.agent, w, w.t.other, LEAD)
            of_stand_in = {r["id"] for r in await _waiting_on(call, w.named_admin, NAMED_ADMIN)}
            of_member = {r["id"] for r in await _waiting_on(call, w.named_admin, MEMBER)}
            of_lead = {r["id"] for r in await _waiting_on(call, w.named_admin, LEAD)}
            mine = {r["run_id"] for r in await _for_me(call, w.named_admin)}
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM pm_answer_stand_ins"))
    assert of_lead == {run}
    assert (run in of_stand_in) is on and (run in of_member) is not on
    assert mine == of_stand_in


@_DB_GATE
async def test_each_row_carries_whom_its_question_is_for(w) -> None:
    """Acceptance 4. ``open_question.for`` on each ``waiting_on`` row, at the
    edge as an agent reads it."""
    async with _session(w.p) as call:
        runs = await _plant(w, call)
        rows = {r["id"]: r for r in await _waiting_on(call, w.named_admin, P)}
    shaped = {rid: edge_tools.agent_run(row) for rid, row in rows.items()}
    assert shaped[runs["asked_p"]]["open_question"]["for"] == P
    for case in ("p_own", "p_created", "p_assigned"):
        assert shaped[runs[case]]["open_question"]["for"] is None, case


@_DB_GATE
async def test_waiting_on_in_mixed_case_matches(w) -> None:
    async with _session(w.p) as call:
        await _plant(w, call)
        lower = {r["id"] for r in await _waiting_on(call, w.named_admin, P)}
        upper = {r["id"] for r in await _waiting_on(
            call, w.named_admin, f"%20{P.upper()}%20")}
    assert lower and upper == lower


@_DB_GATE
async def test_a_hidden_task_never_leaks_through_waiting_on(w) -> None:
    """Acceptance 2 (R5). For me of the member lists the run on the hidden
    task. The admin cannot open that task, so ``waiting_on`` leaves it out.
    Each row it gives, the admin can open."""
    async with _session(w.p) as call:
        runs = await _plant(w, call)
        hidden = await _asked(call, w.agent, w, w.task_hidden, None)
        member_mine = {r["run_id"] for r in await _for_me(call, w.member)}
        listed = await _waiting_on(call, w.named_admin, MEMBER)
        opened = [
            (await call(w.named_admin, "GET", f"/projects/agent-runs/{r['id']}")).status_code
            for r in listed
        ]
        refused = await call(w.named_admin, "GET", f"/projects/agent-runs/{hidden}")
    ids = {r["id"] for r in listed}
    assert hidden in member_mine
    assert hidden not in ids
    assert ids == member_mine - {hidden}, (ids, member_mine, runs)
    assert opened and set(opened) == {200}
    assert refused.status_code == 404, refused.text


@_DB_GATE
async def test_without_waiting_on_the_list_is_unchanged(w) -> None:
    """Acceptance 3. With no ``waiting_on``, each caller reads only its own
    runs, as before."""
    async with _session(w.p) as call:
        runs = await _plant(w, call)
        admin = await _waiting_on(call, w.named_admin, None)
        watcher = await _waiting_on(call, w.watcher, None)
        member = await _waiting_on(call, w.agent, None)
    assert admin == []
    assert [r["id"] for r in watcher] == [runs["p_own"]]
    assert {r["member_email"] for r in member} == {MEMBER}
    assert runs["p_own"] not in {r["id"] for r in member}


@_DB_GATE
async def test_waiting_on_combines_with_the_other_filters(w) -> None:
    async with _session(w.p) as call:
        runs = await _plant(w, call)
        got = await call(w.named_admin, "GET",
                         f"/projects/agent-runs?waiting_on={P}&task_id={w.t.created}")
    assert got.status_code == 200, got.text
    assert [r["id"] for r in got.json()["rows"]] == [runs["p_created"]]


@_DB_GATE
async def test_with_for_me_off_waiting_on_answers_404(w, monkeypatch) -> None:
    """The gate. For me answers 404 with ``AGENT_QUESTIONS_ORGS`` off for the
    org, and ``waiting_on`` does too. The plain list stays."""
    monkeypatch.setattr(get_settings(), "agent_questions_orgs", "")
    async with _session(w.p) as call:
        off = await call(w.named_admin, "GET", f"/projects/agent-runs?waiting_on={P}")
        plain = await call(w.named_admin, "GET", "/projects/agent-runs")
    assert off.status_code == 404, off.text
    assert plain.status_code == 200, plain.text


@_DB_GATE
async def test_a_run_that_is_not_awaiting_never_waits(w, world) -> None:  # noqa: F811
    """M8. A run of P in ``in_progress`` keeps an open question in its rows.
    For me leaves it out, because only an ``awaiting`` run waits on a person.
    ``waiting_on`` reads the same text, so it leaves the run out too."""
    tid = b.task(world.p, world.org, P, world.proj, title="Working, not waiting")
    rid = b.run(world.p, world.org, tid, P, "in_progress")
    b.activity(world.p, world.org, rid, tid, "elicitation", "An old question?", email=P)
    async with _session(w.p) as call:
        mine = {r["run_id"] for r in await _for_me(call, w.watcher)}
        listed = {r["id"] for r in await _waiting_on(call, w.named_admin, P)}
    assert rid not in mine, mine
    assert rid not in listed, listed


@_DB_GATE
async def test_an_awaiting_run_with_no_open_question_never_waits(w, world) -> None:  # noqa: F811
    """M9. A run of P in ``awaiting`` with no open question waits on nobody.
    For me leaves it out, and ``waiting_on`` reads the same text."""
    tid = b.task(world.p, world.org, P, world.proj, title="Awaiting, no question")
    rid = b.run(world.p, world.org, tid, P, "awaiting")
    async with _session(w.p) as call:
        mine = {r["run_id"] for r in await _for_me(call, w.watcher)}
        listed = {r["id"] for r in await _waiting_on(call, w.named_admin, P)}
    assert rid not in mine, mine
    assert rid not in listed, listed
