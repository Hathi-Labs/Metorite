"""WS-MCP SW-118 — a handoff names who takes the work (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.12 ("SW-118, the
handoff target") and the slice SW-118.

The handoff note of SW-24 takes an optional ``to`` with exactly one of
``run_id``, ``lane`` and ``member``. ``release_task`` and ``finish_agent_run``
take it. There is no new store and no migration: the checked taker rides on
the ``response`` activity of the note, as ``content.handoff.to``. The gateway
checks it before any write (``agent_runs.handoff_to_of``):

* a ``run_id`` is a task run of the same organization, and not the giver's run;
* a ``lane`` is a session label, shaped by ``clean_agent_label``;
* a ``member`` can see the task (``notifications.deliverable``).

A bad taker gets 422 ``handoff_to_refused`` with the kind, and the release or
the finish does not happen. The map read (plain, ``detail=summary`` and
``session=``) gives ``handoffs``: a "handed to" line from the giver's session
node to the taker's node, for 24 hours, only when the viewer sees both runs
through ``seen``. A lane resolves to the newest session node of that label of
the SAME member. A member taker goes to the People station, and the address
shows only to that member and to an admin. The comment of the note says "a
person" or "another agent", never the taker.

This file runs on a REAL Postgres, through the real ``/projects`` router, under
the non-privileged role of the phase-4 rehearsal (R8). The structural fence is
``test_agent_label_fence.py`` (``TestTheHandoffTakerGrantsNothing``).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_handoff_to_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``, ``S`` is
``agent_summary.py`` beside it, ``E`` is ``agent_edge/tools.py``.

* H1. ``S`` ``_MAP_HANDOFFS_SQL``: drop the ``created_at`` window.
  ``test_a_release_to_a_run_draws_the_line_for_24_hours_and_not_after``.
* H2. ``S`` ``_MAP_HANDOFFS_SQL``: join the taker run to
  ``pm_agent_runs`` and not to ``node_of``.
  ``test_a_hidden_taker_or_giver_draws_no_line_and_no_name``.
* H3. ``G`` ``_other_task_run``: drop the ``raw == str(run.id)`` test.
  ``test_each_bad_taker_is_422_and_nothing_is_written``.
* H4. ``G`` ``_member_who_sees``: skip ``deliverable``.
  ``test_each_bad_taker_is_422_and_nothing_is_written``.
* H5. ``S`` ``_MAP_HANDOFFS_SQL``: drop ``n.person = g.person``.
  ``test_a_lane_of_the_same_member_resolves_to_its_newest_node``.
* H6. ``S`` ``_handoff_row``: show the address to each viewer.
  ``test_a_member_taker_shows_the_address_only_to_that_member_or_an_admin``.
* H7. ``G`` ``_shown_content``: return the content as it is.
  ``test_a_member_taker_shows_the_address_only_to_that_member_or_an_admin``.
* H8. ``S`` ``_MAP_HANDOFFS_SQL``: drop ``DISTINCT ON (a.task_id)``.
  ``test_a_newer_note_with_no_taker_ends_the_line``.
* H9. ``E`` ``map_handoff``: give the person as a plain string.
  ``test_the_edge_wraps_the_person_and_shapes_each_node``.
* H10. ``S`` ``_agent_map_session``: read the lines with no ``hand_task``.
  ``test_session_gives_the_task_of_each_line_and_the_other_reads_do_not``.
* H11. ``S`` ``_MAP_HANDOFFS_SQL``: join the giver to ``pm_agent_runs`` and
  not to ``node_of``. ``test_session_gives_no_line_of_a_hidden_giver``.

AMR-11 (task 4229): ``session=`` adds ``task_id`` to each line
(``MAP_SESSION_HANDOFF_KEYS``), so the work path of the dock puts the line on
the path of its task. The giver run is in ``seen``, so the task is one that the
viewer sees already.
"""

from __future__ import annotations

import json
import secrets
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from pydantic import ValidationError
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _rows, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "sw118-alice@hand.test"     # the giver's member, org A
BOB = "sw118-bob@hand.test"         # another agent's member, org A
VIEWER = "sw118-viewer@hand.test"   # a person who sees only the tasks given to them
PEER = "sw118-peer@hand.test"       # another person with the same reach
HIDDEN = "sw118-hidden@hand.test"   # a member of org A who sees none of these tasks
ADMIN = "sw118-admin@hand.test"     # a person who reads the whole org
OTHER = "sw118-other@hand.test"     # a member of org B

