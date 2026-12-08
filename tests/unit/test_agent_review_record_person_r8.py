"""WS-SF SF-10c — a review record from a person (R8).

Spec: ``project-docs/specs/software_factory.md`` §5.3, "A record from a person
(SF-10c)". The owner chose option A on 2026-12-06 (answer 3fdf2257).

A signed-in member, a person session with no agent connection, records one
review verdict as a job under an open task run of that same member. The write
goes through the one writer of SF-10 (``report_job``) to the same row: no new
table, no new column, no new route. It is dark behind
``AGENT_PERSON_REVIEW_ORGS`` and ``AGENT_MAP_ORGS``.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_review_record_person_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

* P1. ``G`` ``report_job``: drop the person flag check.
  ``test_the_person_flag_off_is_the_one_404_before_any_read``.
* P2. ``G`` ``report_job``: skip ``_check_open_parent`` for a person's first
  report. ``test_a_run_that_ended_takes_no_record``.
* P7. ``G`` ``_parent_for_child``: drop the member test.
  ``test_a_run_of_another_member_is_the_one_404``.
* P8. ``G`` ``_parent_for_child``: drop the task check of a person with
  ``start`` false.
  ``test_a_person_who_lost_the_task_gets_the_one_404_for_each_key``.
* P3. ``G`` ``report_job``: drop the kind check of a person.
  ``test_a_person_reports_only_a_review_record``.
* P4. ``G`` ``report_job``: let a person move an open job.
  ``test_a_person_never_moves_an_open_job_of_the_agent``.
* P5. ``G`` ``report_job``: bind the client stamp as ``started_by`` of a
  person. ``test_a_member_records_each_verdict_under_the_own_run``.
* P6. ``G`` ``report_job``: bind no connection on a person's row.
  ``test_a_member_records_each_verdict_under_the_own_run``.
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

ALICE = "sf10c-alice@review.test"     # the run's member, org A
BOB = "sf10c-bob@review.test"         # another member of org A
OTHER = "sf10c-other@review.test"     # a member of org B

_REFUSED = "No open run of yours holds a task with that id."
_PERSON_REFUSED_START = "Only an agent reports a job"
_OPEN_JOB = "That job_id is an open job of your agent."
PR = "acme/app#12"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Person")
        _member_row(c, org, BOB, "Bob Person")
        _member_row(c, org_b, OTHER, "Other Person")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.alice_person = _person(ALICE, org)
    ns.conn_bob = _connection(promoted, org, BOB, CLIENT_ID, "Claude Code")
    ns.bob = _agent(BOB, org, ns.conn_bob, R8_VIA)
    ns.bob_person = _person(BOB, org)
    ns.other_person = _person(OTHER, org_b)
    # A person who sees only the tasks that the person is on (no org read).
    ns.alice_narrow = _person(ALICE, org, sees_all=False)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The person arm is dark behind its own flag and the map flag, so each
    test runs with both on for every org. A test of the dark route turns one
    off."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_runs_enabled", True)
    monkeypatch.setattr(settings, "agent_map_orgs", "*")
    monkeypatch.setattr(settings, "agents_view_orgs", "*")
    monkeypatch.setattr(settings, "agent_person_review_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(190_000, 200_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _claim(call: Any, w: Any, user: Any, org: str | None = None,
                 owner: str = ALICE) -> str:
    task = _seed_task(w.p, org or w.org, owner, n=next(_numbers))
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", None)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["agent_run_id"])


async def _report(call: Any, user: Any, parent: str, job_id: str, state: str, *,
                  kind: str = "review", name: str = "my review", **extra: Any) -> Any:
    body = {"job_id": job_id, "kind": kind, "name": name, "state": state, **extra}
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs", body)


def _record(verdict: str = "approve", number: int = 1, pr: str = PR) -> dict[str, Any]:
    return {"verdict": verdict, "round": number, "pr": pr}


_STATE = {"approve": "passed", "changes": "failed", "block": "failed"}


def _jobs(w: Any, parent: str | None = None) -> list[Any]:
    where = "parent_run_id = CAST(:parent AS uuid)" if parent else "kind = 'child'"
    return _rows(w.p, "SELECT idempotency_key, status, job_kind, review_verdict,"
                      " review_round, review_pr, ended_at, organization_id,"
                      " member_email, connection_id, client_via, started_by"
                      f" FROM pm_agent_runs WHERE {where}"
                      " ORDER BY created_at, id", parent=parent)


def _stored(row: Any) -> tuple[Any, ...]:
    return (row.review_verdict, row.review_round, row.review_pr)


def _parent_row(w: Any, parent: str) -> Any:
    [row] = _rows(w.p, "SELECT member_email, connection_id, client_via, status"
                       " FROM pm_agent_runs WHERE id = CAST(:i AS uuid)", i=parent)
    return row


@_DB_GATE
class TestTheMemberRecords:

    async def test_a_member_records_each_verdict_under_the_own_run(self, w):
        """P5, P6. The member's agent holds the run. The member records three
        rounds from a person session. The row is the SF-10 row: the member,
        the connection and the stamp of the parent, and the member as
        ``started_by``, so the row tells a person record from an agent's."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            made = [await _report(call, w.alice_person, parent, f"r{n}", _STATE[v],
                                  **_record(v, n))
                    for n, v in ((1, "changes"), (2, "block"), (3, "approve"))]
        for answer in made:
            assert answer.status_code == 201, answer.text
            assert answer.json()["created"] is True
        assert made[2].json()["run"]["review_verdict"] == "approve"
        own = _parent_row(w, parent)
        rows = _jobs(w, parent)
        assert [_stored(r) for r in rows] == [
            ("changes", 1, PR), ("block", 2, PR), ("approve", 3, PR)]
        assert [r.status for r in rows] == ["failed", "failed", "completed"]
        for row in rows:
            assert row.job_kind == "review" and row.ended_at is not None
            assert row.member_email == ALICE
            assert str(row.connection_id) == str(own.connection_id)
            assert row.client_via == own.client_via
            assert row.started_by == ALICE
            assert str(row.organization_id) == w.org

    async def test_the_review_read_sees_a_person_record(self, w):
        """The SF-10b read counts a person record as it counts an agent's."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            made = await _report(call, w.alice_person, parent, "r1", "failed",
                                 **_record("changes", 1))
            assert made.status_code == 201, made.text
            read = await call(w.alice_person, "GET",
                              "/projects/agents/overview?shape=reviews&pr=acme/app%2312",
                              None)
        assert read.status_code == 200, read.text
        [entry] = read.json()["prs"]
        assert entry["pr"] == PR and entry["verdict"] == "changes"
        assert entry["first_pass"] is False
        assert [(r["round"], r["verdict"], r["run_id"]) for r in entry["rounds"]] == [
            (1, "changes", parent)]

    async def test_a_member_records_under_a_run_that_the_member_queued(self, w):
        """A run that the member started from the app (status ``created``)
        is an open run of the member too."""
        task = _seed_task(w.p, w.org, ALICE, n=next(_numbers))
        async with _session(w.p) as call:
            start = await call(w.alice_person, "POST", f"/projects/tasks/{task}/agent-runs",
                               {"connection_id": w.conn_alice, "body": "Review the PR."})
            assert start.status_code == 201, start.text
            parent = start.json()["run"]["id"]
            made = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
        assert made.status_code == 201, made.text
        [row] = _jobs(w, parent)
        assert (_stored(row), row.started_by) == (("approve", 1, PR), ALICE)

    async def test_a_repeat_of_the_same_job_id_changes_nothing(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            first = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
            [before] = _jobs(w, parent)
            again = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
            other = await _report(call, w.alice_person, parent, "r1", "failed",
                                  **_record("block", 2, "acme/app#99"))
        assert first.status_code == 201, first.text
        for answer in (again, other):
            assert answer.status_code == 200, answer.text
            assert answer.json()["created"] is False and answer.json()["moved"] is False
            assert answer.json()["run"]["review_verdict"] == "approve"
        assert _jobs(w, parent) == [before]


@_DB_GATE
class TestTheRefusals:

    async def test_a_run_of_another_member_is_the_one_404(self, w):
        """Bob is a member of the same org. The run of Alice is not his."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            bob_own = await _claim(call, w, _in_session(w.bob, _key()), owner=BOB)
            bob = await _report(call, w.bob_person, parent, "b", "passed", **_record())
            unknown = await _report(call, w.bob_person, str(uuid.uuid4()), "b", "passed",
                                    **_record())
        assert bob.status_code == 404 and bob.json() == {"detail": _REFUSED}
        assert bob.content == unknown.content
        assert _jobs(w, parent) == [] and _jobs(w, bob_own) == []

    async def test_a_member_of_another_org_is_the_one_404(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            other = await _report(call, w.other_person, parent, "o", "passed", **_record())
        assert other.status_code == 404 and other.json() == {"detail": _REFUSED}
        assert _jobs(w) == []

    async def test_a_run_that_ended_takes_no_record(self, w):
        """P2. A person with no open run gets the one 404 and writes nothing."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            late = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
        assert late.status_code == 404 and late.json() == {"detail": _REFUSED}
        assert _jobs(w) == []

    @pytest.mark.parametrize(("kind", "state", "extra", "detail"), [
        ("github_action", "running", {}, _PERSON_REFUSED_START),
        ("ci_local", "passed", {}, _PERSON_REFUSED_START),
        ("merge_queue", "queued", {}, _PERSON_REFUSED_START),
        ("release", "failed", {}, _PERSON_REFUSED_START),
        ("review", "passed", {}, _PERSON_REFUSED_START),
        ("review", "running", {}, _PERSON_REFUSED_START),
        ("review", "passed", {"verdict": "approve", "round": 1}, _PERSON_REFUSED_START),
        ("ci_local", "passed", _record(), _PERSON_REFUSED_START),
        ("account_switch", "passed",
         {"box": "box-1", "to_account": "a***@example.com", "test": "passed"},
         _PERSON_REFUSED_START),
        ("review", "running", _record(), "verdict, round and pr come together"),
        ("review", "failed", _record("approve"), "approve goes with state passed"),
    ])
    async def test_a_person_reports_only_a_review_record(self, w, kind, state, extra,
                                                         detail):
        """P3. A plain job, a review with no record or a part of one, a record
        on another kind and an account switch are each 422, and write
        nothing."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, w.alice_person, parent, "j", state, kind=kind,
                                   **extra)
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"].startswith(detail), answer.text
        assert _jobs(w) == []

    async def test_a_person_starts_and_stops_no_sub_agent(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            sub = await call(session, "POST", f"/projects/agent-runs/{parent}/children",
                             {"agent_id": "s1", "agent_label": "reviewer"})
            assert sub.status_code == 201, sub.text
            start = await call(w.alice_person, "POST",
                               f"/projects/agent-runs/{parent}/children",
                               {"agent_id": "s2", "agent_label": "reviewer"})
            stop = await call(w.alice_person, "POST",
                              f"/projects/agent-runs/{parent}/children",
                              {"agent_id": "s1", "event": "stop"})
        assert start.status_code == 422 and stop.status_code == 422, stop.text
        assert [r.status for r in _jobs(w, parent)] == ["in_progress"]

    @pytest.mark.parametrize("field", [
        {"member_email": BOB}, {"connection_id": str(uuid.uuid4())},
        {"organization_id": str(uuid.uuid4())}, {"client_via": "mcp:x:y"},
        {"started_by": BOB}, {"parent_run_id": str(uuid.uuid4())},
    ])
    async def test_a_body_that_names_a_member_or_a_connection_is_422(self, w, field):
        """R5. The member, the connection and the tenant come from the session
        and the parent row, never from the body."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, w.alice_person, parent, "r1", "passed",
                                   **_record(), **field)
        assert answer.status_code == 422, answer.text
        assert _jobs(w) == []

    async def test_a_person_who_lost_the_task_gets_the_one_404_for_each_key(self, w):
        """P8 (verifier P2-1). The run is the member's own, but the member no
        longer sees its task. An old key of any kind, the key of an open job
        and a new key all give the one 404 of an unknown run. The answer
        holds no row, no stored kind and no 409, and nothing is written."""
        task = _seed_task(w.p, w.org, BOB, n=next(_numbers), assignee=ALICE)
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            claim = await call(session, "POST", f"/projects/tasks/{task}/claim", None)
            assert claim.status_code == 200, claim.text
            parent = str(claim.json()["agent_run_id"])
            for job, state, kind, extra in (
                    ("e", "passed", "review", _record()),
                    ("c", "passed", "ci_local", {}),
                    ("o", "running", "review", {})):
                made = await _report(call, session, parent, job, state, kind=kind, **extra)
                assert made.status_code == 201, made.text
            seen = await call(w.alice_narrow, "GET", f"/projects/tasks/{task}", None)
            assert seen.status_code == 200, seen.text
            with w.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM pm_task_assignees"
                               " WHERE task_id = CAST(:t AS uuid)"), {"t": task})
            hidden = await call(w.alice_narrow, "GET", f"/projects/tasks/{task}", None)
            before = _jobs(w, parent)
            unknown = await _report(call, w.alice_narrow, str(uuid.uuid4()), "x", "passed",
                                    **_record())
            answers = [await _report(call, w.alice_narrow, parent, job, "failed",
                                     **_record("changes", 2))
                       for job in ("e", "c", "o", "new")]
        assert hidden.status_code == 404, hidden.text
        assert unknown.status_code == 404 and unknown.json() == {"detail": _REFUSED}
        for answer in answers:
            assert answer.status_code == 404, answer.text
            assert answer.content == unknown.content
        assert _jobs(w, parent) == before


@_DB_GATE
class TestThePersonAndTheAgent:

    async def test_a_person_never_moves_an_open_job_of_the_agent(self, w):
        """P4. A person's record is born final, so an open job is always the
        agent's. A person report on its key is 409 and changes nothing. The
        agent then ends its own job with its own record."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            assert (await _report(call, session, parent, "j", "running")).status_code == 201
            [before] = _jobs(w, parent)
            person = await _report(call, w.alice_person, parent, "j", "failed",
                                   **_record("block"))
            [still] = _jobs(w, parent)
            agent = await _report(call, session, parent, "j", "passed", **_record())
        assert person.status_code == 409 and person.json() == {"detail": _OPEN_JOB}
        assert still == before and _stored(still) == (None, None, None)
        assert agent.status_code == 200 and agent.json()["moved"] is True, agent.text
        [row] = _jobs(w, parent)
        assert (_stored(row), row.started_by) == (("approve", 1, PR), before.started_by)
        assert row.started_by != ALICE

    async def test_a_person_never_changes_an_ended_job_of_the_agent(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "j", "passed", **_record())
            [before] = _jobs(w, parent)
            person = await _report(call, w.alice_person, parent, "j", "failed",
                                   **_record("changes", 2))
        assert person.status_code == 200 and person.json()["moved"] is False, person.text
        assert _jobs(w, parent) == [before]

    async def test_the_agent_never_changes_a_person_record(self, w):
        """A person's record ended at its first report, so a later report of
        the agent on the same key moves nothing (the rank rule of SW-116)."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, w.alice_person, parent, "p", "passed", **_record())
            [before] = _jobs(w, parent)
            answers = [
                await _report(call, session, parent, "p", "failed", **_record("block", 2)),
                await _report(call, session, parent, "p", "running"),
                await _report(call, session, parent, "p", "passed"),
            ]
        for answer in answers:
            assert answer.status_code == 200 and answer.json()["moved"] is False, answer.text
        assert _jobs(w, parent) == [before]
        assert before.started_by == ALICE

    async def test_a_record_never_changes_after_the_parent_ended(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, w.alice_person, parent, "p", "passed", **_record())
            [before] = _jobs(w, parent)
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            again = await _report(call, w.alice_person, parent, "p", "failed",
                                  **_record("block"))
        assert again.status_code == 200 and again.json()["moved"] is False
        assert _jobs(w, parent) == [before]


@_DB_GATE
class TestTheDarkArm:

    async def test_the_person_flag_off_is_the_one_404_before_any_read(
            self, w, monkeypatch):
        """P1. Off, a person gets the one 404 of an unknown run, before any
        read, lock or write. The agent arm does not change."""
        from gateway.routes.projects import agent_runs

        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            unknown = await _report(call, session, str(uuid.uuid4()), "x", "running")
            monkeypatch.setattr(get_settings(), "agent_person_review_orgs", "")
            off = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
            plain = await _report(call, w.alice_person, parent, "r2", "running",
                                  kind="ci_local")
            agent = await _report(call, session, parent, "a1", "passed", **_record())
            # No read: a session of the tenant would fail the call.

            def _no_session() -> Any:
                raise AssertionError("the dark person arm opened a tenant session")

            monkeypatch.setattr(agent_runs, "_tenant_session", _no_session)
            blind = await _report(call, w.alice_person, parent, "r3", "passed", **_record())
        assert unknown.status_code == 404
        for answer in (off, plain, blind):
            assert answer.status_code == 404, answer.text
            assert answer.content == unknown.content
        assert agent.status_code == 201, agent.text
        assert [r.started_by != ALICE for r in _jobs(w, parent)] == [True]

    async def test_the_map_flag_off_is_the_one_404_for_a_person_too(self, w, monkeypatch):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
            off = await _report(call, w.alice_person, parent, "r1", "passed", **_record())
        assert off.status_code == 404 and off.json() == {"detail": _REFUSED}
        assert _jobs(w) == []


class TestTheFlag:
    """Hermetic: the one reader of the flag and its default."""

    def test_the_flag_is_off_by_default(self) -> None:
        from acb_common.flag_registry import FlagRegistry

        assert FlagRegistry.model_fields["agent_person_review_orgs"].default == ""

    def test_the_reader_takes_the_org_list(self, monkeypatch) -> None:
        from gateway.routes.projects.agent_summary import agent_person_review_allowed

        settings = get_settings()
        monkeypatch.setattr(settings, "agent_person_review_orgs", "")
        assert not agent_person_review_allowed("acme")
        monkeypatch.setattr(settings, "agent_person_review_orgs", " Acme , globex")
        assert agent_person_review_allowed("acme")
        assert not agent_person_review_allowed("initech")
        assert not agent_person_review_allowed(None)
        monkeypatch.setattr(settings, "agent_person_review_orgs", "*")
        assert agent_person_review_allowed("initech")

    def test_the_person_refusal_still_names_the_agent(self) -> None:
        from gateway.routes.projects import agent_runs

        assert agent_runs.JOB_PERSON_REFUSED.startswith(_PERSON_REFUSED_START)
        assert agent_runs.JOB_PERSON_OPEN_JOB == _OPEN_JOB
