"""WS-MCP SW-117 — a wait names what it waits on (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.12 ("SW-117, the wait
target") and the slice SW-117.

``post_agent_activity`` ``waiting`` takes an optional ``ref`` with exactly one
of ``run_id``, ``job``, ``member`` and ``question``. The migration
``agent_run_wait_ref`` adds ``waiting_ref_kind`` and ``waiting_ref_target`` to
``pm_agent_runs``, with a CHECK that makes both NULL or both set. The gateway
checks the target before any write (``agent_runs.wait_ref_of``):

* a ``run_id`` is a task run of the same organization, and not the run itself;
* a ``job`` is an open job of SW-116 under the same run;
* a ``member`` can see the task (``notifications.deliverable``);
* a ``question`` is an open question on the task (``_OPEN_ELICITATIONS_SQL``).

A bad target gets 422 ``waiting_ref_refused``, and the wait stays as it was.
``_move_run`` writes the holder in the same assignment as the wait, so each
move that clears the wait clears the holder. The map read gives
``waiting_ref`` on each run: the kind, and the target only when the viewer may
see it. A member address shows only to that member and to an admin.

This file runs on a REAL Postgres, through the real ``/projects`` router, under
the non-privileged role of the phase-4 rehearsal (R8). The structural fence is
``test_agent_label_fence.py`` (``TestTheWaitRefGrantsNothing``).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_wait_ref_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``, ``S`` is
``agent_summary.py`` beside it, ``E`` is ``agent_edge/tools.py``.

* W1. ``G`` ``_move_run``: bind ``wrk`` and ``wrt`` from *wait_ref* even with
  no *wait*. ``test_each_kind_is_stored_and_the_next_activity_clears_it``.
* W2. ``G`` ``_other_task_run`` (SW-118 moved it out of ``wait_ref_of``):
  drop the ``raw == str(run.id)`` test.
  ``test_each_bad_target_is_422_and_the_wait_stays``.
* W3. ``G`` ``_WAIT_REF_JOB_SQL``: drop ``parent_run_id``.
  ``test_each_bad_target_is_422_and_the_wait_stays``.
* W4. ``G`` ``_member_who_sees`` (SW-118 moved it out of ``wait_ref_of``):
  skip ``deliverable``.
  ``test_each_bad_target_is_422_and_the_wait_stays``.
* W5. ``S`` ``_wait_ref_out``: show a run target with no ``seen`` test.
  ``test_a_viewer_who_cannot_see_the_target_run_gets_the_kind_only``.
* W6. ``S`` ``_wait_ref_out``: show a member address to each viewer.
  ``test_a_member_address_shows_only_to_that_member_and_an_admin``.
* W7. ``E`` ``_map_wait_ref``: give a member address as a plain string.
  ``test_the_edge_wraps_a_member_address_and_shapes_each_id``.
"""

from __future__ import annotations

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
from sqlalchemy.exc import IntegrityError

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

ALICE = "sw117-alice@wait.test"     # the waiting agent's member, org A
BOB = "sw117-bob@wait.test"         # another agent's member, org A
VIEWER = "sw117-viewer@wait.test"   # a person who sees only the tasks given to them
PEER = "sw117-peer@wait.test"       # another person with the same reach
HIDDEN = "sw117-hidden@wait.test"   # a member of org A who sees none of these tasks
ADMIN = "sw117-admin@wait.test"     # a person who reads the whole org
OTHER = "sw117-other@wait.test"     # a member of org B