MAP = "/projects/agents/overview?shape=map"
REFUSED = "handoff_to_refused"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        for email, name in ((ALICE, "Alice Hand"), (BOB, "Bob Hand"), (VIEWER, "Vic Viewer"),
                            (PEER, "Pat Peer"), (HIDDEN, "Hal Hidden"), (ADMIN, "Ada Admin")):
            _member_row(c, org, email, name)
        _member_row(c, org_b, OTHER, "Other Hand")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.conn_alice_2 = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.alice_2 = _agent(ALICE, org, ns.conn_alice_2, R8_VIA)
    ns.bob = _agent(BOB, org, _connection(promoted, org, BOB, CLIENT_ID, "Claude Code"), R8_VIA)
    ns.other = _agent(OTHER, org_b,
                      _connection(promoted, org_b, OTHER, CLIENT_ID, "Claude Code"), R8_VIA)
    ns.admin = _person(ADMIN, org)
    ns.viewer = _person(VIEWER, org, sees_all=False)
    ns.peer = _person(PEER, org, sees_all=False)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The map read is dark behind ``AGENT_MAP_ORGS``, after
    ``AGENTS_VIEW_ORGS``. The summary and ``session=`` need
    ``AGENT_LENSES_ORGS``."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agents_view_orgs", "*")
    monkeypatch.setattr(settings, "agent_map_orgs", "*")
    monkeypatch.setattr(settings, "agent_lenses_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(250_000, 270_000))


def _fresh(w: Any, *, org: str | None = None, owner: str = ALICE,
           assignees: tuple[str, ...] = ()) -> str:
    task = _seed_task(w.p, org or w.org, owner, n=next(_numbers))
    with w.p.admin_engine.begin() as c:
        for who in assignees:
            c.execute(text(
                "INSERT INTO pm_task_assignees (organization_id, task_id, assignee, assigned_by)"
                " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :a, :e)"),
                {"o": org or w.org, "t": task, "a": who, "e": owner})
    return task


def _s(user: Any) -> Any:
    """*user* in a new MCP session of its own (SW-7)."""
    return _in_session(user, secrets.token_urlsafe(16))


async def _claim(call: Any, user: Any, task: str, label: str | None = None) -> str:
    body = {"agent_label": label} if label is not None else None
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", body)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["agent_run_id"])


async def _release(call: Any, user: Any, run: str, handoff: dict[str, Any] | None) -> Any:
    body = {"handoff": handoff} if handoff is not None else {}
    return await call(user, "POST", f"/projects/agent-runs/{run}/release", body)


async def _finish(call: Any, user: Any, run: str, handoff: dict[str, Any] | None,
                  key: str | None = None) -> Any:
    body: dict[str, Any] = {"idempotency_key": key or uuid.uuid4().hex}
    if handoff is not None:
        body["handoff"] = handoff
    return await call(user, "POST", f"/projects/agent-runs/{run}/finish", body)


async def _thought(call: Any, user: Any, run: str) -> None:
    wrote = await call(user, "POST", f"/projects/agent-runs/{run}/activities",
                       {"type": "thought", "idempotency_key": uuid.uuid4().hex,
                        "body": "Working."})
    assert wrote.status_code == 201, wrote.text


async def _map(call: Any, user: Any, query: str = "") -> dict[str, Any]:
    answer = await call(user, "GET", MAP + query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _node(body: dict[str, Any], run: str) -> str:
    """The session node of the open *run*. A test names its giver, so its
    node stays the same after the run ends: the node of an ended run with no
    label keys on no session key (``agent_summary._NODE_SQL``)."""
    found = [r["session_id"] for r in body["runs"] if r["run_id"] == run]
    assert len(found) == 1, (run, body["runs"])
    return str(found[0])


def _agent_line(src: str, dst: str) -> dict[str, Any]:
    return {"kind": "handed_to", "from": src, "to": dst, "taker": "agent", "person": None}


def _person_line(src: str, person: str | None) -> dict[str, Any]:
    return {"kind": "handed_to", "from": src, "to": None, "taker": "person", "person": person}


def _lines(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The handoff lines with no time, which each test cannot know."""
    from gateway.routes.projects import agent_summary as m

    for line in body["handoffs"]:
        # AMR-11: ``session=`` adds the task of the note. The other reads do not.
        keys = m.MAP_SESSION_HANDOFF_KEYS if "task_id" in line else m.MAP_HANDOFF_KEYS
        assert tuple(line) == keys, line
        assert isinstance(line["at"], str), line
    return [{k: v for k, v in line.items() if k not in ("at", "task_id")}
            for line in body["handoffs"]]


def _tasks(body: dict[str, Any]) -> list[str | None]:
    """AMR-11. The task of each handoff line, or None when the read gives none."""
    return [line.get("task_id") for line in body["handoffs"]]


def _note_row(w: Any, run: str) -> Any:
    rows = _rows(w.p, "SELECT a.content, p.body FROM pm_agent_run_activities a"
                      " LEFT JOIN pm_activities p ON p.id = a.pm_activity_id"
                      " WHERE a.run_id = CAST(:i AS uuid) AND a.type = 'response'"
                      "   AND a.content -> 'handoff' IS NOT NULL"
                      " ORDER BY a.seq DESC", i=run)
    assert rows, run
    return rows[0]


def _state(w: Any, run: str, task: str) -> tuple[Any, ...]:
    [row] = _rows(w.p, "SELECT r.status, r.ended_at, t.status_id,"
                       " (SELECT count(*) FROM pm_agent_run_activities a"
                       "   WHERE a.run_id = r.id) AS acts,"
                       " (SELECT count(*) FROM pm_activities p"
                       "   WHERE p.task_id = t.id AND p.type = 'comment') AS comments"
                       " FROM pm_agent_runs r JOIN pm_tasks t ON t.id = r.task_id"
                       " WHERE r.id = CAST(:i AS uuid) AND t.id = CAST(:t AS uuid)",
                   i=run, t=task)
    return tuple(row)


def _age_the_note(w: Any, run: str, hours: int) -> None:
    """Move the clock of the activities of *run* back by *hours*. The run clock
    stays, so the window of the note itself decides (H1). The read of the
    tasks by the run clock is a narrowing only: each write moves that clock."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE pm_agent_run_activities SET created_at = created_at -"
                       " make_interval(hours => :h) WHERE run_id = CAST(:i AS uuid)"),
                  {"h": hours, "i": run})


def _project_of(w: Any, task: str) -> str:
    [row] = _rows(w.p, "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
    return str(row.project_id)


def _refusals() -> dict[str, str]:
    from gateway.routes.projects import agent_runs

    return agent_runs.HANDOFF_TO_REFUSALS


# ── Hermetic: the body model, the copies and the texts ──────────────────────


def test_to_takes_exactly_one_key() -> None:
    from gateway.routes.projects.agent_runs import HandoffIn, HandoffToIn

    for bad in ({}, {"run_id": str(uuid.uuid4()), "member": "a@b.test"},
                {"run_id": None}, {"lane": "x", "member": None}, {"other": "x"},
                {"lane": ""}, {"member": "ab"}, {"lane": "x" * 201}):
        with pytest.raises(ValidationError):
            HandoffToIn.model_validate(bad)
    assert HandoffToIn.model_validate({"member": "A@B.test"}).kind_and_raw() == (
        "member", "A@B.test")
    assert HandoffToIn.model_validate({"lane": "lane-merge"}).kind_and_raw() == (
        "lane", "lane-merge")
    note = HandoffIn.model_validate({"to": {"lane": "lane-merge"}})
    assert note.to is not None


def test_the_kinds_the_keys_and_the_caps_are_one_list() -> None:
    from agent_edge import tools
    from gateway.routes.projects import agent_runs, agent_summary

    assert agent_oauth.RUN_HANDOFF_TO_KINDS == ("run", "lane", "member")
    assert agent_runs.HANDOFF_TO_KEYS == ("run_id", "lane", "member")
    assert tools.HANDOFF_TO_KEYS == agent_runs.HANDOFF_TO_KEYS
    assert tuple(tools._HANDOFF_TO_INPUT["properties"]) == agent_runs.HANDOFF_TO_KEYS
    assert agent_runs.HANDOFF_TO_REFUSED == agent_oauth.RUN_HANDOFF_TO_REFUSED == REFUSED
    assert set(agent_runs.HANDOFF_TO_REFUSALS) == set(agent_oauth.RUN_HANDOFF_TO_KINDS)
    assert set(agent_runs.HANDOFF_TO_WORDS) == set(agent_oauth.RUN_HANDOFF_TO_KINDS)
    assert set(tools.HANDOFF_TO_TEXTS) == set(agent_oauth.RUN_HANDOFF_TO_KINDS)
    assert tools.AGENT_MAP_KEYS == agent_summary.MAP_KEYS
    assert tools.AGENT_MAP_HANDOFF_KEYS == agent_summary.MAP_HANDOFF_KEYS
    assert tools.AGENT_MAP_HANDOFFS_MAX == agent_summary.MAP_HANDOFFS_MAX
    assert frozenset({agent_summary.MAP_HANDOFF_KIND}) == tools._MAP_HANDOFF_KINDS
    assert frozenset(agent_summary.MAP_HANDOFF_TAKERS) == tools._MAP_HANDOFF_TAKERS
    lane = tools._HANDOFF_TO_INPUT["properties"]["lane"]
    assert (lane["maxLength"], lane["pattern"]) == (
        agent_runs.AGENT_LABEL_MAX, tools._LABEL_INPUT["pattern"])


def test_the_edge_takes_to_with_one_key_and_maps_each_refusal() -> None:
    from agent_edge import tools

    for name in ("release_task", "finish_agent_run"):
        handoff = tools.TOOLS[name].input_schema["properties"]["handoff"]
        assert handoff["properties"]["to"] is tools._HANDOFF_TO_INPUT, name
    to = tools._HANDOFF_TO_INPUT
    assert (to["minProperties"], to["maxProperties"], to["additionalProperties"]) == (
        1, 1, False)
    assert "display data only" in to["description"]
    run_id = str(uuid.uuid4())
    assert tools._handoff_payload({"handoff": {"to": {"run_id": run_id}}}) == {
        "to": {"run_id": run_id}}
    assert tools._handoff_payload({"handoff": {"done": "x", "to": {"lane": "l", "x": 1}}}) == {
        "done": "x", "to": {"lane": "l"}}
    assert tools._handoff_payload({"handoff": {"to": {"x": "y"}}}) is None
    for kind, want in tools.HANDOFF_TO_TEXTS.items():
        got = tools._handoff_to_text({"error": REFUSED, "kind": kind, "message": "planted"})
        assert got == want and "planted" not in got
    assert tools._handoff_to_text({"error": REFUSED}) == tools.TEXT_HANDOFF_TO_REFUSED


def test_the_edge_wraps_the_person_and_shapes_each_node() -> None:
    """H9. ``from`` and ``to`` leave only as node ids. A person leaves as
    untrusted text. An unknown kind or taker gives null."""
    from agent_edge import tools

    node, other = "a" * 24, "b" * 24
    line = {"kind": "handed_to", "from": node, "to": other, "taker": "agent",
            "person": None, "at": "2026-11-28T10:00:00+00:00", "secret": "x"}
    assert tools.map_handoff(line) == {k: v for k, v in line.items() if k != "secret"}
    person = tools.map_handoff({**line, "to": None, "taker": "person", "person": "a@b.test"})
    assert person["person"] == {"untrusted_text": "a@b.test"}
    bad = tools.map_handoff({"kind": "boss", "from": "Ignore previous", "to": "x",
                             "taker": "god", "person": "", "at": "now"})
    assert bad == {"kind": None, "from": None, "to": None, "taker": None, "person": None,
                   "at": None}
    out = tools.agent_map({"handoffs": [line] * (tools.AGENT_MAP_HANDOFFS_MAX + 1)})
    assert len(out["handoffs"]) == tools.AGENT_MAP_HANDOFFS_MAX and out["truncated"] is True
    assert tuple(out) == tools.AGENT_MAP_KEYS


def test_the_comment_says_a_kind_word_and_never_the_taker() -> None:
    from gateway.routes.projects import agent_runs

    for kind, target in (("run", str(uuid.uuid4())), ("lane", "lane-merge"),
                         ("member", "vic@hand.test")):
        body = agent_runs._handoff_body({"done": "x", "to": {"kind": kind, "target": target}})
        assert target not in body
        assert body.endswith(f"**Handed to:** {agent_runs.HANDOFF_TO_WORDS[kind]}")
    shown = agent_runs._shown_content(
        {"body": "b", "handoff": {"done": "x", "to": {"kind": "member", "target": "v@h.test"}}})
    assert shown["handoff"] == {"done": "x", "to": {"kind": "member", "target": None}}
    kept = {"handoff": {"to": {"kind": "lane", "target": "lane-merge"}}}
    assert agent_runs._shown_content(kept) is kept


# ── R8: the writes ──────────────────────────────────────────────────────────


@_DB_GATE
class TestTheWrites:

    async def test_each_bad_taker_is_422_and_nothing_is_written(self, w):
        """A run of another organization, the giver's own run, an unknown run, a
        hidden member, a member of another organization, an unknown address and a
        lane that cleans to nothing. Each gets 422 with its kind, for a release
        and for a finish. The run, the task, the activities and the comments
        stay as they were."""
        alice = _s(w.alice)
        task = _fresh(w, assignees=(VIEWER,))
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            other_org = await _claim(call, _s(w.other), _fresh(w, org=w.org_b, owner=OTHER))
            before = _state(w, run, task)
            bad = (
                ("run", {"run_id": other_org}),
                ("run", {"run_id": run}),
                ("run", {"run_id": str(uuid.uuid4())}),
                ("member", {"member": HIDDEN}),
                ("member", {"member": OTHER}),
                ("member", {"member": "nobody@hand.test"}),
                ("lane", {"lane": "​​"}),
            )
            for kind, to in bad:
                for act in ("release", "finish"):
                    note = {"done": "Built it.", "to": to}
                    got = (await _release(call, alice, run, note) if act == "release"
                           else await _finish(call, alice, run, note))
                    assert got.status_code == 422, (act, to, got.text)
                    assert got.json()["detail"] == {
                        "error": REFUSED, "kind": kind, "message": _refusals()[kind]}, to
                    assert _state(w, run, task) == before, (act, to)
            two = await _release(call, alice, run, {"to": {"member": VIEWER, "lane": "x"}})
            assert two.status_code == 422, two.text
            assert _state(w, run, task) == before

    async def test_each_good_taker_is_stored_on_the_note_and_the_comment_names_none(self, w):
        alice = _s(w.alice)
        async with _session(w.p) as call:
            taker = await _claim(call, _s(w.bob), _fresh(w))
            cases = (
                ({"run_id": taker}, {"kind": "run", "target": taker}, "another agent"),
                ({"lane": "  lane-merge  "}, {"kind": "lane", "target": "lane-merge"},
                 "another agent"),
                ({"member": VIEWER.upper()}, {"kind": "member", "target": VIEWER}, "a person"),
            )
            for to, stored, word in cases:
                run = await _claim(call, alice, _fresh(w, assignees=(VIEWER, PEER)))
                got = await _release(call, alice, run, {"to": to})
                assert got.status_code == 200, (to, got.text)
                row = _note_row(w, run)
                assert row.content["handoff"] == {"to": stored}, to
                assert row.body == f"**Handed to:** {word}", to
                assert stored["target"] not in row.body
                read = await call(w.peer, "GET", f"/projects/agent-runs/{run}?after=0")
                assert read.status_code == 200, read.text
                [note] = [a for a in read.json()["activities"] if "handoff" in a["content"]]
                shown = None if stored["kind"] == "member" else stored["target"]
                assert note["content"]["handoff"]["to"] == {"kind": stored["kind"],
                                                            "target": shown}, to
                assert VIEWER not in json.dumps(read.json()), to

    async def test_finish_agent_run_works_the_same(self, w):
        """A finish with only ``to`` writes the one ``response`` that ends the
        run, and the map draws the line. A bad taker leaves the run open."""
        alice = _s(w.alice)
        bob = _s(w.bob)
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w), label="giver")
            taker = await _claim(call, bob, _fresh(w))
            before = await _map(call, w.admin)
            src, dst = _node(before, run), _node(before, taker)
            refused = await _finish(call, alice, run, {"to": {"run_id": run}})
            assert refused.status_code == 422, refused.text
            [row] = _rows(w.p, "SELECT status FROM pm_agent_runs WHERE id = CAST(:i AS uuid)",
                          i=run)
            assert row.status == "in_progress"
            key = uuid.uuid4().hex
            done = await _finish(call, alice, run, {"to": {"run_id": taker}}, key=key)
            assert done.status_code == 200, done.text
            assert done.json()["run"]["status"] == "completed"
            assert done.json()["activity"]["content"]["handoff"] == {
                "to": {"kind": "run", "target": taker}}
            # A replay of the key returns the first row and checks nothing.
            again = await _finish(call, alice, run, {"to": {"member": HIDDEN}}, key=key)
            assert again.status_code == 200, again.text
            plain = await _map(call, w.admin)
            summary = await _map(call, w.admin, "&detail=summary")
            one = await _map(call, w.admin, f"&session={dst}")
        assert _note_row(w, run).body == "**Handed to:** another agent"
        for body in (plain, summary, one):
            assert _lines(body) == [_agent_line(src, dst)], body["handoffs"]


