"""WS-MCP SW-39 and SW-114 — child runs: one sub-agent under an open run (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.11.9, §3.12.7 rule 11
and the slices SW-39 and SW-114.

Migration ``agent_run_child`` adds ``kind`` (``run`` or ``child``) and
``parent_run_id`` to ``pm_agent_runs``, with ``ON DELETE CASCADE``. A child
has no task and no app, so every read of task runs and of app runs leaves it
out. The lease index ``pm_agent_runs_one_open_per_task`` leaves it out too.
``POST /projects/agent-runs/{run_id}/children`` is the one writer, and
``GET /projects/agent-runs/{run_id}/children`` is the one read.

SW-114 adds the rest of the writer, for the edge tool ``report_subagent``:
``agent_id`` is the key of a child (``agent_runs.child_key``), so a replayed
start writes nothing. ``event: stop`` ends the open child, and a stop of an
unknown or ended child changes nothing. A run holds at most 20 open
children, and the 21st start is 429. An own run of another connection is 403.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8). The structural
fence is ``test_agent_label_fence.py`` (``TestTheChildGrantsNothing``) and
the subject fence of ``test_app_requests_r8.py``.

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_child_runs_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``, ``M`` is
the migration.

* C1. ``M``: build the lease index without ``kind <> 'child'``.
  ``test_the_columns_the_checks_and_the_indexes``.
* C2. ``G`` ``_parent_for_child``: skip the visibility read of the task.
  ``test_a_parent_on_a_task_that_the_caller_no_longer_sees_is_refused``.
* C3. ``G`` ``_parent_for_child``: skip the status test.
  ``test_a_closed_parent_is_refused``.
* C4. ``G`` ``_parent_for_child``: skip the connection test.
  ``test_a_run_of_another_member_or_connection_is_refused``. The member test
  beside it is a second wall: a connection is of one member, so no test
  reaches it alone.
* C5. ``G`` ``_move_run``: drop the call of ``_end_children``.
  ``test_a_parent_that_ends_ends_its_open_children``.
* C6. ``G`` ``_take_over``: drop the call of ``_end_children``.
  ``test_a_takeover_ends_the_children_of_the_old_run``.
* C7. ``G`` ``_INSERT_CHILD_SQL``: write the parent's task_id.
  ``test_a_child_starts_under_an_open_parent_that_holds_the_task`` and the
  subject CHECK.
* C8. ``G`` ``list_child_runs``: skip ``_load_visible_run``.
  ``test_a_viewer_who_cannot_see_the_parent_sees_no_child``.
* C9. ``G`` ``start_child_run``: skip the person check.
  ``test_a_person_body_is_refused``.
* C10. ``G`` ``start_child_run``: skip the read of ``_CHILD_BY_KEY_SQL``.
  ``test_a_replayed_start_writes_nothing`` (the insert finds the key and
  answers 409).
* C11. ``G`` ``start_child_run``: skip the cap.
  ``test_the_21st_open_child_is_429_and_a_stop_frees_a_slot``.
* C12. ``G`` ``_STOP_CHILD_SQL``: drop ``idempotency_key = :key``.
  ``test_a_stop_ends_one_child_and_a_second_stop_is_quiet``.
* C13. ``G`` ``_parent_for_child``: give 404 for another connection.
  ``test_a_run_of_another_member_or_connection_is_refused``.
* C14. ``G`` ``start_child_run``: drop the ``_child_writes_on`` check.
  ``TestTheDarkRoute`` (each test).
* C15. ``G`` ``start_child_run``: move the flag check after the parent lock.
  ``test_the_flag_off_takes_no_lock``.
* C16. ``G`` ``_parent_for_child``: drop the execute of ``_LOCK_TASK_RUN_SQL``.
  ``TestTheRaces``: ``test_21_starts_at_once_give_20_children_and_one_429``,
  ``test_40_starts_at_once_give_20_children_and_20_429`` and
  ``test_30_replays_at_once_write_one_child``.
* C17. ``G`` ``_parent_for_child``: drop the member test before the 403.
  ``test_a_run_of_another_member_or_connection_is_refused`` (Bob gets 403).
* C18. ``G`` ``_STOP_CHILD_SQL``: drop ``kind = 'child'``.
  ``test_the_stop_names_the_child_subject``. The subject fence of
  ``test_app_requests_r8.py`` does not see it: it reads only a statement
  with ``FROM`` or ``JOIN pm_agent_runs``, and an UPDATE has neither.
* C19. ``acb_auth.agent_oauth.MCP_ROUTES``: add the GET of the children.
  ``test_mcp_edge_coverage.py``
  ``test_sw114_report_subagent_is_the_one_write_of_the_children_route``.

SW-114c adds the path word ``session`` in place of a run id. The route then
takes the newest open task run of the caller's member, connection AND MCP
session key (``agent_runs._SESSION_RUN_SQL``), and else the one 404.
``TestTheSessionRun`` pins each refusal of the condition of metorite-78.

* S1. ``G`` ``_SESSION_RUN_SQL``: drop ``session_key = CAST(:sk AS text)``.
  ``test_two_sessions_of_one_connection_each_get_their_own_run`` and
  ``test_the_newest_open_run_of_that_session_gets_the_child``.
* S2. ``G`` ``_SESSION_RUN_SQL``: drop ``connection_id = CAST(:cid AS uuid)``.
  ``test_a_newer_run_outside_the_session_never_hides_its_own_run``. The
  lock re-check of :func:`_parent_for_child` is a second wall, so
  ``test_the_same_key_on_another_connection_is_the_one_404`` stays 404.
* S3. ``G`` ``_SESSION_RUN_SQL``: drop ``member_email = :me``. No test
  fails alone: a connection is of one member, so the connection test
  covers it, and the member test of :func:`_parent_for_child` is a third
  wall. ``test_another_member_with_the_same_key_is_the_one_404`` pins it.
* S4. ``G`` ``_SESSION_RUN_SQL``: drop ``status = ANY(:open)``.
  ``test_a_newer_run_outside_the_session_never_hides_its_own_run``. The
  open test of :func:`_check_open_parent` is a second wall.
* S5. ``G`` ``_child_target``: take a missing key as a key. No test fails:
  the pick binds NULL, and ``session_key = NULL`` matches no row. That is
  the second wall, and ``test_no_session_key_is_the_one_404_and_writes_nothing``
  pins the answer.
* S6. ``G`` ``_SESSION_RUN_SQL``: ``ORDER BY r.created_at ASC``.
  ``test_the_newest_open_run_of_that_session_gets_the_child``.
* S7. ``G`` ``_SESSION_RUN_SQL``: match ``session_key IS NULL OR`` the key.
  ``test_a_newer_run_outside_the_session_never_hides_its_own_run``. The
  lock re-check of the key is a second wall, so
  ``test_a_run_with_no_session_key_is_never_picked`` stays 404.
* S8. ``G`` ``_parent_for_child``: drop the SW-114c re-check of the key and
  the connection. No R8 test fails alone: the pick is the first wall.
  ``test_the_lock_re_checks_the_key_and_the_connection`` (hermetic) holds it.

The review of SW-114c (P2-1, P2-2, P1-1, P1-2) adds the open child of one
session: ``agent_runs._SESSION_CHILD_SQL`` finds it under ANY open run of
the session, and ``_SESSION_LOCK_SQL`` puts the child writes of one session
in turn. The session of a write by run id is the key of the named run
(``_child_session``), because the box hook sends no key. A stop ends the
child under its own run first. ``TestTheSessionTwins`` and one race of
``TestTheRaces`` pin them.

* S9. ``G`` ``_stop_child``: skip the read of ``_open_session_child``.
  ``test_a_stop_by_the_word_after_a_newer_run_ends_the_child_under_the_first``.
* S10. ``G`` ``_SESSION_CHILD_SQL``: drop ``c.status = ANY(:open)``.
  ``test_an_ended_child_under_another_run_is_no_twin``.
* S11. ``G`` ``_SESSION_CHILD_SQL``: drop ``r.session_key = CAST(:sk AS text)``.
  ``test_no_twin_across_two_sessions_or_two_connections``.
* S12. ``G`` ``_SESSION_CHILD_SQL``: drop ``r.connection_id = CAST(:cid AS uuid)``.
  ``test_no_twin_across_two_sessions_or_two_connections``.
* S13. ``G`` ``start_child_run``: skip the read of the twin for a run id.
  ``test_a_start_by_the_word_then_by_the_id_of_another_run_gives_one_child``.
* S14. ``G`` ``start_child_run``: skip the read of the twin for the word.
  ``test_a_start_by_the_id_then_by_the_word_gives_one_child``.
* S15. ``G`` ``_child_session``: take the key of a run id from the caller
  and not from the named run (review P1-1). The box hook has no key, so
  ``test_a_start_by_the_word_then_by_the_id_of_another_run_gives_one_child``,
  ``test_a_stop_by_id_ends_the_twin_of_the_named_runs_session`` and the race
  of the two hooks fail. ``test_the_session_of_a_write_and_its_lock``
  (hermetic) holds it too.
* S16. ``G`` ``_child_session``: take no lock.
  ``test_the_two_hooks_at_once_under_two_runs_write_one_child``. The slow
  clock of ``TestTheRaces`` makes both starts read before either writes.
* S17. ``G`` ``_child_session``: lock for a run with no key.
  ``test_the_session_of_a_write_and_its_lock`` (hermetic).
* S18. ``G`` ``_SESSION_CHILD_SQL``: drop the match of ``c.idempotency_key``.
  ``test_a_stop_by_the_word_of_an_unknown_agent_writes_nothing``.
* S19. ``G`` ``_stop_child``: end the session twin before the child under
  its own run (review P1-2). ``test_two_duplicates_each_stop_ends_its_own_child``.
* S20. ``G`` ``start_child_run``: answer the twin of the word with no lock
  and no check of its parent.
  ``test_a_word_start_of_a_twin_on_a_task_out_of_sight_is_the_404``.
* S21. ``G`` ``_parent_session``: keep a key that the locked parent no
  longer carries. No R8 test fails alone: an end clears the key and ends
  the children, so the twin read finds nothing. The hermetic
  ``test_the_session_of_a_write_and_its_lock`` holds it.
"""

from __future__ import annotations

import secrets
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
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

ALICE = "sw39-alice@child.test"     # the parent's member, org A
BOB = "sw39-bob@child.test"         # another member of org A
LANE = "sw39-lane@child.test"       # a member of org A who sees only a granted task
OTHER = "sw39-other@child.test"     # a member of org B

