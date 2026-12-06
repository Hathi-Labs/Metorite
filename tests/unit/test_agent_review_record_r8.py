"""WS-SF SF-10 — the review-round record (R8).

Spec: ``project-docs/specs/software_factory.md`` §5.3.

A review job (SW-116, ``job_kind = 'review'``) may carry the record of one
review verdict: ``verdict``, ``round`` and ``pr``. The migration
``agent_run_review_record`` adds ``review_verdict``, ``review_round`` and
``review_pr`` to ``pm_agent_runs``. ``report_job`` is the one writer. One job
holds one verdict. With no record, there is no figure.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8). The structural
fence is ``test_agent_label_fence.py`` (``TestTheReviewRecordGrantsNothing``).

Run it on a private database::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_review_record_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``, ``M`` is
the migration.

* V1. ``G`` ``review_record``: accept a part of the three fields.
  ``test_a_part_a_wrong_kind_or_an_open_state_is_422``.
* V2. ``G`` ``review_record``: drop the state mapping.
  ``test_a_verdict_with_the_wrong_state_is_422``.
* V3. ``G`` ``report_job``: drop the stored-kind check on a move.
  ``test_a_record_never_moves_onto_another_kind``.
* V4. ``G`` ``_MOVE_JOB_SQL``: drop the three assignments.
  ``test_an_open_review_job_takes_the_record_when_it_ends``.
* V5. ``G`` ``review_record``: keep the case of ``pr``.
  ``test_each_round_writes_one_record``.
* V6. ``M``: write the review-job CHECK with ``job_kind = 'review'``.
  ``test_the_checks_refuse_a_bad_row``.
"""

from __future__ import annotations

import re
import secrets
from pathlib import Path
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

_REPO = Path(__file__).resolve().parents[2]
_MARK = "ADD COLUMN IF NOT EXISTS review_verdict TEXT NULL"

ALICE = "sf10-alice@review.test"     # the parent's member, org A
OTHER = "sf10-other@review.test"     # a member of org B

_REFUSED = "No open run of yours holds a task with that id."
PR = "acme/app#12"