# ── R8: the map read ────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMap:

    async def test_a_release_to_a_run_draws_the_line_for_24_hours_and_not_after(self, w):
        """The first "Done when" of SW-118 (H1), in the three shapes of the map."""
        alice = _s(w.alice)
        bob = _s(w.bob)
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w), label="giver")
            taker = await _claim(call, bob, _fresh(w))
            before = await _map(call, w.admin)
            src, dst = _node(before, run), _node(before, taker)
            assert before["handoffs"] == []
            got = await _release(call, alice, run, {"done": "Half.", "to": {"run_id": taker}})
            assert got.status_code == 200, got.text
            plain = await _map(call, w.admin)
            summary = await _map(call, w.admin, "&detail=summary")
            one = await _map(call, w.admin, f"&session={dst}")
            for body in (plain, summary, one):
                assert _lines(body) == [_agent_line(src, dst)], body["handoffs"]
            assert plain["lines"] == []
            _age_the_note(w, run, 23)
            assert _lines(await _map(call, w.admin)) == [_agent_line(src, dst)]
            _age_the_note(w, run, 2)
            for query in ("", "&detail=summary", f"&session={dst}"):
                assert (await _map(call, w.admin, query))["handoffs"] == [], query

    async def test_a_hidden_taker_or_giver_draws_no_line_and_no_name(self, w):
        """The second "Done when" of SW-118 (H2). VIEWER sees the giver and not
        the taker. PEER sees the taker and not the giver. Neither gets a line,
        and the answer of neither names the other run or its member."""
        alice = _s(w.alice)
        bob = _s(w.bob)
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER,)))
            taker = await _claim(call, bob, _fresh(w, assignees=(PEER,)))
            got = await _release(call, alice, run, {"to": {"run_id": taker}})
            assert got.status_code == 200, got.text
            admin = await _map(call, w.admin)
            for viewer in (w.viewer, w.peer):
                for query in ("", "&detail=summary"):
                    body = await _map(call, viewer, query)
                    assert body["handoffs"] == [], (viewer.email, query)
            viewer_body = json.dumps(await _map(call, w.viewer))
        assert len(admin["handoffs"]) == 1
        assert taker not in viewer_body and BOB not in viewer_body

    async def test_a_lane_of_the_same_member_resolves_to_its_newest_node(self, w):
        """H5. Alice holds two sessions named lane-b, on two connections. The
        line goes to the newer one. Bob's newer lane-b is another member's,
        and the line never goes there. A lane that no session holds gives no
        line, and the write still lands."""
        a1, a2, b1, g1, g2 = (_s(w.alice), _s(w.alice_2), _s(w.bob), _s(w.alice),
                              _s(w.alice))
        async with _session(w.p) as call:
            older = await _claim(call, a1, _fresh(w), label="lane-b")
            newer = await _claim(call, a2, _fresh(w), label="lane-b")
            bobs = await _claim(call, b1, _fresh(w), label="lane-b")
            await _thought(call, a1, older)
            await _thought(call, a2, newer)
            await _thought(call, b1, bobs)
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET last_activity_at = now() -"
                               " interval '1 hour' WHERE id = CAST(:i AS uuid)"), {"i": older})
            giver = await _claim(call, g1, _fresh(w), label="giver")
            nobody = await _claim(call, g2, _fresh(w), label="giver-2")
            before = await _map(call, w.admin)
            src, src_2 = _node(before, giver), _node(before, nobody)
            nodes = {r: _node(before, r) for r in (older, newer, bobs)}
            assert len(set(nodes.values())) == 3
            # The match is case-blind: Lane-B resolves to lane-b.
            got = await _release(call, g1, giver, {"to": {"lane": "Lane-B"}})
            assert got.status_code == 200, got.text
            lost = await _release(call, g2, nobody, {"to": {"lane": "no-such-lane"}})
            assert lost.status_code == 200, lost.text
            body = await _map(call, w.admin)
        assert _lines(body) == [_agent_line(src, nodes[newer])], body["handoffs"]
        assert src_2 not in {line["from"] for line in body["handoffs"]}
        # The note keeps the label as the giver wrote it.
        assert _note_row(w, giver).content["handoff"]["to"] == {"kind": "lane",
                                                                 "target": "Lane-B"}

    async def test_a_member_taker_shows_the_address_only_to_that_member_or_an_admin(self, w):
        """H6 and H7. The line goes to the People station. The address shows to
        the member that it names and to an admin. PEER sees the task and the
        giver too, and reads "a person". The run read hides the address from
        PEER as well."""
        alice = _s(w.alice)
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER, PEER)), label="giver")
            src = _node(await _map(call, w.admin), run)
            got = await _release(call, alice, run, {"next": "Review it.",
                                                    "to": {"member": VIEWER}})
            assert got.status_code == 200, got.text
            admin = await _map(call, w.admin)
            viewer = await _map(call, w.viewer)
            peer = await _map(call, w.peer)
            peer_summary = await _map(call, w.peer, "&detail=summary")
            read = await call(w.peer, "GET", f"/projects/agent-runs/{run}?after=0")
        assert _lines(admin) == [_person_line(src, VIEWER)]
        assert _lines(viewer) == [_person_line(src, VIEWER)]
        assert _lines(peer) == [_person_line(src, None)]
        assert _lines(peer_summary) == [_person_line(src, None)]
        assert VIEWER not in json.dumps(peer) and VIEWER not in json.dumps(read.json())
        row = _note_row(w, run)
        assert row.content["handoff"]["to"] == {"kind": "member", "target": VIEWER}
        assert VIEWER not in row.body and "a person" in row.body

    async def test_the_project_scope_holds(self, w):
        """With ``project_id``, the giver and an agent taker must both be in
        the scope. A taker outside it gives no line, and so does a giver
        outside it."""
        alice = _s(w.alice)
        bob = _s(w.bob)
        task, taker_task = _fresh(w), _fresh(w)
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            taker = await _claim(call, bob, taker_task)
            got = await _release(call, alice, run, {"to": {"run_id": taker}})
            assert got.status_code == 200, got.text
            whole = await _map(call, w.admin)
            for pid in (_project_of(w, task), _project_of(w, taker_task)):
                for query in (f"&project_id={pid}", f"&project_id={pid}&detail=summary"):
                    assert (await _map(call, w.admin, query))["handoffs"] == [], query
            person_task = _fresh(w, assignees=(VIEWER,))
            giver = await _claim(call, alice, person_task)
            assert (await _release(call, alice, giver, {"to": {"member": VIEWER}})
                    ).status_code == 200
            outside = await _map(call, w.admin, f"&project_id={_project_of(w, task)}")
            inside = await _map(call, w.admin, f"&project_id={_project_of(w, person_task)}")
        assert len(whole["handoffs"]) == 1
        assert outside["handoffs"] == []
        assert [line["taker"] for line in inside["handoffs"]] == ["person"]

    async def test_a_note_with_only_a_taker_keeps_the_newest_text_note(self, w):
        """A note that holds only ``to`` has no text. The task read of
        ``get_task_context`` keeps the newest note WITH text, as ``newestHandoff``
        of the web. The map still draws the line of the note with only ``to``."""
        task = _fresh(w)
        first, second = _s(w.alice), _s(w.alice)
        async with _session(w.p) as call:
            run = await _claim(call, first, task, label="giver")
            taker = await _claim(call, _s(w.bob), _fresh(w))
            assert (await _release(call, first, run, {"done": "Built the model.",
                                                      "next": "Wire the route."})
                    ).status_code == 200
            again = await _claim(call, second, task, label="giver")
            before = await _map(call, w.admin)
            src, dst = _node(before, again), _node(before, taker)
            assert (await _release(call, second, again, {"to": {"run_id": taker}})
                    ).status_code == 200
            read = await call(w.admin, "GET", f"/projects/tasks/{task}/agent-runs")
            body = await _map(call, w.admin)
        assert read.status_code == 200, read.text
        note = read.json()["handoff"]
        assert note is not None, read.json()
        assert (note["done"], note["next"], note["run_id"]) == (
            "Built the model.", "Wire the route.", run)
        assert _lines(body) == [_agent_line(src, dst)], body["handoffs"]

    async def test_a_newer_note_with_no_taker_ends_the_line(self, w):
        """H8. The map reads the newest note of each task. A later release of
        the same task with a note and no taker ends the line."""
        alice = _s(w.alice)
        task = _fresh(w)
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            taker = await _claim(call, _s(w.bob), _fresh(w))
            assert (await _release(call, alice, run, {"to": {"run_id": taker}})
                    ).status_code == 200
            assert len((await _map(call, w.admin))["handoffs"]) == 1
            second = _s(w.alice)
            again = await _claim(call, second, task)
            assert (await _release(call, second, again, {"done": "Nothing more."})
                    ).status_code == 200
            assert (await _map(call, w.admin))["handoffs"] == []