_REFUSED = "No open run of yours holds a task with that id."
_OTHER_CONNECTION = "That run belongs to another connection of yours."
_CAP = "This run already has 20 open sub-agents. Stop one before you start another."
_OPEN = ("created", "in_progress", "awaiting", "stopping")


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Child")
        _member_row(c, org, BOB, "Bob Child")
        _member_row(c, org, LANE, "Lane Child")
        _member_row(c, org_b, OTHER, "Other Child")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.conn_alice_2 = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.alice_2 = _agent(ALICE, org, ns.conn_alice_2, R8_VIA)
    ns.alice_person = _person(ALICE, org)
    ns.conn_bob = _connection(promoted, org, BOB, CLIENT_ID, "Claude Code")
    ns.bob = _agent(BOB, org, ns.conn_bob, R8_VIA)
    ns.lane_person = _person(LANE, org, sees_all=False)
    ns.conn_other = _connection(promoted, org_b, OTHER, CLIENT_ID, "Claude Code")
    ns.other = _agent(OTHER, org_b, ns.conn_other, R8_VIA)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """SW-114: the child writes are dark behind ``AGENT_MAP_ORGS``, so each
    test runs with the flag on for every org. ``TestTheDarkRoute`` turns it
    off or on for one org."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_map_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(140_000, 160_000))


def _fresh(w: Any, org: str | None = None, owner: str = ALICE,
           grant: str | None = None) -> str:
    return _seed_task(w.p, org or w.org, owner, n=next(_numbers), grant=grant)


def _key() -> str:
    """A session key in the shape of SW-7: 22 base64url characters."""
    return secrets.token_urlsafe(16)


async def _claim(call: Any, user: Any, task: str) -> str:
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", None)
    assert answer.status_code == 200, answer.text
    run_id = answer.json()["agent_run_id"]
    assert run_id, answer.text
    return str(run_id)


_agent_ids = iter(range(1, 1_000_000))


async def _child(call: Any, user: Any, parent: str, label: str = "implementer",
                 **extra: Any) -> Any:
    """One start, with a new ``agent_id`` unless *extra* names one."""
    body = {"agent_id": f"sub-{next(_agent_ids)}", "agent_label": label, **extra}
    return await call(user, "POST", f"/projects/agent-runs/{parent}/children", body)


async def _stop(call: Any, user: Any, parent: str, agent_id: str) -> Any:
    return await call(user, "POST", f"/projects/agent-runs/{parent}/children",
                      {"agent_id": agent_id, "event": "stop"})


def _child_rows(w: Any, parent: str) -> list[Any]:
    return _rows(w.p, "SELECT id, organization_id, task_id, app, kind, parent_run_id,"
                      " member_email, connection_id, client_via, status, session_key,"
                      " idempotency_key, agent_label, agent_model, ended_at"
                      " FROM pm_agent_runs WHERE parent_run_id = CAST(:parent AS uuid)"
                      " ORDER BY created_at", parent=parent)


def _status(w: Any, run_id: str) -> str:
    [row] = _rows(w.p, "SELECT status FROM pm_agent_runs WHERE id = CAST(:i AS uuid)",
                  i=run_id)
    return str(row.status)


def _open_task_runs(w: Any, task: str) -> list[str]:
    return [str(r.id) for r in _rows(
        w.p, "SELECT id FROM pm_agent_runs WHERE task_id = CAST(:t AS uuid)"
             " AND status = ANY(:open)", t=task, open=list(_OPEN))]


def _age(w: Any, run_id: str, seconds: int) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET last_activity_at = now() - make_interval(secs => :s),"
            " last_agent_activity_at = now() - make_interval(secs => :s)"
            " WHERE id = CAST(:i AS uuid)"), {"s": seconds, "i": run_id})


def _admin_child(w: Any, parent: str, status: str = "in_progress") -> str:
    """A child row as the RLS-bypassing admin, for a state that the route
    cannot make: an open child under a parent that has ended."""
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, kind, parent_run_id, member_email,"
            " client_via, status, started_by, agent_label)"
            " SELECT organization_id, 'child', id, member_email, client_via, :s,"
            "        client_via, 'stray' FROM pm_agent_runs WHERE id = CAST(:p AS uuid)"
            " RETURNING id"), {"s": status, "p": parent}).scalar())


@_DB_GATE
class TestTheMigration:

    async def test_the_columns_the_checks_and_the_indexes(self, w):
        cols = {r.column_name: (r.data_type, r.is_nullable, r.column_default) for r in _rows(
            w.p, "SELECT column_name, data_type, is_nullable, column_default"
                 " FROM information_schema.columns WHERE table_name = 'pm_agent_runs'"
                 " AND column_name IN ('kind', 'parent_run_id')")}
        assert cols == {"kind": ("text", "NO", "'run'::text"),
                        "parent_run_id": ("uuid", "YES", None)}
        checks = {r.conname: (r.convalidated, r.definition) for r in _rows(
            w.p, "SELECT conname, convalidated, pg_get_constraintdef(oid) AS definition"
                 " FROM pg_constraint WHERE conrelid = to_regclass('pm_agent_runs')"
                 " AND conname IN ('pm_agent_runs_kind_check', 'pm_agent_runs_child_parent',"
                 " 'pm_agent_runs_parent_fk', 'pm_agent_runs_one_subject')")}
        assert set(checks) == {"pm_agent_runs_kind_check", "pm_agent_runs_child_parent",
                               "pm_agent_runs_parent_fk", "pm_agent_runs_one_subject"}
        assert all(valid for valid, _ in checks.values()), checks
        assert "ON DELETE CASCADE" in checks["pm_agent_runs_parent_fk"][1]
        assert "child" in checks["pm_agent_runs_one_subject"][1]
        index = {r.indexname: r.indexdef for r in _rows(
            w.p, "SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'pm_agent_runs'")}
        lease = index["pm_agent_runs_one_open_per_task"]
        assert "UNIQUE" in lease and "(organization_id, task_id)" in lease, lease
        assert "kind <> 'child'::text" in lease, lease
        for status in _OPEN:
            assert f"'{status}'" in lease, (status, lease)
        assert "pm_agent_runs_one_open_per_task_sw39" not in index
        assert "(parent_run_id)" in index["pm_agent_runs_parent"]
        assert "parent_run_id IS NOT NULL" in index["pm_agent_runs_parent"]

    async def test_the_checks_refuse_a_bad_shape(self, w):
        """A child with a task, a child with no parent, a run with a parent,
        and an unknown kind each fail at the database."""
        async with _session(w.p) as call:
            parent = await _claim(call, _in_session(w.alice, _key()), _fresh(w))
        [row] = _rows(w.p, "SELECT task_id, member_email, client_via FROM pm_agent_runs"
                           " WHERE id = CAST(:i AS uuid)", i=parent)
        bad = (
            ("child", parent, row.task_id),   # a child with a task
            ("child", None, None),            # a child with no parent
            ("run", parent, row.task_id),     # a run with a parent
            ("agent", None, row.task_id),     # an unknown kind
        )
        for kind, parent_id, task_id in bad:
            with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO pm_agent_runs (organization_id, task_id, kind, parent_run_id,"
                    " member_email, client_via, status, started_by) VALUES (CAST(:o AS uuid),"
                    " CAST(:t AS uuid), :k, CAST(:p AS uuid), :m, :v, 'in_progress', :v)"),
                    {"o": w.org, "t": task_id, "k": kind, "p": parent_id,
                     "m": row.member_email, "v": row.client_via})


@_DB_GATE
class TestTheChildRunOnARealDatabase:

    async def test_a_child_starts_under_an_open_parent_that_holds_the_task(self, w):
        """The first "Done when" of SW-39. The child keeps the name of its
        agent type and its model. It has no task, no app, no session key and
        no key of its own, and the parent stays the one open run of the task."""
        task = _fresh(w)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            made = await _child(call, session, parent, "verifier", agent_id="sub-a1",
                                model="claude-sonnet-5.5", host="box-1", host_kind="server")
        assert made.status_code == 201, made.text
        assert (made.json()["created"], made.json()["ended"]) == (True, False)
        run = made.json()["run"]
        assert (run["kind"], run["parent_run_id"], run["status"]) == (
            "child", parent, "in_progress")
        assert (run["agent_label"], run["agent_model"], run["agent_host"],
                run["agent_host_kind"]) == ("verifier", "claude-sonnet-5.5", "box-1", "server")
        assert run["started_at"] and run["ended_at"] is None
        [row] = _child_rows(w, parent)
        assert str(row.id) == run["id"]
        assert (row.task_id, row.app, row.session_key) == (None, None, None)
        assert row.idempotency_key == f"child:{parent}:sub-a1"
        assert (str(row.organization_id), row.member_email, str(row.connection_id)) == (
            w.org, ALICE, w.conn_alice)
        assert row.client_via == R8_VIA
        assert _open_task_runs(w, task) == [parent]
        assert _status(w, parent) == "in_progress"

    async def test_a_second_normal_run_still_gets_the_lease_refusal(self, w):
        """The second "Done when". A child takes no lease, so the parent still
        holds the task: another member and another session of Alice meet
        ``task_held``, by a claim and by a start."""
        task = _fresh(w)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            assert (await _child(call, session, parent)).status_code == 201
            assert (await _child(call, session, parent, "reviewer")).status_code == 201
            bob = await call(_in_session(w.bob, _key()), "POST",
                             f"/projects/tasks/{task}/claim", None)
            bob_start = await call(_in_session(w.bob, _key()), "POST",
                                   f"/projects/tasks/{task}/agent-runs",
                                   {"idempotency_key": _key()})
            sibling = await call(_in_session(w.alice, _key()), "POST",
                                 f"/projects/tasks/{task}/claim", None)
        for answer in (bob, bob_start, sibling):
            assert answer.status_code == 409, answer.text
            assert answer.json()["detail"]["error"] == "task_held", answer.text
        assert sibling.json()["detail"]["run_id"] == parent
        assert _open_task_runs(w, task) == [parent]
        assert len(_child_rows(w, parent)) == 2

    async def test_a_parent_of_another_organization_reads_as_an_unknown_one(self, w):
        """The third "Done when". RLS hides the run of org B, so it reads as
        unknown: the same 404 and the same text, so no oracle."""
        async with _session(w.p) as call:
            theirs = await _claim(call, _in_session(w.other, _key()),
                                  _fresh(w, w.org_b, OTHER))
            session = _in_session(w.alice, _key())
            answers = [await _child(call, session, theirs),
                       await _child(call, session, str(uuid.uuid4())),
                       await _child(call, session, "not-a-run")]
        for answer in answers:
            assert answer.status_code == 404, answer.text
            assert answer.json() == {"detail": _REFUSED}
        assert _child_rows(w, theirs) == []

    async def test_a_closed_parent_is_refused(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            answer = await _child(call, session, parent)
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _child_rows(w, parent) == []

    async def test_a_child_is_never_a_parent(self, w):
        """No grandchildren: a child has no task, so the parent read never
        finds it."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            child = (await _child(call, session, parent)).json()["run"]["id"]
            answer = await _child(call, session, child)
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _child_rows(w, child) == []

    async def test_a_run_of_another_member_or_connection_is_refused(self, w):
        """SW-114: an own run of another connection of the same member is 403,
        for a start and for a stop. A run of another member stays the one 404,
        so the 403 tells a member only about the member's own run."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            assert (await _child(call, session, parent, agent_id="mine")).status_code == 201
            bob = _in_session(w.bob, _key())
            alice_2 = _in_session(w.alice_2, _key())
            by_bob = [await _child(call, bob, parent), await _stop(call, bob, parent, "mine")]
            by_other_connection = [await _child(call, alice_2, parent),
                                   await _stop(call, alice_2, parent, "mine")]
        for answer in by_bob:
            assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        for answer in by_other_connection:
            assert answer.status_code == 403, answer.text
            assert answer.json() == {"detail": _OTHER_CONNECTION}
        assert [r.status for r in _child_rows(w, parent)] == ["in_progress"]

    async def test_a_parent_that_lost_its_task_to_a_takeover_is_refused(self, w):
        """A run whose lease ended and that another member took over is
        closed, so it is no parent. The holder read of ``_parent_for_child``
        is a second wall: under the lease index an open task run is always
        the holder of its task, so no test can reach that read alone."""
        task = _fresh(w)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            _age(w, parent, 24 * 3600)
            await _claim(call, _in_session(w.bob, _key()), task)
            answer = await _child(call, session, parent)
        assert _status(w, parent) == "abandoned"
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}

    async def test_a_parent_on_a_task_that_the_caller_no_longer_sees_is_refused(self, w):
        """The agent of Lane sees only the task granted to it. When the grant
        and the assignee row go, its open run is no parent any more."""
        from tests.unit.test_agent_run_dispatch_r8 import _narrow_agent

        conn = _connection(w.p, w.org, LANE, CLIENT_ID, "Claude Code")
        lane = _in_session(_narrow_agent(LANE, w.org, conn), _key())
        task = _fresh(w, grant=LANE)
        async with _session(w.p) as call:
            parent = await _claim(call, lane, task)
            assert (await _child(call, lane, parent)).status_code == 201
            with w.p.admin_engine.begin() as c:
                c.execute(text(
                    "DELETE FROM pm_project_grants WHERE subject = :s AND project_id ="
                    " (SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid))"),
                    {"s": LANE, "t": task})
                # The claim made Lane an assignee, and an assignee sees the task.
                c.execute(text("DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)"),
                          {"t": task})
            answer = await _child(call, lane, parent)
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert len(_child_rows(w, parent)) == 1

    async def test_a_parent_that_ends_ends_its_open_children(self, w):
        """The fourth "Done when", for a finish and a release. Each open
        child takes the parent's status. A child that had ended keeps its
        own status."""
        async with _session(w.p) as call:
            ended = {}
            for path, status in (("finish", "completed"), ("release", "released")):
                session = _in_session(w.alice, _key())
                parent = await _claim(call, session, _fresh(w))
                for label in ("implementer", "verifier"):
                    assert (await _child(call, session, parent, label)).status_code == 201
                done = _admin_child(w, parent, status="failed")
                answer = await call(session, "POST", f"/projects/agent-runs/{parent}/{path}", {})
                assert answer.status_code == 200, answer.text
                ended[status] = (parent, done)
        for status, (parent, done) in ended.items():
            assert _status(w, parent) == status
            rows = {str(r.id): (r.status, r.ended_at is not None) for r in _child_rows(w, parent)}
            assert rows.pop(done) == ("failed", False)
            assert set(rows.values()) == {(status, True)}, rows

    async def test_a_takeover_ends_the_children_of_the_old_run(self, w):
        task = _fresh(w)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            assert (await _child(call, session, parent)).status_code == 201
            _age(w, parent, 24 * 3600)
            bob_run = await _claim(call, _in_session(w.bob, _key()), task)
        assert _status(w, parent) == "abandoned"
        assert [r.status for r in _child_rows(w, parent)] == ["abandoned"]
        assert _open_task_runs(w, task) == [bob_run]

    async def test_a_child_is_never_a_holder_in_unheld_or_in_the_run_lists(self, w):
        """A child never counts as the holder of a task. With the parent
        ended and a stray open child left (a state that only the admin can
        make), the task reads unheld, it shows no ``held_by``, and a new
        claim takes it. The run lists and the ``needs_agent`` list that
        ``my_work`` reads never name the child."""
        task = _fresh(w)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            child = (await _child(call, session, parent)).json()["run"]["id"]
            held = (await call(w.alice_person, "GET", f"/projects/tasks/{task}")).json()
            mine = (await call(w.alice_person, "GET", "/projects/agent-runs")).json()
            needs = (await call(session, "GET", "/projects/agent-runs?needs_agent=true")).json()
            of_task = (await call(w.alice_person, "GET",
                                  f"/projects/tasks/{task}/agent-runs")).json()
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            stray = _admin_child(w, parent)
            free = (await call(w.alice_person, "GET", f"/projects/tasks/{task}")).json()
            unheld = (await call(w.alice_person, "GET",
                                 "/projects/tasks?unheld=true&page_size=100")).json()
            bob_run = await _claim(call, _in_session(w.bob, _key()), task)
        assert held["held_by"]["member"] == ALICE
        assert [r["id"] for r in mine["rows"]] == [parent]
        assert mine["rows"][0]["kind"] == "run" and mine["rows"][0]["parent_run_id"] is None
        assert child not in {r["id"] for r in needs["rows"]}
        assert [r["id"] for r in of_task["rows"]] == [parent]
        assert free["held_by"] is None
        assert task in {r["id"] for r in unheld["rows"]}
        assert _open_task_runs(w, task) == [bob_run]
        assert _status(w, stray) == "in_progress"

    async def test_a_viewer_who_cannot_see_the_parent_sees_no_child(self, w, monkeypatch):
        """The fifth "Done when". The parent's task is granted to Alice
        only. Lane cannot see it, so the children read is 404, and no list,
        run read or map read names the child. Alice sees the child under
        its parent only: a child id is no run of its own. SW-110: the map of
        Alice now lists the child under its parent, and the map of Lane still
        names nothing of it."""
        monkeypatch.setattr(get_settings(), "agents_view_orgs", "*")
        monkeypatch.setattr(get_settings(), "agent_map_orgs", "*")
        task = _fresh(w, grant=ALICE)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, task)
            child = (await _child(call, session, parent, "secret-lane")).json()["run"]["id"]
            lane = {
                "children": await call(w.lane_person, "GET",
                                       f"/projects/agent-runs/{parent}/children"),
                "parent": await call(w.lane_person, "GET", f"/projects/agent-runs/{parent}"),
                "child": await call(w.lane_person, "GET", f"/projects/agent-runs/{child}"),
                "list": await call(w.lane_person, "GET", "/projects/agent-runs"),
                "map": await call(w.lane_person, "GET",
                                  "/projects/agents/overview?shape=map"),
            }
            alice = {
                "children": await call(w.alice_person, "GET",
                                       f"/projects/agent-runs/{parent}/children"),
                "child": await call(w.alice_person, "GET", f"/projects/agent-runs/{child}"),
                "map": await call(w.alice_person, "GET",
                                  "/projects/agents/overview?shape=map"),
            }
        assert lane["children"].status_code == 404, lane["children"].text
        assert lane["parent"].status_code == 404 and lane["child"].status_code == 404
        assert lane["list"].status_code == 200 and lane["list"].json()["rows"] == []
        assert lane["map"].status_code == 200, lane["map"].text
        for answer in (lane["list"], lane["map"]):
            assert child not in answer.text and "secret-lane" not in answer.text
        assert lane["map"].json()["children"] == []
        # SW-110: the parent's viewer sees the child under its parent, never as a run.
        alice_map = alice["map"].json()
        assert [(c["child_id"], c["run_id"]) for c in alice_map["children"]] == [(child, parent)]
        assert child not in {r["run_id"] for r in alice_map["runs"]}
        assert alice["children"].status_code == 200, alice["children"].text
        assert [r["id"] for r in alice["children"].json()["rows"]] == [child]
        assert alice["children"].json()["rows"][0]["parent_run_id"] == parent
        assert alice["child"].status_code == 404

    async def test_a_person_body_is_refused(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            person = await _child(call, w.alice_person, parent)
            person_stop = await _stop(call, w.alice_person, parent, "sub-x")
            no_label = await call(session, "POST", f"/projects/agent-runs/{parent}/children", {})
            only_id = await call(session, "POST", f"/projects/agent-runs/{parent}/children",
                                 {"agent_id": "sub-y"})
            blank = await _child(call, session, parent, "​\x07")
            extra = await _child(call, session, parent, task_id=str(uuid.uuid4()))
            bad_ids = [await _child(call, session, parent, agent_id=bad)
                       for bad in ("", "a b", "a/b", "x" * 65)]
            bad_event = await _child(call, session, parent, event="pause")
        for answer in (person, person_stop):
            assert answer.status_code == 422, answer.text
            assert answer.json() == {
                "detail": "Only an agent starts a child run, for one of its sub-agents."}
        for answer in (no_label, only_id, blank, extra, *bad_ids, bad_event):
            assert answer.status_code == 422, answer.text
        assert _child_rows(w, parent) == []

    async def test_a_delete_of_the_parent_deletes_its_children(
            self, w, app_engine):  # noqa: F811
        """ON DELETE CASCADE, under the non-privileged role and the bound
        tenant, as a task delete runs it. A delete of the task takes the
        parent, and the parent takes the children."""
        async with _session(w.p) as call:
            session = _in_session(w.alice, _key())
            parent = await _claim(call, session, _fresh(w))
            assert (await _child(call, session, parent)).status_code == 201
            session_2 = _in_session(w.alice, _key())
            task_2 = _fresh(w)
            parent_2 = await _claim(call, session_2, task_2)
            assert (await _child(call, session_2, parent_2)).status_code == 201
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
            gone = c.execute(text("DELETE FROM pm_agent_runs WHERE id = CAST(:i AS uuid)"),
                             {"i": parent}).rowcount
            c.execute(text("DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": task_2})
        assert gone == 1
        assert _child_rows(w, parent) == [] and _child_rows(w, parent_2) == []

    async def test_the_lease_index_leaves_children_out(self, w):
        """The index on its own, with the subject CHECK dropped for one
        transaction that rolls back: two open children that name the
        parent's task, each with its own client stamp, sit beside the open
        parent. Under the old index the first would fail."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
        with w.p.admin_engine.connect() as c:
            trans = c.begin()
            c.execute(text("ALTER TABLE pm_agent_runs DROP CONSTRAINT pm_agent_runs_one_subject"))
            for n in (1, 2):
                c.execute(text(
                    "INSERT INTO pm_agent_runs (organization_id, task_id, kind, parent_run_id,"
                    " member_email, client_via, status, started_by)"
                    " SELECT organization_id, task_id, 'child', id, member_email, :v,"
                    "        'in_progress', :v FROM pm_agent_runs"
                    " WHERE id = CAST(:p AS uuid)"), {"p": parent, "v": f"mcp:sw39:child-{n}"})
            assert len(_open_child_rows(c, parent)) == 2
            trans.rollback()
        [row] = _rows(w.p, "SELECT count(*) AS n FROM pg_constraint"
                           " WHERE conname = 'pm_agent_runs_one_subject'")
        assert row.n == 1
        assert _child_rows(w, parent) == []