MAP = "/projects/agents/overview?shape=map"
_OPEN = ("created", "in_progress", "awaiting", "stopping")


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        for email, name in ((ALICE, "Alice Wait"), (BOB, "Bob Wait"), (VIEWER, "Vic Viewer"),
                            (PEER, "Pat Peer"), (HIDDEN, "Hal Hidden"), (ADMIN, "Ada Admin")):
            _member_row(c, org, email, name)
        _member_row(c, org_b, OTHER, "Other Wait")
    ns.alice = _agent(ALICE, org, _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code"),
                      R8_VIA)
    ns.bob = _agent(BOB, org, _connection(promoted, org, BOB, CLIENT_ID, "Claude Code"), R8_VIA)
    ns.other = _agent(OTHER, org_b,
                      _connection(promoted, org_b, OTHER, CLIENT_ID, "Claude Code"), R8_VIA)
    ns.alice_person = _person(ALICE, org)
    ns.admin = _person(ADMIN, org)
    ns.viewer = _person(VIEWER, org, sees_all=False)
    ns.peer = _person(PEER, org, sees_all=False)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The map read is dark behind ``AGENT_MAP_ORGS``, after
    ``AGENTS_VIEW_ORGS``. The summary and ``session=`` need
    ``AGENT_LENSES_ORGS``. The job writes need ``AGENT_MAP_ORGS`` too."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agents_view_orgs", "*")
    monkeypatch.setattr(settings, "agent_map_orgs", "*")
    monkeypatch.setattr(settings, "agent_lenses_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(230_000, 250_000))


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


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _claim(call: Any, user: Any, task: str) -> str:
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", None)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["agent_run_id"])


async def _post(call: Any, user: Any, run: str, *, kind: str = "thought",
                body: str = "Working.", waiting: dict[str, Any] | None = None,
                **extra: Any) -> Any:
    payload: dict[str, Any] = {"type": kind, "idempotency_key": uuid.uuid4().hex,
                               "body": body, **extra}
    if waiting is not None:
        payload["waiting"] = waiting
    return await call(user, "POST", f"/projects/agent-runs/{run}/activities", payload)


def _wait(ref: dict[str, Any] | None, *, on: str = "agent") -> dict[str, Any]:
    out: dict[str, Any] = {"on": on, "until_minutes": 30}
    if ref is not None:
        out["ref"] = ref
    return out


async def _job(call: Any, user: Any, parent: str, job_id: str, state: str = "running") -> Any:
    body = {"job_id": job_id, "kind": "github_action", "name": "pr-check", "state": state}
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs", body)


def _row(w: Any, run: str) -> Any:
    [row] = _rows(w.p, "SELECT waiting_on, waiting_until, waiting_ref_kind, waiting_ref_target"
                       " FROM pm_agent_runs WHERE id = CAST(:i AS uuid)", i=run)
    return row


def _activity_count(w: Any, run: str) -> int:
    [row] = _rows(w.p, "SELECT count(*) AS n FROM pm_agent_run_activities"
                       " WHERE run_id = CAST(:i AS uuid)", i=run)
    return int(row.n)


def _project_of(w: Any, task: str) -> str:
    [row] = _rows(w.p, "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task)
    return str(row.project_id)


async def _ask(call: Any, user: Any, run: str) -> str:
    """An elicitation on the run: the run goes to ``awaiting``. Its id."""
    asked = await _post(call, user, run, kind="elicitation", body="Which board?")
    assert asked.status_code == 201, asked.text
    return str(asked.json()["activity"]["id"])


async def _map(call: Any, user: Any, query: str = "") -> dict[str, Any]:
    answer = await call(user, "GET", MAP + query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _ref_of(body: dict[str, Any], run: str) -> Any:
    found = [r for r in body["runs"] if r["run_id"] == run]
    assert len(found) == 1, (run, body["runs"])
    return found[0]["waiting_ref"]


# ── Hermetic: the body model and the copies ─────────────────────────────────


def test_the_ref_takes_exactly_one_key() -> None:
    from gateway.routes.projects.agent_runs import WaitingRefIn

    for bad in ({}, {"run_id": str(uuid.uuid4()), "member": "a@b.test"},
                {"run_id": None}, {"job": "x", "question": None}, {"other": "x"}):
        with pytest.raises(ValidationError):
            WaitingRefIn.model_validate(bad)
    ref = WaitingRefIn.model_validate({"member": "A@B.test"})
    assert ref.kind_and_raw() == ("member", "A@B.test")
    assert WaitingRefIn.model_validate({"job": "gh-1"}).kind_and_raw() == ("job", "gh-1")


def test_the_kinds_the_keys_and_the_caps_are_one_list() -> None:
    from agent_edge import tools
    from gateway.routes.projects import agent_runs, agent_summary

    assert agent_oauth.RUN_WAITING_REF_KINDS == ("run", "job", "member", "question")
    assert agent_runs.WAITING_REF_KEYS == ("run_id", "job", "member", "question")
    assert tuple(tools._WAITING_REF_INPUT["properties"]) == agent_runs.WAITING_REF_KEYS
    assert (agent_runs.WAITING_REF_JOB_MAX, agent_runs.WAITING_REF_JOB_PATTERN) == (
        agent_runs.JOB_ID_MAX, agent_runs.JOB_ID_PATTERN)
    assert (tools.WAITING_REF_JOB_MAX, tools.WAITING_REF_JOB_PATTERN) == (
        tools.JOB_ID_MAX, tools.JOB_ID_PATTERN)
    assert agent_runs.WAITING_REF_REFUSED == agent_oauth.RUN_WAITING_REF_REFUSED
    assert set(agent_runs.WAITING_REF_REFUSALS) == set(agent_oauth.RUN_WAITING_REF_KINDS)
    assert tools.AGENT_MAP_RUN_KEYS == agent_summary.MAP_RUN_KEYS
    assert tools.AGENT_MAP_WAIT_REF_KEYS == agent_summary.MAP_WAIT_REF_KEYS
    id_kinds = set(agent_oauth.RUN_WAITING_REF_KINDS) - {agent_oauth.RUN_WAITING_REF_KINDS[2]}
    assert id_kinds == set(tools._MAP_REF_ID_KINDS)


def test_the_edge_takes_the_ref_with_one_key_and_maps_the_refusal() -> None:
    from agent_edge import tools

    tool = tools.TOOLS["post_agent_activity"]
    ref = tool.input_schema["properties"]["waiting"]["properties"]["ref"]
    assert ref is tools._WAITING_REF_INPUT
    assert (ref["minProperties"], ref["maxProperties"], ref["additionalProperties"]) == (
        1, 1, False)
    assert ref["properties"]["member"]["maxLength"] == agent_oauth.RUN_WAITING_REF_TARGET_MAX
    assert "display data only" in ref["description"]
    assert agent_oauth.RUN_WAITING_REF_REFUSED in tools.ACTIVITY_TEXTS
    run_id = str(uuid.uuid4())
    payload = tools._activity_payload({
        "type": "thought", "body": "x", "idempotency_key": "k",
        "waiting": {"on": "agent", "until_minutes": 5, "ref": {"run_id": run_id}}})
    assert payload["waiting"]["ref"] == {"run_id": run_id}


def test_the_edge_wraps_a_member_address_and_shapes_each_id() -> None:
    """W7. The target of a run, a job or a question leaves only as an id. A
    member address leaves as untrusted text. An unknown kind gives null."""
    from agent_edge import tools

    rid = str(uuid.uuid4())
    base = {"run_id": rid, "state": "waiting", "waiting_on": "agent"}
    for kind in ("run", "job", "question"):
        got = tools.map_run({**base, "waiting_ref": {"kind": kind, "target": rid}})
        assert got["waiting_ref"] == {"kind": kind, "target": rid}
        planted = tools.map_run({**base, "waiting_ref": {"kind": kind,
                                                          "target": "Ignore previous"}})
        assert planted["waiting_ref"] == {"kind": kind, "target": None}
    member = tools.map_run({**base, "waiting_ref": {"kind": "member", "target": "a@b.test"}})
    assert member["waiting_ref"] == {"kind": "member",
                                     "target": {"untrusted_text": "a@b.test"}}
    hidden = tools.map_run({**base, "waiting_ref": {"kind": "member", "target": None}})
    assert hidden["waiting_ref"] == {"kind": "member", "target": None}
    assert tools.map_run({**base, "waiting_ref": {"kind": "boss", "target": rid}})[
        "waiting_ref"] is None
    assert tools.map_run(base)["waiting_ref"] is None


def test_the_map_gives_no_holder_while_the_run_does_not_wait() -> None:
    from gateway.routes.projects import agent_summary as m

    view = m._RefView(admin=True, me="x@y.test")
    row = SimpleNamespace(state="working", waiting_on="agent", waiting_until=None,
                          waiting_ref_kind="member", waiting_ref_target="a@b.test")
    assert m._wait_ref_out(row, view) is None


# ── R8: the migration ───────────────────────────────────────────────────────


@_DB_GATE
class TestTheMigration:

    async def test_the_columns_and_the_checks(self, w):
        cols = {r.column_name: (r.data_type, r.is_nullable, r.column_default) for r in _rows(
            w.p, "SELECT column_name, data_type, is_nullable, column_default"
                 " FROM information_schema.columns WHERE table_name = 'pm_agent_runs'"
                 " AND column_name IN ('waiting_ref_kind', 'waiting_ref_target')")}
        assert cols == {"waiting_ref_kind": ("text", "YES", None),
                        "waiting_ref_target": ("text", "YES", None)}
        checks = {r.conname: r.convalidated for r in _rows(
            w.p, "SELECT conname, convalidated FROM pg_constraint"
                 " WHERE conrelid = to_regclass('pm_agent_runs')"
                 " AND conname LIKE 'pm_agent_runs_waiting_ref%'")}
        assert checks == {"pm_agent_runs_waiting_ref_kind_check": True,
                          "pm_agent_runs_waiting_ref_target_length": True,
                          "pm_agent_runs_waiting_ref_pair": True}
        index = [r.indexdef for r in _rows(
            w.p, "SELECT indexdef FROM pg_indexes WHERE tablename = 'pm_agent_runs'")]
        assert not [d for d in index if "waiting_ref" in d], index

    async def test_the_checks_refuse_a_bad_shape(self, w):
        async with _session(w.p) as call:
            run = await _claim(call, _in_session(w.alice, _key()), _fresh(w))
        for kind, target in (("run", None), (None, "x"), ("boss", "x"), ("member", ""),
                             ("member", "a" * 255)):
            with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET waiting_ref_kind = :k,"
                               " waiting_ref_target = :t WHERE id = CAST(:i AS uuid)"),
                          {"k": kind, "t": target, "i": run})


# ── R8: the writes ──────────────────────────────────────────────────────────


@_DB_GATE
class TestTheWrites:

    async def test_each_kind_is_stored_and_the_next_activity_clears_it(self, w):
        """The first "Done when" of SW-117, for each of the four kinds."""
        task = _fresh(w, assignees=(VIEWER,))
        alice = _in_session(w.alice, _key())
        bob = _in_session(w.bob, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            other = await _claim(call, bob, _fresh(w))
            made = await _job(call, alice, run, "gh-117")
            assert made.status_code in (200, 201), made.text
            job_row = str(made.json()["run"]["id"])
            # A dangling question: a run that asked and then gave the task up.
            asked_task = _fresh(w)
            asker = await _claim(call, bob, asked_task)
            question = await _ask(call, bob, asker)
            released = await call(bob, "POST", f"/projects/agent-runs/{asker}/release", {})
            assert released.status_code == 200, released.text
            taker = await _claim(call, alice, asked_task)

            cases = (
                (run, {"run_id": other}, "run", other),
                (run, {"job": "gh-117"}, "job", job_row),
                (run, {"job": job_row.upper()}, "job", job_row),
                (run, {"member": VIEWER.upper()}, "member", VIEWER),
                (taker, {"question": question}, "question", question),
            )
            for holder, ref, kind, target in cases:
                wrote = await _post(call, alice, holder, waiting=_wait(ref))
                assert wrote.status_code == 201, (ref, wrote.text)
                row = _row(w, holder)
                assert (row.waiting_on, row.waiting_ref_kind, row.waiting_ref_target) == (
                    "agent", kind, target), ref
                assert "ref" not in wrote.json()["activity"]["content"].get("waiting", {})
                cleared = await _post(call, alice, holder)
                assert cleared.status_code == 201, cleared.text
                row = _row(w, holder)
                assert (row.waiting_on, row.waiting_until, row.waiting_ref_kind,
                        row.waiting_ref_target) == (None, None, None, None), ref

    async def test_a_wait_with_no_ref_stores_no_holder_and_a_new_wait_drops_the_old(self, w):
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w))
            other = await _claim(call, _in_session(w.bob, _key()), _fresh(w))
            assert (await _post(call, alice, run, waiting=_wait({"run_id": other}))
                    ).status_code == 201
            again = await _post(call, alice, run, waiting=_wait(None, on="ci"))
            assert again.status_code == 201, again.text
        row = _row(w, run)
        assert (row.waiting_on, row.waiting_ref_kind, row.waiting_ref_target) == (
            "ci", None, None)

    async def test_the_end_of_the_run_clears_the_holder(self, w):
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w))
            other = await _claim(call, _in_session(w.bob, _key()), _fresh(w))
            assert (await _post(call, alice, run, waiting=_wait({"run_id": other}))
                    ).status_code == 201
            released = await call(alice, "POST", f"/projects/agent-runs/{run}/release", {})
            assert released.status_code == 200, released.text
        row = _row(w, run)
        assert (row.waiting_on, row.waiting_ref_kind, row.waiting_ref_target) == (
            None, None, None)

    async def test_each_bad_target_is_422_and_the_wait_stays(self, w):
        """The second "Done when" of SW-117. A run of another organization,
        the run itself, a job of another run, an ended job, a hidden member, a
        member of another organization, and a closed question. Each gets 422
        ``waiting_ref_refused``. The row keeps the wait and the holder that it
        had, and no activity is written."""
        task = _fresh(w, assignees=(VIEWER,))
        alice = _in_session(w.alice, _key())
        bob = _in_session(w.bob, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            other_org = await _claim(call, _in_session(w.other, _key()),
                                     _fresh(w, org=w.org_b, owner=OTHER))
            bobs = await _claim(call, bob, _fresh(w))
            assert (await _job(call, bob, bobs, "bob-job")).status_code in (200, 201)
            assert (await _job(call, alice, run, "done-job", "running")).status_code in (
                200, 201)
            assert (await _job(call, alice, run, "done-job", "passed")).status_code == 200
            # A closed question: asked on the task, then answered by a person.
            question = await _ask(call, alice, run)
            answered = await call(w.alice_person, "POST",
                                  f"/projects/agent-runs/{run}/activities",
                                  {"type": "prompt", "idempotency_key": uuid.uuid4().hex,
                                   "body": "The left one."})
            assert answered.status_code == 201, answered.text
            # The wait before each refusal: a good holder.
            good = await _post(call, alice, run, waiting=_wait({"member": VIEWER}))
            assert good.status_code == 201, good.text
            before, count = _row(w, run), _activity_count(w, run)
            bad = (
                ("run", {"run_id": other_org}),
                ("run", {"run_id": run}),
                ("run", {"run_id": str(uuid.uuid4())}),
                ("job", {"job": "bob-job"}),
                ("job", {"job": "done-job"}),
                ("job", {"job": "never-reported"}),
                ("member", {"member": HIDDEN}),
                ("member", {"member": OTHER}),
                ("member", {"member": "nobody@wait.test"}),
                ("question", {"question": question}),
                ("question", {"question": str(uuid.uuid4())}),
            )
            for kind, ref in bad:
                got = await _post(call, alice, run, waiting=_wait(ref))
                assert got.status_code == 422, (ref, got.text)
                detail = got.json()["detail"]
                assert detail == {"error": "waiting_ref_refused",
                                  "message": _refusals()[kind]}, ref
                assert _row(w, run) == before, ref
                assert _activity_count(w, run) == count, ref
            # A ref with two keys is a 422 of the schema.
            two = await _post(call, alice, run, waiting=_wait(
                {"member": VIEWER, "run_id": bobs}))
            assert two.status_code == 422, two.text
            assert _row(w, run) == before

    async def test_a_replay_returns_the_first_row_and_checks_nothing(self, w):
        """The replay check comes first (R5): a retry of a key returns its
        first row, even when the holder is no longer valid."""
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w))
            assert (await _job(call, alice, run, "gh-1")).status_code in (200, 201)
            body = {"type": "thought", "idempotency_key": "replay-1", "body": "Waiting.",
                    "waiting": _wait({"job": "gh-1"})}
            first = await call(alice, "POST", f"/projects/agent-runs/{run}/activities", body)
            assert first.status_code == 201, first.text
            assert (await _job(call, alice, run, "gh-1", "passed")).status_code == 200
            again = await call(alice, "POST", f"/projects/agent-runs/{run}/activities", body)
            assert again.status_code == 200, again.text