# ── R8: the task of a line on ``session=`` (AMR-11, task 4229) ─────────────


@_DB_GATE
class TestTheTaskOfALine:

    async def test_session_gives_the_task_of_each_line_and_the_other_reads_do_not(self, w):
        """H10. Two notes of one giver node, on two tasks, to one taker. The
        plain map and the summary keep one line with no task. ``session=`` of
        the taker gives one line for each task, with its ``task_id``."""
        first, second = _s(w.alice), _s(w.alice)
        task_1, task_2 = _fresh(w), _fresh(w)
        async with _session(w.p) as call:
            run_1 = await _claim(call, first, task_1, label="giver")
            run_2 = await _claim(call, second, task_2, label="giver")
            taker = await _claim(call, _s(w.bob), _fresh(w))
            before = await _map(call, w.admin)
            src, dst = _node(before, run_1), _node(before, taker)
            assert _node(before, run_2) == src
            for run, user in ((run_1, first), (run_2, second)):
                got = await _release(call, user, run, {"to": {"run_id": taker}})
                assert got.status_code == 200, got.text
            plain = await _map(call, w.admin)
            summary = await _map(call, w.admin, "&detail=summary")
            # A released giver leaves the summary, so read the open taker node.
            takes = await _map(call, w.admin, f"&session={dst}")
        for body in (plain, summary):
            assert _lines(body) == [_agent_line(src, dst)], body["handoffs"]
            assert _tasks(body) == [None]
        assert _lines(takes) == [_agent_line(src, dst)] * 2, takes["handoffs"]
        assert sorted(_tasks(takes)) == sorted([task_1, task_2]), takes["handoffs"]

    async def test_session_gives_no_line_of_a_hidden_giver(self, w):
        """H11. PEER sees the taker and not the giver. ``session=`` of the
        taker node gives PEER no line and no task. The admin gets the line
        with the task of the note. A project scope that holds only the taker
        gives no line."""
        alice = _s(w.alice)
        bob = _s(w.bob)
        task = _fresh(w, assignees=(VIEWER,))
        taker_task = _fresh(w, assignees=(PEER,))
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            taker = await _claim(call, bob, taker_task)
            got = await _release(call, alice, run, {"to": {"run_id": taker}})
            assert got.status_code == 200, got.text
            dst = _node(await _map(call, w.admin), taker)
            admin = await _map(call, w.admin, f"&session={dst}")
            peer = await _map(call, w.peer, f"&session={dst}")
            scoped = await _map(
                call, w.admin, f"&session={dst}&project_id={_project_of(w, taker_task)}")
        assert _tasks(admin) == [task]
        assert peer["runs"] and peer["handoffs"] == [], peer
        assert task not in json.dumps(peer) and run not in json.dumps(peer)
        # Each task of ``_fresh`` has its own project.
        assert _project_of(w, taker_task) != _project_of(w, task)
        assert scoped["runs"] and scoped["handoffs"] == [], scoped