@_DB_GATE
class TestTheSubagentReports:
    """SW-114 (``agent_coordination.md`` §3.12.7 rule 11). The start and the
    stop that the edge tool ``report_subagent`` sends."""

    async def test_a_replayed_start_writes_nothing(self, w):
        """The first and second "Done when" of SW-114. A start writes one
        child. The same ``agent_id`` again writes none and answers the same
        child, 200, also after a stop. Another ``agent_id`` is another child."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            first = await _child(call, session, parent, "verifier", agent_id="sub-r1")
            again = await _child(call, session, parent, "renamed", agent_id="sub-r1",
                                 model="other-model")
            other = await _child(call, session, parent, "verifier", agent_id="sub-r2")
            stopped = await _stop(call, session, parent, "sub-r1")
            after_stop = await _child(call, session, parent, "verifier", agent_id="sub-r1")
        assert first.status_code == 201, first.text
        assert again.status_code == 200, again.text
        assert again.json()["run"] == first.json()["run"]
        assert (again.json()["created"], again.json()["ended"]) == (False, False)
        assert again.json()["run"]["agent_label"] == "verifier"
        assert other.status_code == 201 and other.json()["run"]["id"] != first.json()["run"]["id"]
        assert stopped.status_code == 200, stopped.text
        assert after_stop.status_code == 200, after_stop.text
        assert after_stop.json()["run"]["id"] == first.json()["run"]["id"]
        assert after_stop.json()["run"]["status"] == "completed"
        assert after_stop.json()["created"] is False
        rows = _child_rows(w, parent)
        assert len(rows) == 2
        assert sorted(r.idempotency_key for r in rows) == [
            f"child:{parent}:sub-r1", f"child:{parent}:sub-r2"]

    async def test_a_stop_ends_one_child_and_a_second_stop_is_quiet(self, w):
        """The third "Done when" of SW-114. A stop ends the open child of its
        ``agent_id``: the status ``completed`` and ``ended_at``. A second stop
        and a stop of an unknown id change nothing and answer 200. A stop
        never ends the parent or another child."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            one = (await _child(call, session, parent, agent_id="sub-s1")).json()["run"]["id"]
            two = (await _child(call, session, parent, agent_id="sub-s2")).json()["run"]["id"]
            stop = await _stop(call, session, parent, "sub-s1")
            ended_at = _rows(w.p, "SELECT ended_at FROM pm_agent_runs"
                                  " WHERE id = CAST(:i AS uuid)", i=one)[0].ended_at
            second = await _stop(call, session, parent, "sub-s1")
            unknown = await _stop(call, session, parent, "sub-none")
        assert stop.status_code == 200, stop.text
        assert (stop.json()["created"], stop.json()["ended"]) == (False, True)
        assert stop.json()["run"]["id"] == one
        assert stop.json()["run"]["status"] == "completed"
        assert stop.json()["run"]["ended_at"]
        assert second.status_code == 200, second.text
        assert (second.json()["ended"], second.json()["run"]["id"]) == (False, one)
        assert unknown.status_code == 200, unknown.text
        assert unknown.json() == {"run": None, "created": False, "ended": False}
        assert _status(w, one) == "completed" and _status(w, two) == "in_progress"
        assert _rows(w.p, "SELECT ended_at FROM pm_agent_runs WHERE id = CAST(:i AS uuid)",
                     i=one)[0].ended_at == ended_at
        assert _status(w, parent) == "in_progress"

    async def test_the_21st_open_child_is_429_and_a_stop_frees_a_slot(self, w):
        """The fifth "Done when" of SW-114. 20 open children fit. The 21st
        start is 429 with the fixed text, and it writes nothing. A replay of
        an open child still answers 200. A stop frees a slot."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            for n in range(20):
                made = await _child(call, session, parent, agent_id=f"cap-{n}")
                assert made.status_code == 201, (n, made.text)
            over = await _child(call, session, parent, agent_id="cap-20")
            replay = await _child(call, session, parent, agent_id="cap-3")
            assert (await _stop(call, session, parent, "cap-0")).status_code == 200
            freed = await _child(call, session, parent, agent_id="cap-20")
            over_again = await _child(call, session, parent, agent_id="cap-21")
        assert over.status_code == 429, over.text
        assert over.json() == {"detail": _CAP}
        assert replay.status_code == 200, replay.text
        assert freed.status_code == 201, freed.text
        assert over_again.status_code == 429 and over_again.json() == {"detail": _CAP}
        rows = _child_rows(w, parent)
        assert len(rows) == 21
        assert sum(1 for r in rows if r.status in _OPEN) == 20

    async def test_another_org_and_an_unknown_id_get_the_same_fixed_404(self, w):
        """A start and a stop under a run of org B, an unknown id and a word
        all read the same, so the answer names no other organization."""
        async with _session(w.p) as call:
            theirs_session = _in_session(w.other, _key())
            theirs = await _claim(call, theirs_session, _fresh(w, w.org_b, OTHER))
            assert (await _child(call, theirs_session, theirs,
                                 agent_id="theirs")).status_code == 201
            session = _in_session(w.alice, _key())
            answers = []
            for target in (theirs, str(uuid.uuid4()), "not-a-run"):
                answers.append(await _child(call, session, target))
                answers.append(await _stop(call, session, target, "theirs"))
        for answer in answers:
            assert answer.status_code == 404, answer.text
            assert answer.json() == {"detail": _REFUSED}
        assert [r.status for r in _child_rows(w, theirs)] == ["in_progress"]

    async def test_a_closed_parent_takes_no_start_and_a_stop_is_quiet(self, w):
        """A start under a closed parent is the 404. Its children ended with
        it, so a stop finds no open child and changes nothing."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            assert (await _child(call, session, parent, agent_id="sub-c1")).status_code == 201
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            start = await _child(call, session, parent, agent_id="sub-c2")
            stop = await _stop(call, session, parent, "sub-c1")
        assert start.status_code == 404 and start.json() == {"detail": _REFUSED}
        assert stop.status_code == 200, stop.text
        assert stop.json()["ended"] is False
        assert stop.json()["run"]["status"] == "completed"
        assert [r.status for r in _child_rows(w, parent)] == ["completed"]

    async def test_a_key_that_another_run_holds_is_409(self, w):
        """The unique key of migration 267 is on organization, member and
        key. When another run of the member holds the key of a child, the
        start writes nothing and answers 409, never a 500."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            other = await _claim(call, _in_session(w.alice, _key()), _fresh(w))
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET idempotency_key = :k"
                               " WHERE id = CAST(:i AS uuid)"),
                          {"k": f"child:{parent}:sub-k1", "i": other})
            answer = await _child(call, session, parent, agent_id="sub-k1")
        assert answer.status_code == 409, answer.text
        assert answer.json() == {"detail": "That agent_id is the key of another run of yours."}
        assert _child_rows(w, parent) == []


async def _all_at_once(calls: list[Any]) -> list[Any]:
    """Run *calls* at the same time. Each request of the one ASGI client
    opens its own session from the pool, so the requests overlap in the
    database. The barrier holds each call until all of them are ready."""
    import asyncio

    gate = asyncio.Event()
    waiting = 0

    async def one(make: Any) -> Any:
        nonlocal waiting
        waiting += 1
        if waiting == len(calls):
            gate.set()
        await gate.wait()
        return await make()

    return list(await asyncio.gather(*(one(c) for c in calls)))


def _codes(answers: list[Any]) -> dict[int, int]:
    out: dict[int, int] = {}
    for a in answers:
        out[a.status_code] = out.get(a.status_code, 0) + 1
    return out


@_DB_GATE
class TestTheRaces:
    """SW-114. The parent lock of ``_parent_for_child`` puts the starts and
    the stops of one parent in turn. So the cap and the replay hold when the
    hooks of many sub-agents call at once (C16).

    ``_clock`` runs between the reads (the replay key and the count) and the
    INSERT. The fixture makes it wait 0.1 s, so each start holds its open
    transaction across that gap. With the lock the starts wait in turn.
    Without it, they all read before any of them writes, and the counts
    break every time, not only on a lucky schedule."""

    @pytest.fixture(autouse=True)
    def _slow_clock(self, monkeypatch):
        import asyncio

        from gateway.routes.projects import agent_runs

        real = agent_runs._clock

        async def slow(db: Any) -> Any:
            await asyncio.sleep(0.1)
            return await real(db)

        monkeypatch.setattr(agent_runs, "_clock", slow)

    async def _starts(self, w: Any, n: int, ids: list[str] | None = None) -> tuple[
            str, list[Any]]:
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            names = ids or [f"race-{i}" for i in range(n)]
            answers = await _all_at_once([
                (lambda a=a: _child(call, session, parent, agent_id=a)) for a in names])
        return parent, answers

    def _open(self, w: Any, parent: str) -> int:
        return sum(1 for r in _child_rows(w, parent) if r.status in _OPEN)

    async def test_21_starts_at_once_give_20_children_and_one_429(self, w):
        parent, answers = await self._starts(w, 21)
        assert _codes(answers) == {201: 20, 429: 1}, [a.text for a in answers]
        assert self._open(w, parent) == 20 and len(_child_rows(w, parent)) == 20

    async def test_40_starts_at_once_give_20_children_and_20_429(self, w):
        parent, answers = await self._starts(w, 40)
        assert _codes(answers) == {201: 20, 429: 20}, _codes(answers)
        assert self._open(w, parent) == 20 and len(_child_rows(w, parent)) == 20

    async def test_30_replays_at_once_write_one_child(self, w):
        parent, answers = await self._starts(w, 30, ["same-id"] * 30)
        assert _codes(answers) == {201: 1, 200: 29}, _codes(answers)
        assert sum(1 for a in answers if a.json()["created"]) == 1
        assert len({a.json()["run"]["id"] for a in answers}) == 1
        assert len(_child_rows(w, parent)) == 1

    async def test_a_stop_that_races_starts_at_the_cap(self, w):
        """20 open children. A stop of one and two new starts go at once.
        After them, at most 20 are open, at most one start took the freed
        slot, and the stopped child has the status that its answer gave."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            for n in range(20):
                assert (await _child(call, session, parent,
                                     agent_id=f"full-{n}")).status_code == 201
            stop, one, two = await _all_at_once([
                lambda: _stop(call, session, parent, "full-0"),
                lambda: _child(call, session, parent, agent_id="late-1"),
                lambda: _child(call, session, parent, agent_id="late-2"),
            ])
        assert stop.status_code == 200 and stop.json()["ended"] is True, stop.text
        started = [a for a in (one, two) if a.status_code == 201]
        assert {a.status_code for a in (one, two)} <= {201, 429}
        assert len(started) <= 1
        rows = {r.idempotency_key.rsplit(":", 1)[1]: r.status for r in _child_rows(w, parent)}
        assert rows["full-0"] == stop.json()["run"]["status"] == "completed"
        assert self._open(w, parent) == 19 + len(started) <= 20

    async def test_the_two_hooks_at_once_under_two_runs_write_one_child(self, w):
        """SW-114c (review P2-2, S16). A session holds two open runs. The box
        hook names the older run and sends no session key (review P1-1), and
        the ``mcp_tool`` hook names none, so its pick is the newer run. Both
        report one sub-agent at once. The lock of the session of the named
        run puts them in turn, so the second reads the first child and
        writes nothing."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            by_id, by_word = await _all_at_once([
                lambda: _child(call, w.alice, older, agent_id="both-1"),
                lambda: _session_child(call, mine, agent_id="both-1"),
            ])
        assert _codes([by_id, by_word]) == {201: 1, 200: 1}, (by_id.text, by_word.text)
        assert by_id.json()["run"]["id"] == by_word.json()["run"]["id"]
        assert len(_child_rows(w, older)) + len(_child_rows(w, newer)) == 1


def _run_count(w: Any) -> int:
    return int(_rows(w.p, "SELECT count(*) AS n FROM pm_agent_runs")[0].n)


@_DB_GATE
class TestTheDarkRoute:
    """SW-114. The child writes are dark behind ``AGENT_MAP_ORGS``. Off for
    the caller's org, a start and a stop answer the 404 of an unknown run,
    byte for byte, before any read, lock or write."""

    async def test_the_flag_off_gives_the_unknown_run_404_and_writes_nothing(
            self, w, monkeypatch):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            assert (await _child(call, session, parent, agent_id="on-1")).status_code == 201
            unknown = await _child(call, session, str(uuid.uuid4()))
            before = _run_count(w)
            monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
            off = [await _child(call, session, parent, agent_id="off-1"),
                   await _child(call, session, parent, agent_id="on-1"),
                   await _stop(call, session, parent, "on-1"),
                   await _child(call, w.alice_person, parent),
                   await _child(call, session, str(uuid.uuid4()))]
            after = _run_count(w)
        assert unknown.status_code == 404
        for answer in off:
            assert answer.status_code == 404, answer.text
            assert answer.content == unknown.content
        assert after == before
        assert [r.status for r in _child_rows(w, parent)] == ["in_progress"]

    async def test_the_flag_off_takes_no_lock(self, w, monkeypatch):
        """An admin transaction holds the parent row FOR UPDATE. With the flag
        off, the start and the stop still answer at once, so the route never
        asks for the lock. With the flag on the route would wait for it."""
        import asyncio

        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, session, _fresh(w))
            monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
            with w.p.admin_engine.connect() as c:
                trans = c.begin()
                c.execute(text("SELECT id FROM pm_agent_runs WHERE id = CAST(:i AS uuid)"
                               " FOR UPDATE"), {"i": parent})
                try:
                    start = await asyncio.wait_for(
                        _child(call, session, parent, agent_id="lock-1"), 10)
                    stop = await asyncio.wait_for(
                        _stop(call, session, parent, "lock-1"), 10)
                finally:
                    trans.rollback()
        assert start.status_code == 404 and stop.status_code == 404
        assert _child_rows(w, parent) == []

    async def test_the_flag_is_read_for_each_org(self, w, monkeypatch):
        """On for org A only: org A writes and org B gets the 404. Then on
        for org B only: the answers swap."""
        alice = _in_session(w.alice, _key())
        other = _in_session(w.other, _key())
        async with _session(w.p) as call:
            mine = await _claim(call, alice, _fresh(w))
            theirs = await _claim(call, other, _fresh(w, w.org_b, OTHER))
            monkeypatch.setattr(get_settings(), "agent_map_orgs", w.org)
            a_on = await _child(call, alice, mine, agent_id="a-1")
            b_off = [await _child(call, other, theirs, agent_id="b-1"),
                     await _stop(call, other, theirs, "b-1")]
            monkeypatch.setattr(get_settings(), "agent_map_orgs", w.org_b)
            a_off = [await _child(call, alice, mine, agent_id="a-2"),
                     await _stop(call, alice, mine, "a-1")]
            b_on = await _child(call, other, theirs, agent_id="b-1")
        assert a_on.status_code == 201 and b_on.status_code == 201, (a_on.text, b_on.text)
        for answer in (*b_off, *a_off):
            assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert [r.status for r in _child_rows(w, mine)] == ["in_progress"]
        assert len(_child_rows(w, theirs)) == 1


_SESSION_PATH = "/projects/agent-runs/session/children"


async def _session_child(call: Any, user: Any, label: str = "verifier",
                         **extra: Any) -> Any:
    """SW-114c. One start with no run id: the path word ``session``."""
    body = {"agent_id": f"sub-{next(_agent_ids)}", "agent_label": label, **extra}
    return await call(user, "POST", _SESSION_PATH, body)


def _all_children(w: Any) -> list[Any]:
    return _rows(w.p, "SELECT id, parent_run_id, status, idempotency_key FROM pm_agent_runs"
                      " WHERE kind = 'child' ORDER BY created_at")


@_DB_GATE
class TestTheSessionRun:
    """SW-114c (``agent_coordination.md`` SW-114c, the condition of
    metorite-78). With no run id, the child goes under the newest open run
    of the caller's member, connection AND MCP session. Each other case is
    the one 404 of a run id that names no run, and nothing is written."""

    async def test_the_newest_open_run_of_that_session_gets_the_child(self, w):
        """A session that holds two open runs gives the child to the newer
        one. A newer run of another session of the same connection does not
        take it."""
        key = _key()
        mine = _in_session(w.alice, key)
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            other = await _claim(call, _in_session(w.alice, _key()), _fresh(w))
            made = await _session_child(call, mine, agent_id="pick-1")
        assert made.status_code == 201, made.text
        assert made.json()["run"]["parent_run_id"] == newer
        assert [str(r.parent_run_id) for r in _all_children(w)] == [newer]
        assert _child_rows(w, older) == [] and _child_rows(w, other) == []
        [row] = _child_rows(w, newer)
        assert row.idempotency_key == f"child:{newer}:pick-1"
        assert (row.session_key, str(row.connection_id)) == (None, w.conn_alice)

    async def test_two_sessions_of_one_connection_each_get_their_own_run(self, w):
        """The R8 "Done when" of SW-114c. Two terminals of one connection
        each report under their own run, whichever run is newer."""
        a, b = _in_session(w.alice, _key()), _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run_a = await _claim(call, a, _fresh(w))
            run_b = await _claim(call, b, _fresh(w))
            by_a = await _session_child(call, a, agent_id="two-a")
            by_b = await _session_child(call, b, agent_id="two-b")
            stop_a = await call(a, "POST", _SESSION_PATH, {"agent_id": "two-a",
                                                           "event": "stop"})
        assert by_a.status_code == 201 and by_b.status_code == 201, (by_a.text, by_b.text)
        assert by_a.json()["run"]["parent_run_id"] == run_a
        assert by_b.json()["run"]["parent_run_id"] == run_b
        assert stop_a.status_code == 200 and stop_a.json()["ended"] is True, stop_a.text
        assert [r.status for r in _child_rows(w, run_a)] == ["completed"]
        assert [r.status for r in _child_rows(w, run_b)] == ["in_progress"]

    async def test_no_session_key_is_the_one_404_and_writes_nothing(self, w):
        """The R8 "Done when" of SW-114c: a call with no run id and no session
        key (the header is absent, or sessions are off) gets the not-found.
        It never falls back to the member and the connection alone. A person
        keeps the refusal of a person."""
        async with _session(w.p) as call:
            await _claim(call, w.alice, _fresh(w))
            await _claim(call, _in_session(w.alice, _key()), _fresh(w))
            bare = await _session_child(call, w.alice)
            empty = await _session_child(call, _in_session(w.alice, ""))
            stop = await call(w.alice, "POST", _SESSION_PATH, {"agent_id": "x",
                                                               "event": "stop"})
            person = await _session_child(call, w.alice_person)
        for answer in (bare, empty, stop):
            assert answer.status_code == 404, answer.text
            assert answer.json() == {"detail": _REFUSED}
        assert person.status_code == 422, person.text
        assert _all_children(w) == []

    async def test_a_run_with_no_session_key_is_never_picked(self, w):
        """A run that a call outside an MCP session opened has no key. It is
        of no session, so a session never takes it by the fallback."""
        key = _key()
        async with _session(w.p) as call:
            keyless = await _claim(call, w.alice, _fresh(w))
            answer = await _session_child(call, _in_session(w.alice, key))
        [row] = _rows(w.p, "SELECT session_key FROM pm_agent_runs WHERE id = CAST(:i AS uuid)",
                      i=keyless)
        assert row.session_key is None
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _all_children(w) == []

    async def test_the_same_key_on_another_connection_is_the_one_404(self, w):
        """A run of the same member and the same session key, but of another
        connection, is not the caller's. It is the 404, never the 403 of a
        run id, so the fallback says nothing of the other connection."""
        key = _key()
        async with _session(w.p) as call:
            await _claim(call, _in_session(w.alice, key), _fresh(w))
            start = await _session_child(call, _in_session(w.alice_2, key))
            stop = await call(_in_session(w.alice_2, key), "POST", _SESSION_PATH,
                              {"agent_id": "x", "event": "stop"})
        for answer in (start, stop):
            assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _all_children(w) == []

    async def test_another_member_with_the_same_key_is_the_one_404(self, w):
        """Another member of the same organization, and a member of another
        organization, with the same session key find no run."""
        key = _key()
        async with _session(w.p) as call:
            await _claim(call, _in_session(w.alice, key), _fresh(w))
            by_bob = await _session_child(call, _in_session(w.bob, key))
            by_other = await _session_child(call, _in_session(w.other, key))
        for answer in (by_bob, by_other):
            assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _all_children(w) == []

    async def test_only_a_closed_run_in_the_session_is_the_one_404(self, w):
        key = _key()
        mine = _in_session(w.alice, key)
        async with _session(w.p) as call:
            run = await _claim(call, mine, _fresh(w))
            fin = await call(mine, "POST", f"/projects/agent-runs/{run}/finish", {})
            assert fin.status_code == 200, fin.text
            answer = await _session_child(call, mine)
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _all_children(w) == []

    async def test_a_newer_run_outside_the_session_never_hides_its_own_run(self, w):
        """Each decoy is newer than the session's own run: a run of the same
        key on another connection, a run of another member with the same
        key, a closed run of the session, and a run with no key. The pick
        passes over each, so the child still goes under the session's run."""
        key = _key()
        mine = _in_session(w.alice, key)
        async with _session(w.p) as call:
            own = await _claim(call, mine, _fresh(w))
            await _claim(call, _in_session(w.alice_2, key), _fresh(w))
            await _claim(call, _in_session(w.bob, key), _fresh(w))
            closed = await _claim(call, mine, _fresh(w))
            fin = await call(mine, "POST", f"/projects/agent-runs/{closed}/finish", {})
            assert fin.status_code == 200, fin.text
            # An end clears the key. The admin puts it back, a state that no
            # route makes, so only the status test of the pick passes it over.
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET session_key = :k"
                               " WHERE id = CAST(:i AS uuid)"), {"k": key, "i": closed})
            await _claim(call, w.alice, _fresh(w))
            made = await _session_child(call, mine, agent_id="decoy-1")
        assert made.status_code == 201, made.text
        assert made.json()["run"]["parent_run_id"] == own
        assert [str(r.parent_run_id) for r in _all_children(w)] == [own]

    async def test_a_duplicate_start_by_both_ways_writes_one_child(self, w):
        """The box hook names the run id, and the ``mcp_tool`` hook names
        none. Both can report one sub-agent. The key of the parent and the
        ``agent_id`` absorbs the second start, in either order."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, mine, _fresh(w))
            by_session = await _session_child(call, mine, agent_id="dup-1")
            by_id = await _child(call, mine, run, agent_id="dup-1")
            by_id_2 = await _child(call, mine, run, agent_id="dup-2")
            by_session_2 = await _session_child(call, mine, agent_id="dup-2")
            stop_id = await _stop(call, mine, run, "dup-1")
            stop_session = await call(mine, "POST", _SESSION_PATH,
                                      {"agent_id": "dup-1", "event": "stop"})
        assert by_session.status_code == 201, by_session.text
        assert by_id.status_code == 200 and by_id.json()["created"] is False, by_id.text
        assert by_id.json()["run"]["id"] == by_session.json()["run"]["id"]
        assert by_id_2.status_code == 201, by_id_2.text
        assert by_session_2.status_code == 200, by_session_2.text
        assert by_session_2.json()["run"]["id"] == by_id_2.json()["run"]["id"]
        assert stop_id.json()["ended"] is True
        assert stop_session.status_code == 200 and stop_session.json()["ended"] is False
        rows = _child_rows(w, run)
        assert sorted(r.idempotency_key for r in rows) == [
            f"child:{run}:dup-1", f"child:{run}:dup-2"]

    async def test_the_flag_off_is_the_one_404_for_the_word_too(self, w, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            await _claim(call, mine, _fresh(w))
            answer = await _session_child(call, mine)
        assert answer.status_code == 404 and answer.json() == {"detail": _REFUSED}
        assert _all_children(w) == []



def _keyed_child(w: Any, parent: str, agent_id: str) -> str:
    """A sub-agent child row as the RLS-bypassing admin, with the key of
    :func:`agent_runs.child_key` and the parent's connection. It makes a
    state that the route no longer makes: two open children of one
    ``agent_id`` in one session."""
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, kind, parent_run_id, member_email,"
            " connection_id, client_via, status, started_by, agent_label, idempotency_key)"
            " SELECT organization_id, 'child', id, member_email, connection_id, client_via,"
            "        'in_progress', client_via, 'dup', :key"
            " FROM pm_agent_runs WHERE id = CAST(:p AS uuid) RETURNING id"),
            {"p": parent, "key": f"child:{parent}:{agent_id}"}).scalar())


async def _stop_by_word(call: Any, user: Any, agent_id: str) -> Any:
    return await call(user, "POST", _SESSION_PATH, {"agent_id": agent_id, "event": "stop"})


@_DB_GATE
class TestTheSessionTwins:
    """SW-114c, the review findings P2-1, P2-2, P1-1 and P1-2. A session can
    hold two open runs, and a box runs two hooks that can name two of them.
    The box hook (``subagent-report.mjs``) sends one bare ``tools/call``, so
    it has NO session key: these tests send it as ``w.alice``. The session
    of a write by run id is the key of the named run. A start of either path
    answers the open child of the same ``agent_id`` in that session, so the
    map shows one sub-agent once. A stop ends the child under its own run
    first, and the session twin only when that run has none. No match
    crosses two sessions or two connections, and a run with no session key
    keeps the run id rules."""

    async def test_a_stop_by_the_word_after_a_newer_run_ends_the_child_under_the_first(
            self, w):
        """P2-1 (S9). The child goes under R1. Then the session claims a
        second task, which opens R2. The stop by the word still ends the
        child under R1, and R2 gets no child."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            first = await _claim(call, mine, _fresh(w))
            made = await _session_child(call, mine, agent_id="p21-1")
            second = await _claim(call, mine, _fresh(w))
            stop = await _stop_by_word(call, mine, "p21-1")
        assert made.status_code == 201 and made.json()["run"]["parent_run_id"] == first
        assert stop.status_code == 200, stop.text
        assert stop.json()["ended"] is True and stop.json()["created"] is False
        assert stop.json()["run"]["id"] == made.json()["run"]["id"]
        assert stop.json()["run"]["status"] == "completed"
        assert [r.status for r in _child_rows(w, first)] == ["completed"]
        assert _child_rows(w, second) == []
        assert _status(w, first) in _OPEN and _status(w, second) in _OPEN

    async def test_a_stop_by_the_word_of_an_unknown_agent_writes_nothing(self, w):
        """S18. A stop of an ``agent_id`` that no open child of the session
        has answers as a run id does for an unknown child: 200, no run, not
        ended. The open child of another ``agent_id`` stays open."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            run = await _claim(call, mine, _fresh(w))
            await _claim(call, mine, _fresh(w))
            known = await _child(call, w.alice, run, agent_id="known-1")
            stop = await _stop_by_word(call, mine, "nobody-1")
        assert known.status_code == 201, known.text
        assert stop.status_code == 200, stop.text
        assert stop.json() == {"run": None, "created": False, "ended": False}
        assert [(r.idempotency_key, r.status) for r in _all_children(w)] == [
            (f"child:{run}:known-1", "in_progress")]

    async def test_a_start_by_the_word_then_by_the_id_of_another_run_gives_one_child(
            self, w):
        """P2-2, P1-1 (S13, S15). The word picks the newer run. The box hook,
        with no session key, then names the older run of the same session.
        It answers the first child, 200, and writes nothing. Its stop by id
        ends that child under the newer run, and the stop by the word then
        finds nothing open."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            by_word = await _session_child(call, mine, agent_id="tw-1")
            by_id = await _child(call, w.alice, older, agent_id="tw-1")
            stop_id = await _stop(call, w.alice, older, "tw-1")
            stop_word = await _stop_by_word(call, mine, "tw-1")
        assert by_word.status_code == 201, by_word.text
        assert by_word.json()["run"]["parent_run_id"] == newer
        assert by_id.status_code == 200 and by_id.json()["created"] is False, by_id.text
        assert by_id.json()["run"]["id"] == by_word.json()["run"]["id"]
        assert _child_rows(w, older) == []
        assert [r.status for r in _child_rows(w, newer)] == ["completed"]
        assert stop_id.json()["ended"] is True, stop_id.text
        assert stop_id.json()["run"]["id"] == by_word.json()["run"]["id"]
        assert stop_word.json()["ended"] is False

    async def test_a_start_by_the_id_then_by_the_word_gives_one_child(self, w):
        """P2-2 (S14), the reverse order. The box hook, with no session key,
        names the older run first. The word then finds that open child, after
        the lock and the checks of its parent, before it picks the newer run.
        The stop by the word ends it, and the stop by id finds it ended."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            by_id = await _child(call, w.alice, older, agent_id="tw-2")
            by_word = await _session_child(call, mine, agent_id="tw-2")
            stop_word = await _stop_by_word(call, mine, "tw-2")
            stop_id = await _stop(call, w.alice, older, "tw-2")
        assert by_id.status_code == 201, by_id.text
        assert by_word.status_code == 200 and by_word.json()["created"] is False
        assert by_word.json()["run"]["id"] == by_id.json()["run"]["id"]
        assert by_word.json()["run"]["parent_run_id"] == older
        assert len(_child_rows(w, older)) == 1 and _child_rows(w, newer) == []
        assert stop_word.json()["ended"] is True, stop_word.text
        assert stop_id.json()["ended"] is False
        assert [r.status for r in _child_rows(w, older)] == ["completed"]

    async def test_a_word_start_of_a_twin_on_a_task_out_of_sight_is_the_404(self, w):
        """The noted point of the review (S20). The twin's parent takes the
        lock and every check of a start before the word start answers it.
        Lane's agent no longer sees the task of that run, so the word start
        is the one 404, as a start by its run id is, and writes nothing."""
        from tests.unit.test_agent_run_dispatch_r8 import _narrow_agent

        conn = _connection(w.p, w.org, LANE, CLIENT_ID, "Claude Code")
        bare = _narrow_agent(LANE, w.org, conn)
        lane = _in_session(bare, _key())
        task = _fresh(w, grant=LANE)
        async with _session(w.p) as call:
            older = await _claim(call, lane, task)
            await _claim(call, lane, _fresh(w, grant=LANE))
            made = await _child(call, bare, older, agent_id="tw-4")
            with w.p.admin_engine.begin() as c:
                c.execute(text(
                    "DELETE FROM pm_project_grants WHERE subject = :s AND project_id ="
                    " (SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid))"),
                    {"s": LANE, "t": task})
                c.execute(text("DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)"),
                          {"t": task})
            by_word = await _session_child(call, lane, agent_id="tw-4")
        assert made.status_code == 201, made.text
        assert by_word.status_code == 404 and by_word.json() == {"detail": _REFUSED}
        assert len(_all_children(w)) == 1

    async def test_two_duplicates_each_stop_ends_its_own_child(self, w):
        """P1-2 (S19). Two open children of one ``agent_id``, written as the
        admin, one under each run of the session: a state of an old box. The
        child under the newer run is the older row. The stop by the word ends
        the child under its pick, the newer run. The stop by id ends the child
        under the named run. In either order no child stays open."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            for agent in ("dup-a", "dup-b"):
                _keyed_child(w, newer, agent)
                _keyed_child(w, older, agent)
            word_a = await _stop_by_word(call, mine, "dup-a")
            id_a = await _stop(call, w.alice, older, "dup-a")
            id_b = await _stop(call, w.alice, older, "dup-b")
            word_b = await _stop_by_word(call, mine, "dup-b")
        for answer, parent in ((word_a, newer), (id_a, older), (id_b, older),
                               (word_b, newer)):
            assert answer.status_code == 200 and answer.json()["ended"] is True, answer.text
            assert answer.json()["run"]["parent_run_id"] == parent
        assert [r.status for r in _all_children(w)] == ["completed"] * 4

    async def test_a_stop_by_id_ends_the_twin_of_the_named_runs_session(self, w):
        """P1-1 for a stop. The word start put the child under the newer run.
        The box hook stops it by the id of the older run, with no session
        key. That run has no such child, so the stop ends the twin of its
        session."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            newer = await _claim(call, mine, _fresh(w))
            made = await _session_child(call, mine, agent_id="tw-5")
            stop = await _stop(call, w.alice, older, "tw-5")
        assert made.json()["run"]["parent_run_id"] == newer
        assert stop.status_code == 200 and stop.json()["ended"] is True, stop.text
        assert [r.status for r in _child_rows(w, newer)] == ["completed"]

    async def test_an_ended_child_under_another_run_is_no_twin(self, w):
        """S10. Only an OPEN child answers a start of another run. After the
        stop, a new start by the word writes a new child under the newer
        run."""
        mine = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            older = await _claim(call, mine, _fresh(w))
            first = await _child(call, w.alice, older, agent_id="tw-3")
            stop = await _stop(call, w.alice, older, "tw-3")
            newer = await _claim(call, mine, _fresh(w))
            again = await _session_child(call, mine, agent_id="tw-3")
        assert first.status_code == 201 and stop.json()["ended"] is True
        assert again.status_code == 201, again.text
        assert again.json()["run"]["parent_run_id"] == newer

    async def test_no_twin_across_two_sessions_or_two_connections(self, w):
        """S11, S12. Session A has an open child ``x-1``. A start by run id
        with ``x-1`` makes its own child under a run of session B of the same
        connection, also when a caller in session A names it, and under a run
        of the same key A on another connection."""
        key_a, key_b = _key(), _key()
        in_a, in_b = _in_session(w.alice, key_a), _in_session(w.alice, key_b)
        other_conn = _in_session(w.alice_2, key_a)
        async with _session(w.p) as call:
            run_a = await _claim(call, in_a, _fresh(w))
            made_a = await _session_child(call, in_a, agent_id="x-1")
            run_b = await _claim(call, in_b, _fresh(w))
            a_names_b = await _child(call, in_a, run_b, agent_id="x-1")
            run_c = await _claim(call, other_conn, _fresh(w))
            by_c = await _child(call, w.alice_2, run_c, agent_id="x-1")
        assert made_a.status_code == 201, made_a.text
        for answer, parent in ((a_names_b, run_b), (by_c, run_c)):
            assert answer.status_code == 201, answer.text
            assert answer.json()["created"] is True
            assert answer.json()["run"]["parent_run_id"] == parent
        assert len({a.json()["run"]["id"] for a in (made_a, a_names_b, by_c)}) == 3
        assert [str(r.parent_run_id) for r in _child_rows(w, run_a)] == [run_a]

    async def test_a_run_with_no_session_key_keeps_the_run_id_rules(self, w):
        """Runs that a call outside an MCP session opened have no key. Each
        run gets its own child of one ``agent_id``. A replay under one run
        answers its child, and a stop by id ends only that child."""
        async with _session(w.p) as call:
            one = await _claim(call, w.alice, _fresh(w))
            two = await _claim(call, w.alice, _fresh(w))
            first = await _child(call, w.alice, one, agent_id="bare-1")
            replay = await _child(call, w.alice, one, agent_id="bare-1")
            second = await _child(call, w.alice, two, agent_id="bare-1")
            stop = await _stop(call, w.alice, one, "bare-1")
        assert first.status_code == 201 and second.status_code == 201, second.text
        assert replay.status_code == 200 and replay.json()["created"] is False
        assert replay.json()["run"]["id"] == first.json()["run"]["id"]
        assert second.json()["run"]["id"] != first.json()["run"]["id"]
        assert stop.json()["ended"] is True
        assert [r.status for r in _child_rows(w, one)] == ["completed"]
        assert [r.status for r in _child_rows(w, two)] == ["in_progress"]

def _open_child_rows(c: Any, parent: str) -> list[Any]:
    return list(c.execute(text(
        "SELECT id FROM pm_agent_runs WHERE parent_run_id = CAST(:p AS uuid)"
        " AND status = ANY(:open)"), {"p": parent, "open": list(_OPEN)}))


class TestTheEndOfTheChildren:
    """Hermetic: :func:`agent_runs._end_children` runs for each move to a
    terminal status, and for no other move."""

    @pytest.mark.parametrize("status", ["completed", "stopped", "failed", "abandoned",
                                        "released"])
    async def test_each_terminal_status_ends_the_children(self, status) -> None:
        from gateway.routes.projects import agent_runs

        seen: list[tuple[str, dict]] = []

        class _Db:
            async def execute(self, statement: Any, params: dict) -> Any:
                seen.append((str(statement), params))
                return SimpleNamespace(fetchall=lambda: [], fetchone=lambda: None)

        await agent_runs._end_children(_Db(), "r1", status, "ts")
        assert [s for s, _ in seen] == [agent_runs._END_CHILDREN_SQL]
        assert seen[0][1]["status"] == status and seen[0][1]["rid"] == "r1"

    @pytest.mark.parametrize("status", ["created", "in_progress", "awaiting", "stopping"])
    async def test_an_open_status_ends_nothing(self, status) -> None:
        from gateway.routes.projects import agent_runs

        class _Db:
            async def execute(self, statement: Any, params: dict) -> Any:
                raise AssertionError(str(statement))

        await agent_runs._end_children(_Db(), "r1", status, "ts")

    def test_the_stop_names_the_child_subject(self) -> None:
        """SW-114 (C18). The stop of one child names ``kind = 'child'``, the
        parent, the key and the member, and only open statuses."""
        from gateway.routes.projects import agent_runs

        sql = agent_runs._STOP_CHILD_SQL
        for needed in ("kind = 'child'", "parent_run_id = CAST(:rid AS uuid)",
                       "idempotency_key = :key", "member_email = :me",
                       "status = ANY(:open)"):
            assert needed in sql, needed

    def test_the_end_names_the_child_subject_and_the_open_statuses(self) -> None:
        from gateway.routes.projects import agent_runs

        sql = agent_runs._END_CHILDREN_SQL
        assert "parent_run_id = CAST(:rid AS uuid)" in sql and "kind = 'child'" in sql
        assert "status = ANY(:open)" in sql


class TestTheSessionLockRecheck:
    """Hermetic, SW-114c (S8). After the lock, :func:`agent_runs._parent_for_child`
    re-checks that the picked run still carries the caller's session key and
    connection. A pick that a concurrent write made stale is the one 404,
    never the 403 of a run id."""

    @staticmethod
    def _db(row: Any) -> Any:
        class _Db:
            async def execute(self, statement: Any, params: dict) -> Any:
                return SimpleNamespace(fetchone=lambda: row)

        return _Db()

    def _row(self, *, key: str | None, connection: str) -> Any:
        return SimpleNamespace(id=uuid.uuid4(), kind="run", member_email=ALICE,
                               connection_id=connection, session_key=key,
                               status="in_progress", task_id=uuid.uuid4())

    async def test_the_lock_re_checks_the_key_and_the_connection(self) -> None:
        from fastapi import HTTPException
        from gateway.routes.projects import agent_runs

        conn = str(uuid.uuid4())
        user = _in_session(_agent(ALICE, str(uuid.uuid4()), conn, R8_VIA), "K" * 22)
        stale = (self._row(key="other-key", connection=conn),
                 self._row(key=None, connection=conn),
                 self._row(key="K" * 22, connection=str(uuid.uuid4())))
        for row in stale:
            with pytest.raises(HTTPException) as caught:
                await agent_runs._parent_for_child(self._db(row), user, str(row.id),
                                                   start=False, session="K" * 22)
            assert caught.value.status_code == 404, row
            assert caught.value.detail == _REFUSED
        good = self._row(key="K" * 22, connection=conn)
        assert await agent_runs._parent_for_child(
            self._db(good), user, str(good.id), start=False, session="K" * 22) is good
        # With a run id (no session), the key of the run is not read.
        assert await agent_runs._parent_for_child(
            self._db(stale[0]), user, str(stale[0].id), start=False) is stale[0]

    async def test_the_session_of_a_write_and_its_lock(self) -> None:
        """S17, S15. :func:`agent_runs._child_session` takes the key of the
        word from the caller, and the key of a run id from the named run,
        never from the caller (review P1-1). A run with no key sends only
        the read and takes no lock. :func:`agent_runs._parent_session` drops
        a key that the locked parent no longer carries."""
        from gateway.routes.projects import agent_runs

        def db(key: str | None, sent: list[dict]) -> Any:
            class _Db:
                async def execute(self, statement: Any, params: dict) -> Any:
                    sent.append(params)
                    return SimpleNamespace(scalar=lambda: key)

            return _Db()

        conn, run = str(uuid.uuid4()), str(uuid.uuid4())
        caller = _in_session(_agent(ALICE, str(uuid.uuid4()), conn, R8_VIA), "C" * 22)
        by_id = agent_runs._ChildTarget(run, None)
        sent: list[dict] = []
        assert await agent_runs._child_session(db(None, sent), caller, by_id) is None
        assert sent == [{"rid": run}]
        sent = []
        assert await agent_runs._child_session(db("R" * 22, sent), caller, by_id) == "R" * 22
        assert sent == [{"rid": run}, {"cid": conn, "sk": "R" * 22}]
        sent = []
        word = agent_runs._ChildTarget(None, "C" * 22)
        assert await agent_runs._child_session(db(None, sent), caller, word) == "C" * 22
        assert sent == [{"cid": conn, "sk": "C" * 22}]
        assert agent_runs._parent_session(SimpleNamespace(session_key="R" * 22),
                                          "R" * 22) == "R" * 22
        for key in (None, "X" * 22):
            assert agent_runs._parent_session(SimpleNamespace(session_key=key),
                                              "R" * 22) is None
        assert agent_runs._parent_session(SimpleNamespace(session_key=None), None) is None


# ═══════════════════════════════════════════════════════════════════════════
# EA-3c-5 (task 4159, spec §12.5a, metorite-78): the fallback of SW-114c reads
# the key of each 2026-07-28 carrier, through the REAL edge (R8)
#
# Mutations (R7), each red here. M is ``agent_edge/mcp.py``.
#
# * E1. M ``_carried_session``: drop the header. The call of terminal A
#   signs no key, so the fallback is the one 404.
# * E2. M ``_carried_session``: never read the handle. The same for B.
# * S1 above (``_SESSION_RUN_SQL`` with no ``session_key``): B's child goes
#   under the newer run of the connection, A's run.
# ═══════════════════════════════════════════════════════════════════════════

from tests.unit.test_agent_run_exclusive import EDGE_KEY, edge_2026, edge_claim  # noqa: E402


@_DB_GATE
class TestTheSessionRunOf2026Carriers:

    async def test_no_run_id_takes_the_run_of_the_carrier_key(self, w, monkeypatch):
        """Terminal A sends the header ``Metorite-Session``, and terminal B an
        ``open_session`` handle, on ONE connection. B claims after A, so B's
        run is newer. Each ``report_subagent`` with no ``run_id`` goes under
        the run of its own carrier key, never under the sibling's run."""
        from acb_auth import agent_signing

        key_a = "TerminalA_2026-sw114c_"
        async with edge_2026(w, monkeypatch, w.alice) as call:
            handle = (await call("open_session", {}))["structuredContent"]["session"]
            key_b = agent_signing.read_mcp_session(handle, w.conn_alice, [EDGE_KEY])
            claimed_a = await edge_claim(call, _fresh(w), header=key_a)
            claimed_b = await edge_claim(call, _fresh(w), session=handle)
            run_a = claimed_a["structuredContent"]["agent_run_id"]
            run_b = claimed_b["structuredContent"]["agent_run_id"]
            by_a = await call("report_subagent", {"agent_id": "c2026-a", "event": "start",
                                                  "agent_type": "verifier"}, header=key_a)
            by_b = await call("report_subagent", {"agent_id": "c2026-b", "event": "start",
                                                  "agent_type": "verifier",
                                                  "session": handle})
        assert by_a["isError"] is False, by_a
        assert by_b["isError"] is False, by_b
        assert run_a and run_b and run_a != run_b
        assert [r.idempotency_key for r in _child_rows(w, run_a)] == [f"child:{run_a}:c2026-a"]
        assert [r.idempotency_key for r in _child_rows(w, run_b)] == [f"child:{run_b}:c2026-b"]
        keys = {str(r.id): r.session_key for r in _rows(
            w.p, "SELECT id, session_key FROM pm_agent_runs WHERE id = ANY(CAST(:i AS uuid[]))",
            i=[run_a, run_b])}
        assert keys == {run_a: key_a, run_b: key_b}