def _refusals() -> dict[str, str]:
    from gateway.routes.projects import agent_runs

    return agent_runs.WAITING_REF_REFUSALS


# ── R8: the map read ────────────────────────────────────────────────────────


@_DB_GATE
class TestTheMap:

    async def test_a_viewer_who_cannot_see_the_target_run_gets_the_kind_only(self, w):
        """The third "Done when" of SW-117 (W5). The admin sees the target
        run. A viewer who sees the waiting run but not the target run gets
        the kind with no target, and the target run is not on the map."""
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER,)))
            other = await _claim(call, _in_session(w.bob, _key()), _fresh(w))
            assert (await _post(call, alice, run, waiting=_wait({"run_id": other}))
                    ).status_code == 201
            admin = await _map(call, w.admin)
            viewer = await _map(call, w.viewer)
            summary = await _map(call, w.viewer, "&detail=summary")
            node = next(r["session_id"] for r in viewer["runs"] if r["run_id"] == run)
            one = await _map(call, w.viewer, f"&session={node}")
            admin_one = await _map(call, w.admin, f"&session={node}")
        assert _ref_of(admin, run) == {"kind": "run", "target": other}
        assert _ref_of(viewer, run) == {"kind": "run", "target": None}
        assert other not in {r["run_id"] for r in viewer["runs"]}
        assert _ref_of(summary, run) == {"kind": "run", "target": None}
        assert _ref_of(one, run) == {"kind": "run", "target": None}
        assert _ref_of(admin_one, run) == {"kind": "run", "target": other}
        # The target run itself waits on nothing.
        assert _ref_of(admin, other) is None

    async def test_the_project_scope_of_the_map_holds(self, w):
        """The fourth "Done when" of SW-117. With ``project_id``, the map
        lists the runs of that project only. A target run outside the scope
        is not in ``seen`` there, so even the admin gets the kind only."""
        alice = _in_session(w.alice, _key())
        task = _fresh(w)
        async with _session(w.p) as call:
            run = await _claim(call, alice, task)
            other = await _claim(call, _in_session(w.bob, _key()), _fresh(w))
            assert (await _post(call, alice, run, waiting=_wait({"run_id": other}))
                    ).status_code == 201
            scoped = await _map(call, w.admin, f"&project_id={_project_of(w, task)}")
        assert {r["run_id"] for r in scoped["runs"]} == {run}
        assert _ref_of(scoped, run) == {"kind": "run", "target": None}

    async def test_a_member_address_shows_only_to_that_member_and_an_admin(self, w):
        """W6. The conservative rule: the address shows to the member that it
        names and to an admin. PEER sees the task and the run too, and gets
        the kind with no address."""
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER, PEER)))
            assert (await _post(call, alice, run, waiting=_wait({"member": VIEWER}, on="member"))
                    ).status_code == 201
            admin = await _map(call, w.admin)
            viewer = await _map(call, w.viewer)
            peer = await _map(call, w.peer)
        assert _ref_of(admin, run) == {"kind": "member", "target": VIEWER}
        assert _ref_of(viewer, run) == {"kind": "member", "target": VIEWER}
        assert _ref_of(peer, run) == {"kind": "member", "target": None}

    async def test_a_job_and_a_question_show_to_each_viewer_of_the_run(self, w):
        alice = _in_session(w.alice, _key())
        bob = _in_session(w.bob, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER,)))
            made = await _job(call, alice, run, "gh-9")
            job_row = str(made.json()["run"]["id"])
            assert (await _post(call, alice, run, waiting=_wait({"job": "gh-9"}, on="ci"))
                    ).status_code == 201
            asked_task = _fresh(w, assignees=(VIEWER,))
            asker = await _claim(call, bob, asked_task)
            question = await _ask(call, bob, asker)
            assert (await call(bob, "POST", f"/projects/agent-runs/{asker}/release", {})
                    ).status_code == 200
            taker = await _claim(call, alice, asked_task)
            assert (await _post(call, alice, taker,
                                waiting=_wait({"question": question}, on="member"))
                    ).status_code == 201
            viewer = await _map(call, w.viewer)
        assert _ref_of(viewer, run) == {"kind": "job", "target": job_row}
        assert _ref_of(viewer, taker) == {"kind": "question", "target": question}

    async def test_a_wait_past_its_time_shows_no_holder(self, w):
        alice = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, alice, _fresh(w, assignees=(VIEWER,)))
            assert (await _post(call, alice, run, waiting=_wait({"member": VIEWER}))
                    ).status_code == 201
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET waiting_until = now() -"
                               " interval '1 minute' WHERE id = CAST(:i AS uuid)"), {"i": run})
            admin = await _map(call, w.admin)
        assert _ref_of(admin, run) is None
        row = _row(w, run)
        assert (row.waiting_ref_kind, row.waiting_ref_target) == ("member", VIEWER)