def _migration() -> Path:
    """Found by CONTENT, never by number (R1)."""
    found = [p for p in (_REPO / "infra" / "postgres").glob("[0-9]*_*.sql")
             if _MARK in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org, org_b = promoted.org_a, promoted.org_b
    ns = SimpleNamespace(p=promoted, org=org, org_b=org_b)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Review")
        _member_row(c, org_b, OTHER, "Other Review")
    ns.conn_alice = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.conn_alice_2 = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.alice = _agent(ALICE, org, ns.conn_alice, R8_VIA)
    ns.alice_2 = _agent(ALICE, org, ns.conn_alice_2, R8_VIA)
    ns.alice_person = _person(ALICE, org)
    ns.conn_other = _connection(promoted, org_b, OTHER, CLIENT_ID, "Claude Code")
    ns.other = _agent(OTHER, org_b, ns.conn_other, R8_VIA)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    """The job writes are dark behind ``AGENT_MAP_ORGS`` (SW-116), so each
    test runs with the flag on for every org."""
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_map_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(180_000, 190_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _claim(call: Any, w: Any, user: Any, org: str | None = None,
                 owner: str = ALICE) -> str:
    task = _seed_task(w.p, org or w.org, owner, n=next(_numbers))
    answer = await call(user, "POST", f"/projects/tasks/{task}/claim", None)
    assert answer.status_code == 200, answer.text
    return str(answer.json()["agent_run_id"])


async def _report(call: Any, user: Any, parent: str, job_id: str, state: str, *,
                  kind: str = "review", name: str = "reviewer", **extra: Any) -> Any:
    body = {"job_id": job_id, "kind": kind, "name": name, "state": state, **extra}
    return await call(user, "POST", f"/projects/agent-runs/{parent}/jobs", body)


def _record(verdict: str = "approve", number: int = 1, pr: str = PR) -> dict[str, Any]:
    return {"verdict": verdict, "round": number, "pr": pr}


def _jobs(w: Any, parent: str) -> list[Any]:
    return _rows(w.p, "SELECT idempotency_key, status, job_kind, review_verdict,"
                      " review_round, review_pr, ended_at, organization_id"
                      " FROM pm_agent_runs WHERE parent_run_id = CAST(:parent AS uuid)"
                      " ORDER BY created_at, id", parent=parent)


def _stored(row: Any) -> tuple[Any, ...]:
    return (row.review_verdict, row.review_round, row.review_pr)


_NONE = (None, None, None)


@_DB_GATE
class TestTheMigration:

    def test_the_columns_and_the_checks(self, w):
        cols = {r.column_name: (r.data_type, r.is_nullable, r.column_default) for r in _rows(
            w.p, "SELECT column_name, data_type, is_nullable, column_default"
                 " FROM information_schema.columns WHERE table_name = 'pm_agent_runs'"
                 " AND column_name LIKE 'review\\_%'")}
        assert cols == {"review_verdict": ("text", "YES", None),
                        "review_round": ("integer", "YES", None),
                        "review_pr": ("text", "YES", None)}
        checks = {r.conname: r.convalidated for r in _rows(
            w.p, "SELECT conname, convalidated FROM pg_constraint"
                 " WHERE conrelid = to_regclass('pm_agent_runs')"
                 " AND conname LIKE 'pm\\_agent\\_runs\\_review\\_%'")}
        assert checks == {name: True for name in (
            "pm_agent_runs_review_verdict_check", "pm_agent_runs_review_round_check",
            "pm_agent_runs_review_pr_check", "pm_agent_runs_review_all_or_none",
            "pm_agent_runs_review_on_review_job")}

    def test_a_second_apply_changes_nothing(self, w):
        sql = _migration().read_text(encoding="utf-8")
        before = _rows(w.p, "SELECT conname FROM pg_constraint WHERE conrelid ="
                            " to_regclass('pm_agent_runs') ORDER BY conname")
        with w.p.admin_engine.connect().execution_options(
                isolation_level="AUTOCOMMIT") as c:
            c.exec_driver_sql(sql.replace("%", "%%"))
        after = _rows(w.p, "SELECT conname FROM pg_constraint WHERE conrelid ="
                           " to_regclass('pm_agent_runs') ORDER BY conname")
        assert after == before

    async def test_the_checks_refuse_a_bad_row(self, w):
        """V6. The database holds each rule of the row without the route."""
        async with _session(w.p) as call:
            session = _in_session(w.alice, _key())
            parent = await _claim(call, w, session)
        [row] = _rows(w.p, "SELECT member_email, client_via FROM pm_agent_runs"
                           " WHERE id = CAST(:i AS uuid)", i=parent)
        insert = text(
            "INSERT INTO pm_agent_runs (organization_id, kind, parent_run_id,"
            " member_email, client_via, status, started_by, job_kind,"
            " review_verdict, review_round, review_pr)"
            " VALUES (CAST(:o AS uuid), 'child', CAST(:p AS uuid), :m, :v,"
            " 'completed', :v, :j, :verdict, :n, :pr)")
        base = {"o": w.org, "p": parent, "m": row.member_email, "v": row.client_via}
        good = {"j": "review", "verdict": "approve", "n": 1, "pr": PR}
        with w.p.admin_engine.begin() as c:
            c.execute(insert, {**base, **good})
        bad = (
            {"verdict": "maybe"}, {"n": 0}, {"n": 1001}, {"pr": "Acme/app#12"},
            {"pr": "acme/app#0"}, {"pr": "acme/app"}, {"verdict": None},
            {"n": None}, {"pr": None},
            {"j": "ci_local"},
            # A sub-agent: ``job_kind`` is NULL, and ``=`` would pass on it.
            {"j": None},
        )
        for change in bad:
            with pytest.raises(IntegrityError), w.p.admin_engine.begin() as c:
                c.execute(insert, {**base, **good, **change})


@_DB_GATE
class TestTheRecord:

    async def test_each_round_writes_one_record(self, w):
        """V5. Two rounds of one PR give two rows, each with its own verdict.
        ``pr`` is stored in lower case, the key of ``pm_task_refs.ref``."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            first = await _report(call, session, parent, "r1", "failed",
                                  **_record("changes", 1, "Acme/App#12"))
            second = await _report(call, session, parent, "r2", "passed",
                                   **_record("approve", 2))
        assert first.status_code == 201 and second.status_code == 201, second.text
        run = first.json()["run"]
        assert (run["review_verdict"], run["review_round"], run["review_pr"]) == (
            "changes", 1, PR)
        one, two = _jobs(w, parent)
        assert (_stored(one), one.status) == (("changes", 1, PR), "failed")
        assert (_stored(two), two.status) == (("approve", 2, PR), "completed")
        assert one.ended_at is not None and two.ended_at is not None

    async def test_block_is_stored(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            made = await _report(call, session, parent, "b", "failed",
                                 **_record("block", 3))
        assert made.status_code == 201, made.text
        [row] = _jobs(w, parent)
        assert _stored(row) == ("block", 3, PR)

    async def test_an_open_review_job_takes_the_record_when_it_ends(self, w):
        """V4. A queued job, then running, then the final report with the
        record."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "r1", "queued")
            await _report(call, session, parent, "r1", "running")
            [row] = _jobs(w, parent)
            assert _stored(row) == _NONE
            done = await _report(call, session, parent, "r1", "passed", **_record())
        assert done.status_code == 200 and done.json()["moved"] is True, done.text
        assert done.json()["run"]["review_verdict"] == "approve"
        [row] = _jobs(w, parent)
        assert _stored(row) == ("approve", 1, PR)

    async def test_a_report_after_the_end_changes_no_record(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "r1", "passed", **_record())
            [before] = _jobs(w, parent)
            later = await _report(call, session, parent, "r1", "failed",
                                  **_record("changes", 2, "acme/app#99"))
        assert later.status_code == 200 and later.json()["moved"] is False
        assert later.json()["run"]["review_verdict"] == "approve"
        [after] = _jobs(w, parent)
        assert after == before

    async def test_an_ended_job_with_no_record_never_gains_one(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "r1", "passed")
            later = await _report(call, session, parent, "r1", "passed", **_record())
        assert later.status_code == 200 and later.json()["moved"] is False
        assert later.json()["run"]["review_verdict"] is None
        [row] = _jobs(w, parent)
        assert _stored(row) == _NONE

    async def test_no_record_no_figure(self, w):
        """A report with no record still works (R6), and nothing guesses one
        from the name or the link."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            made = await _report(
                call, session, parent, "review-acme-app-12-r2", "failed",
                name="round 2 changes", link="https://github.com/acme/app/pull/12")
            nulls = await _report(call, session, parent, "r2", "passed",
                                  verdict=None, round=None, pr=None)
        assert made.status_code == 201 and nulls.status_code == 201, nulls.text
        assert [_stored(r) for r in _jobs(w, parent)] == [_NONE, _NONE]
        assert made.json()["run"]["review_round"] is None

    async def test_a_job_left_open_by_its_parent_holds_no_record(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "r1", "running")
            fin = await call(session, "POST", f"/projects/agent-runs/{parent}/finish", {})
            assert fin.status_code == 200, fin.text
            late = await _report(call, session, parent, "r1", "passed", **_record())
        assert late.status_code == 200 and late.json()["moved"] is False
        [row] = _jobs(w, parent)
        assert (row.status, _stored(row)) == ("abandoned", _NONE)

    @pytest.mark.parametrize(("state", "kind", "extra"), [
        ("passed", "review", {"verdict": "approve"}),
        ("passed", "review", {"verdict": "approve", "round": 1}),
        ("passed", "review", {"verdict": "approve", "pr": PR}),
        ("passed", "review", {"round": 1, "pr": PR}),
        ("passed", "review", {"pr": PR}),
        ("passed", "ci_local", _record()),
        ("passed", "github_action", _record()),
        ("running", "review", _record()),
        ("queued", "review", _record()),
    ])
    async def test_a_part_a_wrong_kind_or_an_open_state_is_422(self, w, state, kind, extra):
        """V1."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, session, parent, "r1", state, kind=kind, **extra)
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"].startswith("verdict, round and pr come together")
        assert _jobs(w, parent) == []

    @pytest.mark.parametrize(("state", "verdict"), [
        ("failed", "approve"), ("passed", "changes"), ("passed", "block"),
    ])
    async def test_a_verdict_with_the_wrong_state_is_422(self, w, state, verdict):
        """V2."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, session, parent, "r1", state, **_record(verdict))
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"].startswith("approve goes with state passed")
        assert _jobs(w, parent) == []

    @pytest.mark.parametrize("change", [
        {"verdict": "ok"}, {"verdict": "APPROVE"}, {"round": 0}, {"round": -1},
        {"round": 1001}, {"round": "1"}, {"round": True}, {"round": 1.5},
        {"pr": ""}, {"pr": "acme/app"}, {"pr": "acme/app#0"}, {"pr": "acme/app#01"},
        {"pr": "#12"}, {"pr": "https://github.com/acme/app/pull/12"},
        {"pr": "acme/app#12\n"}, {"pr": " acme/app#12"}, {"pr": "acme/app#12 x"},
        # The Kelvin sign: ``lower`` makes it an ASCII "k".
        {"pr": "acme/\N{KELVIN SIGN}it#12"}, {"pr": "a" * 101 + "/app#1"},
    ])
    async def test_a_bad_value_is_422_and_writes_nothing(self, w, change):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            answer = await _report(call, session, parent, "r1", "passed",
                                   **{**_record(), **change})
        assert answer.status_code == 422, (change, answer.text)
        assert _jobs(w, parent) == []

    async def test_a_record_never_moves_onto_another_kind(self, w):
        """V3. A move ignores ``kind``, so the stored kind decides. Without
        this check the database refuses the row, and the route gives a 500."""
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            await _report(call, session, parent, "ci", "running", kind="ci_local")
            [before] = _jobs(w, parent)
            answer = await _report(call, session, parent, "ci", "passed", **_record())
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"].startswith("That job_id is a job of another kind")
        [after] = _jobs(w, parent)
        assert after == before

    async def test_only_the_runs_own_agent_writes_a_record(self, w, monkeypatch):
        """A person, another connection, another organization and a flag that
        is off each write nothing. Org B reads nothing of org A. SF-10c: a
        person gets the one 404 while ``AGENT_PERSON_REVIEW_ORGS`` is off.
        ``test_agent_review_record_person_r8.py`` holds the person arm."""
        session = _in_session(w.alice, _key())
        other = _in_session(w.other, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            person = await _report(call, w.alice_person, parent, "p", "passed", **_record())
            conn = await _report(call, _in_session(w.alice_2, _key()), parent, "c",
                                 "passed", **_record())
            org_b = await _report(call, other, parent, "b", "passed", **_record())
            mine = await _report(call, session, parent, "mine", "passed", **_record())
            read_b = await call(w.other, "GET",
                                f"/projects/agent-runs/{parent}/children", None)
            read_a = await call(w.alice_person, "GET",
                                f"/projects/agent-runs/{parent}/children", None)
            monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
            off = await _report(call, session, parent, "off", "passed", **_record())
        assert person.status_code == 404 and person.json() == {"detail": _REFUSED}
        assert conn.status_code == 403, conn.text
        assert org_b.status_code == 404 and org_b.json() == {"detail": _REFUSED}
        assert mine.status_code == 201, mine.text
        assert read_b.status_code == 404 and PR not in read_b.text
        assert [r["review_pr"] for r in read_a.json()["rows"]] == [PR]
        assert off.status_code == 404
        [row] = _jobs(w, parent)
        assert str(row.organization_id) == w.org

    async def test_a_sub_agent_holds_no_record(self, w):
        session = _in_session(w.alice, _key())
        async with _session(w.p) as call:
            parent = await _claim(call, w, session)
            sub = await call(session, "POST", f"/projects/agent-runs/{parent}/children",
                             {"agent_id": "s1", "agent_label": "reviewer"})
        assert sub.status_code == 201, sub.text
        run = sub.json()["run"]
        assert (run["review_verdict"], run["review_round"], run["review_pr"]) == _NONE


class TestOneShape:
    """Hermetic: the gateway, the release record, the edge and the migration
    hold the same words."""

    def test_the_pr_key_is_the_key_of_the_release_record(self) -> None:
        from gateway.routes import releases
        from gateway.routes.projects import agent_runs

        assert agent_runs.REVIEW_PR_PATTERN == releases._PR_REF
        assert f"'{agent_runs.REVIEW_PR_PATTERN}'" in _migration().read_text(encoding="utf-8")

    def test_the_verdicts_and_the_round_of_the_migration(self) -> None:
        from gateway.routes.projects import agent_runs

        sql = _migration().read_text(encoding="utf-8")
        words = re.search(r"review_verdict IN \(([^)]*)\)", sql)
        assert words is not None
        assert tuple(re.findall(r"'(\w+)'", words.group(1))) == agent_runs.REVIEW_VERDICTS
        assert f"BETWEEN 1 AND {agent_runs.REVIEW_ROUND_MAX}" in sql
        assert agent_runs.ReviewVerdict.__args__ == agent_runs.REVIEW_VERDICTS
        assert set(agent_runs.REVIEW_VERDICT_STATE.values()) <= set(agent_runs.JOB_STATES)