# ═══════════════════════════════════════════════════════════════════════════
# Task 5005: a child of a dead connection writes no row
# ═══════════════════════════════════════════════════════════════════════════


def _kill(w: Any, cid: str, how: str) -> None:
    """Revoke the connection *cid*, or move its expiry into the past. The
    write commits at once in a session of its own, as a revoke from the
    Agent Access page would. The copy of task 4996 (``test_mcp_edge_claim``)."""
    change = ("revoked_at = now()" if how == "revoked"
              else "expires_at = now() - interval '1 hour'")
    with w.p.admin_engine.begin() as c:
        c.execute(text("SET LOCAL lock_timeout = '5s'"))
        c.execute(text(f"UPDATE agent_connection SET {change} WHERE id = CAST(:c AS uuid)"),
                  {"c": cid})


def _activities(w: Any, run_id: str) -> int:
    return len(_rows(w.p, "SELECT id FROM pm_agent_run_activities"
                          " WHERE run_id = CAST(:r AS uuid)", r=run_id))


async def _job(call: Any, user: Any, parent: str, job_id: str,
               state: str = "running") -> Any:
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs",
                      {"job_id": job_id, "kind": "github_action", "name": "pr-check",
                       "state": state})


_SIGNED_OUT = "Authentication required"


@_DB_GATE
class TestAChildOfADeadConnection:
    """Task 5005. The sign-in reads the connection live, but a revoke can
    commit after that read. Then a start of a sub-agent or the first report
    of a job must answer the 401 of branch 0 and write nothing: no child
    row, and no change to the parent or its activity.

    Each test forces the order: it wraps one step of the route and kills
    the connection there, in a session that commits at once. "Before" kills
    it before the route's own checks. "After" kills it at the clock read
    that comes after every check and right before the insert.

    The mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

    * O-M5005a. ``G`` ``_check_open_parent``: no call of
      ``_refuse_dead_connection``. The insert writes no row, and the check
      after the insert answers the 401, so the "before" tests stay green.
      ``test_a_replayed_start_of_a_dead_connection_gets_the_401`` (200) and
      ``test_a_job_of_a_dead_connection_at_the_cap_gets_the_401`` (429).
    * O-M5005b. ``G`` ``_INSERT_CHILD_SQL``: no live arm, a ``WHERE true``.
      ``test_a_revoke_after_the_checks_writes_no_child`` and
      ``test_a_revoke_after_the_checks_writes_no_job`` (201).
    * O-M5005c. ``G`` ``start_child_run`` and ``report_job``: no check of
      the connection after an insert that wrote no row. The same two tests
      (409 ``CHILD_KEY_USED`` and ``JOB_KEY_USED``).
    """

    async def _parent(self, w: Any, name: str) -> tuple[str, Any, str]:
        """A fresh live connection of Alice, its user, and an open run of it
        on a fresh task. Each test kills its own connection, so no other
        test loses the shared one."""
        cid = _connection(w.p, w.org, ALICE, CLIENT_ID, f"Claude Code {name}")
        user = _agent(ALICE, w.org, cid, R8_VIA)
        async with _session(w.p) as call:
            parent = await _claim(call, user, _fresh(w))
        return cid, user, parent

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_dead_connection_before_the_checks_writes_no_child(
            self, w, monkeypatch, how):
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"before-{how}")
        acts = _activities(w, parent)
        real = agent_runs._child_session

        async def kill_then_session(db, caller, target):
            _kill(w, cid, how)
            return await real(db, caller, target)

        monkeypatch.setattr(agent_runs, "_child_session", kill_then_session)
        async with _session(w.p) as call:
            made = await _child(call, user, parent)
        assert made.status_code == 401, made.text
        assert made.json()["detail"] == _SIGNED_OUT
        assert _child_rows(w, parent) == []
        assert _status(w, parent) == "in_progress"
        assert _activities(w, parent) == acts

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_revoke_after_the_checks_writes_no_child(self, w, monkeypatch, how):
        """The connection is live at every check, and dies right before the
        insert. The insert's live arm writes no row, and the route answers
        the 401, not the 409 of a used key."""
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"after-{how}")
        acts = _activities(w, parent)
        real = agent_runs._clock

        async def kill_then_clock(db):
            _kill(w, cid, how)
            return await real(db)

        monkeypatch.setattr(agent_runs, "_clock", kill_then_clock)
        async with _session(w.p) as call:
            made = await _child(call, user, parent)
        assert made.status_code == 401, made.text
        assert made.json()["detail"] == _SIGNED_OUT
        assert _child_rows(w, parent) == []
        assert _status(w, parent) == "in_progress"
        assert _activities(w, parent) == acts

    async def test_a_replayed_start_of_a_dead_connection_gets_the_401(self, w):
        """The first start wrote the child. The connection then dies, and a
        replay of the same ``agent_id`` gets the 401, not the first child.
        The child stays as it was."""
        cid, user, parent = await self._parent(w, "replay")
        async with _session(w.p) as call:
            first = await _child(call, user, parent, agent_id="sub-dead-replay")
            assert first.status_code == 201, first.text
            _kill(w, cid, "revoked")
            again = await _child(call, user, parent, agent_id="sub-dead-replay")
        assert again.status_code == 401, again.text
        assert again.json()["detail"] == _SIGNED_OUT
        [row] = _child_rows(w, parent)
        assert (str(row.id), row.status) == (first.json()["run"]["id"], "in_progress")

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_job_of_a_dead_connection_before_the_checks_writes_nothing(
            self, w, monkeypatch, how):
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"job-before-{how}")
        acts = _activities(w, parent)
        real = agent_runs._parent_for_child

        async def kill_then_parent(db, caller, parent_id, **kw):
            _kill(w, cid, how)
            return await real(db, caller, parent_id, **kw)

        monkeypatch.setattr(agent_runs, "_parent_for_child", kill_then_parent)
        async with _session(w.p) as call:
            made = await _job(call, user, parent, "dead-job-before")
        assert made.status_code == 401, made.text
        assert made.json()["detail"] == _SIGNED_OUT
        assert _child_rows(w, parent) == []
        assert _status(w, parent) == "in_progress"
        assert _activities(w, parent) == acts

    async def test_a_revoke_after_the_checks_writes_no_job(self, w, monkeypatch):
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, "job-after")
        acts = _activities(w, parent)
        real = agent_runs._clock

        async def kill_then_clock(db):
            _kill(w, cid, "revoked")
            return await real(db)

        monkeypatch.setattr(agent_runs, "_clock", kill_then_clock)
        async with _session(w.p) as call:
            made = await _job(call, user, parent, "dead-job-after")
        assert made.status_code == 401, made.text
        assert made.json()["detail"] == _SIGNED_OUT
        assert _child_rows(w, parent) == []
        assert _status(w, parent) == "in_progress"
        assert _activities(w, parent) == acts

    async def test_a_job_of_a_dead_connection_at_the_cap_gets_the_401(self, w):
        """The parent holds 20 open jobs. The connection then dies. A new job
        gets the 401 of a dead connection, not the 429 of the cap."""
        cid, user, parent = await self._parent(w, "job-cap")
        async with _session(w.p) as call:
            for n in range(20):
                made = await _job(call, user, parent, f"cap-{n}")
                assert made.status_code == 201, made.text
            _kill(w, cid, "revoked")
            over = await _job(call, user, parent, "cap-over")
        assert over.status_code == 401, over.text
        assert over.json()["detail"] == _SIGNED_OUT
        assert len(_child_rows(w, parent)) == 20


# ═══════════════════════════════════════════════════════════════════════════
# Task 5008: an update of a dead connection changes no row
# ═══════════════════════════════════════════════════════════════════════════


def _update_snapshot(w: Any, parent: str) -> list[tuple[Any, ...]]:
    """Each child of *parent*, with every column that a move or a stop can
    change. Task 5008 compares it before and after a refused update."""
    return [tuple(r) for r in _rows(
        w.p, "SELECT id, status, started_at, ended_at, last_activity_at,"
             " last_agent_activity_at, external_link, review_verdict, review_round,"
             " review_pr, waiting_on, waiting_until, waiting_ref_kind,"
             " waiting_ref_target FROM pm_agent_runs"
             " WHERE parent_run_id = CAST(:parent AS uuid) ORDER BY created_at",
        parent=parent)]


async def _review(call: Any, user: Any, parent: str, job_id: str, state: str,
                  **record: Any) -> Any:
    """One report of a review job, with the review record in *record*."""
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs",
                      {"job_id": job_id, "kind": "review", "name": "verifier",
                       "state": state, **record})


@_DB_GATE
class TestAnUpdateOfADeadConnection:
    """Task 5008. The sign-in reads the connection live, but a revoke can
    commit after that read. Then a move of a job, a replay of a job and a
    stop of a sub-agent must answer the 401 of branch 0. Each one changes no
    row: not the status, the times, the link, the review record or the
    activity. A replay of a job agrees with a replayed start of a sub-agent.

    Each test forces the order, as :class:`TestAChildOfADeadConnection`
    does. "Before" kills the connection before the route's own checks.
    "After" kills it at the clock read that comes after every check and
    right before the UPDATE.

    The mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

    * O-M5008a. ``G`` ``report_job``: no call of ``_refuse_dead_connection``
      before a move or a replay. The UPDATE's live arm and the re-check
      still give the 401 for a move.
      ``test_a_replayed_job_of_a_dead_connection_gets_the_401[queued]`` (200).
    * O-M5008b. ``G`` ``_MOVE_JOB_SQL``: no live arm, a ``WHERE true``.
      ``test_a_move_of_a_dead_connection_after_the_checks_changes_nothing``
      (200, ``moved`` true).
    * O-M5008c. ``G`` ``report_job``: no re-check after a move that changed
      no row. The same test (200, ``moved`` false).
    * O-M5008d. ``G`` ``_stop_child``: no call of ``_refuse_dead_connection``
      before the stop. No test fails alone: each stop runs the UPDATE, and
      its live arm and the re-check of ``_stop_under`` are a second wall.
      The two "before" tests of the stop pin the answer.
    * O-M5008e. ``G`` ``_STOP_CHILD_SQL``: no live arm, a ``WHERE true``.
      ``test_a_stop_of_a_dead_connection_after_the_checks_ends_nothing``
      (200, ``ended`` true).
    * O-M5008f. ``G`` ``_stop_under``: no re-check after a stop that ended
      no row. The same test (200, ``ended`` false).
    * O-M5008g. ``G`` ``report_job``: the re-check refuses a live caller too.
      ``test_a_live_report_that_is_not_forward_keeps_the_200`` (401).
    """

    async def _parent(self, w: Any, name: str) -> tuple[str, Any, str]:
        """A fresh live connection of Alice, its user, and an open run of it
        on a fresh task. Each test kills its own connection."""
        cid = _connection(w.p, w.org, ALICE, CLIENT_ID, f"Claude Code {name}")
        user = _agent(ALICE, w.org, cid, R8_VIA)
        async with _session(w.p) as call:
            parent = await _claim(call, user, _fresh(w))
        return cid, user, parent

    def _refused(self, w: Any, answer: Any, parent: str, rows: list[Any],
                 acts: int) -> None:
        assert answer.status_code == 401, answer.text
        assert answer.json()["detail"] == _SIGNED_OUT
        assert _update_snapshot(w, parent) == rows
        assert _status(w, parent) == "in_progress"
        assert _activities(w, parent) == acts

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_move_of_a_dead_connection_before_the_checks_changes_nothing(
            self, w, monkeypatch, how):
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"move-before-{how}")
        async with _session(w.p) as call:
            first = await _job(call, user, parent, "move-before", "running")
        assert first.status_code == 201, first.text
        rows, acts = _update_snapshot(w, parent), _activities(w, parent)
        real = agent_runs._parent_for_child

        async def kill_then_parent(db, caller, parent_id, **kw):
            _kill(w, cid, how)
            return await real(db, caller, parent_id, **kw)

        monkeypatch.setattr(agent_runs, "_parent_for_child", kill_then_parent)
        async with _session(w.p) as call:
            moved = await _job(call, user, parent, "move-before", "passed")
        self._refused(w, moved, parent, rows, acts)

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_move_of_a_dead_connection_after_the_checks_changes_nothing(
            self, w, monkeypatch, how):
        """The connection is live at every check, and dies right before the
        UPDATE. The live arm of the UPDATE changes no row, and the route
        answers the 401, not the old row with ``moved`` false. The review
        record stays empty."""
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"move-after-{how}")
        async with _session(w.p) as call:
            first = await _review(call, user, parent, "move-after", "running")
        assert first.status_code == 201, first.text
        rows, acts = _update_snapshot(w, parent), _activities(w, parent)
        real = agent_runs._clock

        async def kill_then_clock(db):
            _kill(w, cid, how)
            return await real(db)

        monkeypatch.setattr(agent_runs, "_clock", kill_then_clock)
        async with _session(w.p) as call:
            moved = await _review(call, user, parent, "move-after", "passed",
                                  verdict="approve", round=1, pr="acme/app#5008")
        self._refused(w, moved, parent, rows, acts)

    @pytest.mark.parametrize("state", ["queued", "passed"])
    async def test_a_replayed_job_of_a_dead_connection_gets_the_401(self, w, state):
        """The first report wrote the job. The connection then dies, and a
        replay of the same state gets the 401, as a replayed start of a
        sub-agent does. ``queued`` reaches no UPDATE. ``passed`` reaches the
        UPDATE of a job that already ended."""
        cid, user, parent = await self._parent(w, f"replay-{state}")
        async with _session(w.p) as call:
            first = await _job(call, user, parent, f"replay-{state}", state)
            assert first.status_code == 201, first.text
            rows, acts = _update_snapshot(w, parent), _activities(w, parent)
            _kill(w, cid, "revoked")
            again = await _job(call, user, parent, f"replay-{state}", state)
        self._refused(w, again, parent, rows, acts)

    async def test_a_live_report_that_is_not_forward_keeps_the_200(self, w):
        """A live caller keeps the answer of SW-116: a report of a lower
        state changes nothing, and answers the row with ``moved`` false."""
        _cid, user, parent = await self._parent(w, "live-back")
        async with _session(w.p) as call:
            first = await _job(call, user, parent, "live-back", "passed")
            assert first.status_code == 201, first.text
            rows = _update_snapshot(w, parent)
            back = await _job(call, user, parent, "live-back", "running")
        assert back.status_code == 200, back.text
        assert back.json()["moved"] is False
        assert back.json()["run"]["status"] == "completed"
        assert _update_snapshot(w, parent) == rows

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_stop_of_a_dead_connection_before_the_checks_ends_nothing(
            self, w, monkeypatch, how):
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"stop-before-{how}")
        async with _session(w.p) as call:
            first = await _child(call, user, parent, agent_id="sub-stop-before")
        assert first.status_code == 201, first.text
        rows, acts = _update_snapshot(w, parent), _activities(w, parent)
        real = agent_runs._child_session

        async def kill_then_session(db, caller, target):
            _kill(w, cid, how)
            return await real(db, caller, target)

        monkeypatch.setattr(agent_runs, "_child_session", kill_then_session)
        async with _session(w.p) as call:
            stopped = await _stop(call, user, parent, "sub-stop-before")
        self._refused(w, stopped, parent, rows, acts)
        assert [r.status for r in _child_rows(w, parent)] == ["in_progress"]

    @pytest.mark.parametrize("how", ["revoked", "expired"])
    async def test_a_stop_of_a_dead_connection_after_the_checks_ends_nothing(
            self, w, monkeypatch, how):
        """The connection is live at every check, and dies right before the
        UPDATE. The live arm ends no child, and the route answers the 401,
        not ``ended`` false."""
        from gateway.routes.projects import agent_runs

        cid, user, parent = await self._parent(w, f"stop-after-{how}")
        async with _session(w.p) as call:
            first = await _child(call, user, parent, agent_id="sub-stop-after")
        assert first.status_code == 201, first.text
        rows, acts = _update_snapshot(w, parent), _activities(w, parent)
        real = agent_runs._clock

        async def kill_then_clock(db):
            _kill(w, cid, how)
            return await real(db)

        monkeypatch.setattr(agent_runs, "_clock", kill_then_clock)
        async with _session(w.p) as call:
            stopped = await _stop(call, user, parent, "sub-stop-after")
        self._refused(w, stopped, parent, rows, acts)
        assert [r.status for r in _child_rows(w, parent)] == ["in_progress"]
