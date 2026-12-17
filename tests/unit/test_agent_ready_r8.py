"""FORGE-W8 — Ready on a board card: the seen mark and ``agent_ready`` (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §11.6a. Metorite task 6065.

A list row gets ``agent_ready`` ``{run_id, ended_at, files, links}`` when the
NEWEST task run of its task completed (``ended_at`` set, status ``completed``)
and the viewer has no row in ``pm_agent_run_seen`` for that run.
``POST /projects/agent-runs/{run_id}/seen`` writes that row for the caller
only. Both are dark behind ``AGENT_READY_ORGS``.

Runs on a REAL Postgres, through the real ``/projects`` router and as the
non-privileged app role (R8)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_ready_r8.py -v -rs

Mutations (R7). ``F`` is ``gateway/routes/projects/filters.py``.

* M1. ``F`` ``agent_ready_sql``: drop the ``NOT EXISTS`` of the seen mark.
  ``test_a_seen_run_is_not_ready``, ``test_seen_is_for_one_member_only``.
* M2. ``F`` ``agent_ready_sql``: drop ``r.organization_id = BOUND_ORG``.
  ``test_the_org_arm_holds_without_row_security``.
* M3. ``F`` ``attach_agent_ready``: drop the flag test.
  ``test_flag_off_gives_no_key_and_no_statement``.
* M4. ``F`` ``agent_ready_sql``: order the newest run by ``created_at ASC``.
  ``test_an_open_newest_run_is_not_ready``, ``test_a_failed_newest_run_is_not_ready``.
* M5. ``F`` ``agent_ready_sql``: drop ``s.seen_at >= n.ended_at``.
  ``test_a_run_that_ends_again_is_ready_again`` and its siblings.
* M6. ``F`` ``agent_ready_sql``: drop the NOT EXISTS of an open run.
  ``test_an_older_open_run_hides_a_newer_completed_one``.
* M7. ``agent_runs._MARK_SEEN_SQL``: drop ``r.ended_at IS NOT NULL``.
  ``test_a_mark_while_the_run_is_open_hides_nothing``.
* M8. ``agent_runs._MARK_SEEN_SQL``: store ``clock_timestamp()`` for
  ``r.ended_at``. ``test_a_mark_stores_the_end_it_read`` and its siblings.
* M9. ``agent_runs._MARK_SEEN_SQL``: drop the org arm.
  ``test_the_org_arm_holds_the_write_without_row_security``.
* M10. ``agent_runs.mark_agent_run_seen``: take the address from the query.
  ``test_the_address_comes_from_the_session_never_the_body``.
"""

from __future__ import annotations

import re
import secrets
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"

ALICE = "forgew8-alice@ready.test"
BOB = "forgew8-bob@ready.test"
STRANGER = "forgew8-stranger@ready.test"
BEA = "forgew8-bea@ready.test"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org, org_b=promoted.org_b)
    with promoted.admin_engine.begin() as c:
        for email, name in ((ALICE, "Alice Ready"), (BOB, "Bob Ready"),
                            (STRANGER, "Stranger Ready")):
            _member_row(c, org, email, name)
        _member_row(c, promoted.org_b, BEA, "Bea Other")
    ns.conn = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.agent = _agent(ALICE, org, ns.conn, R8_VIA)
    ns.alice = _person(ALICE, org)
    ns.bob = _person(BOB, org)
    # Not the creator, no grant and no `data:org:read`: sees no task of Alice.
    ns.stranger = _person(STRANGER, org, sees_all=False)
    ns.bea = _person(BEA, promoted.org_b)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_ready_orgs", "*")
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(181_000, 182_000))


def _task(w: Any) -> str:
    return _seed_task(w.p, w.org, ALICE, n=next(_numbers))


def _run(w: Any, task: str, status: str, *, ago_min: int = 10, ended: bool | None = None,
         member: str = ALICE, org: str | None = None) -> str:
    """One task run, written as the admin. *ago_min* sets ``created_at``, so the
    newest run of a task is the one with the smallest *ago_min*."""
    if ended is None:
        ended = status in ("completed", "failed", "stopped", "abandoned", "released")
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, client_via,"
            " status, started_by, created_at, started_at, ended_at)"
            " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), :m, :via, :s, :m,"
            " now() - make_interval(mins => :ago), now() - make_interval(mins => :ago),"
            " CASE WHEN :ended THEN now() - interval '1 minute' END) RETURNING id"),
            {"o": org or w.org, "t": task, "m": member, "via": R8_VIA, "s": status,
             "ago": ago_min, "ended": ended}).scalar_one())


def _file(w: Any, task: str, name: str, at: str, by: str = ALICE) -> None:
    with w.p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO attachments (user_id, name, mime, size_bytes, path,"
            " organization_id) VALUES (:u, :n, 'application/pdf', 10, :p,"
            " CAST(:o AS uuid)) RETURNING id"),
            {"u": by, "n": name, "p": f"/nowhere/{name}", "o": w.org}).scalar_one())
        c.execute(text(
            "INSERT INTO pm_task_attachments (task_id, attachment_id, added_by,"
            " organization_id, created_at) VALUES (CAST(:t AS uuid),"
            " CAST(:a AS uuid), :b, CAST(:o AS uuid), " + at + ")"),
            {"t": task, "a": aid, "b": by, "o": w.org})


def _pr(w: Any, task: str, number: int, at: str, by: str = ALICE, via: str = "ui") -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_refs (organization_id, task_id, kind, provider, ref,"
            " url, title, state, checks_state, via, created_by, created_at)"
            " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), 'pull_request', 'github',"
            " :r, :u, 'Demo', 'open', 'passing', :via, :by, " + at + ")"),
            {"o": w.org, "t": task, "r": f"acme/widgets#{number}",
             "u": f"https://github.com/acme/widgets/pull/{number}", "by": by, "via": via})


def _seen_rows(w: Any, run_id: str) -> list[Any]:
    with w.p.admin_engine.begin() as c:
        return list(c.execute(text(
            "SELECT organization_id, member_email FROM pm_agent_run_seen"
            " WHERE run_id = CAST(:r AS uuid) ORDER BY member_email"), {"r": run_id}))


def _seen_at(w: Any, run_id: str, member: str) -> Any:
    with w.p.admin_engine.begin() as c:
        return c.execute(text(
            "SELECT seen_at FROM pm_agent_run_seen WHERE run_id = CAST(:r AS uuid)"
            " AND member_email = :m"), {"r": run_id, "m": member}).scalar_one()


def _ended_at(w: Any, run_id: str) -> Any:
    with w.p.admin_engine.begin() as c:
        return c.execute(text("SELECT ended_at FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                         {"r": run_id}).scalar_one()


def _finish(w: Any, run_id: str) -> None:
    """The run completes now, by the clock that ``agent_runs._clock`` uses."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE pm_agent_runs SET status = 'completed', ended_at = clock_timestamp()"
            " WHERE id = CAST(:r AS uuid)"), {"r": run_id})


async def _reopen(call: Any, user: Any, run_id: str) -> None:
    """A member prompt on a completed run reopens it (``_move_run``)."""
    got = await call(user, "POST", f"/projects/agent-runs/{run_id}/activities",
                     {"type": "prompt", "body": "One more thing",
                      "idempotency_key": secrets.token_urlsafe(16)})
    assert got.status_code == 201, got.text


async def _mark(call: Any, user: Any, run_id: str) -> None:
    got = await call(user, "POST", f"/projects/agent-runs/{run_id}/seen")
    assert got.status_code == 200, got.text


class _Db:
    """An async face over one sync connection, which counts each statement."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn
        self.statements: list[str] = []

    async def execute(self, stmt: Any, params: dict | None = None) -> Any:
        self.statements.append(str(stmt))
        return self.conn.execute(stmt, params or {})


def _bind(conn: Any, org: str) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})


async def _ready_as_app(app_eng: Any, user: Any, task_ids: list[str]) -> tuple[list[dict], _Db]:
    """``attach_agent_ready`` as the app role, bound to the org of *user*."""
    from gateway.routes.projects.filters import attach_agent_ready

    rows = [{"id": t} for t in task_ids]
    with app_eng.begin() as c:
        _bind(c, user.organization_id)
        db = _Db(c)
        await attach_agent_ready(db, rows, user)
    return rows, db


def _project_of(w: Any, task: str) -> str:
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": task}).scalar_one())


async def _listed(call: Any, w: Any, user: Any, task: str) -> dict:
    """The row of *task* in ``GET /projects/tasks``, as *user* reads it."""
    got = await call(user, "GET", f"/projects/tasks?project_id={_project_of(w, task)}")
    assert got.status_code == 200, got.text
    rows = {r["id"]: r for r in got.json()["rows"]}
    return rows[task]


@_DB_GATE
class TestTheFlag:

    async def test_flag_off_gives_no_key_and_no_statement(self, w, app_engine, monkeypatch):  # noqa: F811
        task = _task(w)
        _run(w, task, "completed")
        monkeypatch.setattr(get_settings(), "agent_ready_orgs", "")
        rows, db = await _ready_as_app(app_engine, w.alice, [task])
        assert db.statements == []
        assert "agent_ready" not in rows[0]
        async with _session(w.p) as call:
            row = await _listed(call, w, w.alice, task)
        assert "agent_ready" not in row

    async def test_flag_off_the_route_is_404_and_writes_no_row(self, w, monkeypatch):
        task = _task(w)
        rid = _run(w, task, "completed")
        monkeypatch.setattr(get_settings(), "agent_ready_orgs", "")
        async with _session(w.p) as call:
            got = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")
        assert got.status_code == 404, got.text
        assert _seen_rows(w, rid) == []

    async def test_another_org_on_the_list_does_not_open_this_one(self, w, monkeypatch):
        task = _task(w)
        _run(w, task, "completed")
        monkeypatch.setattr(get_settings(), "agent_ready_orgs", w.org_b)
        async with _session(w.p) as call:
            row = await _listed(call, w, w.alice, task)
        assert "agent_ready" not in row


@_DB_GATE
class TestTheReadyRule:

    async def test_a_completed_unseen_run_is_ready_with_its_counts(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        _file(w, task, "deck.pdf", "now() - interval '5 minutes'")
        _file(w, task, "bobs.pdf", "now() - interval '5 minutes'", by=BOB)
        _file(w, task, "old.pdf", "now() - interval '2 days'")
        _pr(w, task, 801, "now() - interval '5 minutes'")
        _pr(w, task, 802, "now() - interval '3 minutes'", by="system:github", via=R8_VIA)
        async with _session(w.p) as call:
            row = await _listed(call, w, w.alice, task)
        ready = row["agent_ready"]
        assert ready is not None
        assert ready["run_id"] == rid
        assert ready["ended_at"]
        assert (ready["files"], ready["links"]) == (1, 2)

    async def test_a_task_with_no_run_has_the_key_as_null(self, w):
        task = _task(w)
        async with _session(w.p) as call:
            row = await _listed(call, w, w.alice, task)
        assert "agent_ready" in row
        assert row["agent_ready"] is None

    async def test_an_open_newest_run_is_not_ready(self, w, app_engine):  # noqa: F811
        task = _task(w)
        _run(w, task, "completed", ago_min=60)
        _run(w, task, "in_progress", ago_min=5)
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        assert rows[0]["agent_ready"] is None

    async def test_a_failed_newest_run_is_not_ready(self, w, app_engine):  # noqa: F811
        task = _task(w)
        _run(w, task, "completed", ago_min=60)
        _run(w, task, "failed", ago_min=5)
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        assert rows[0]["agent_ready"] is None

    async def test_the_newest_completed_run_wins_over_an_older_failed_one(self, w, app_engine):  # noqa: F811
        task = _task(w)
        _run(w, task, "failed", ago_min=60)
        rid = _run(w, task, "completed", ago_min=5)
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        assert rows[0]["agent_ready"]["run_id"] == rid

    async def test_a_stopped_run_is_not_ready(self, w, app_engine):  # noqa: F811
        """The open decision of §11.6a: this slice shows `completed` only."""
        task = _task(w)
        _run(w, task, "stopped")
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        assert rows[0]["agent_ready"] is None

    async def test_a_reopened_run_is_not_ready(self, w, app_engine):  # noqa: F811
        """A member prompt on a completed run reopens it and clears
        ``ended_at`` (``agent_runs._move_run``). It must not read Ready."""
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/activities",
                             {"type": "prompt", "body": "One more thing",
                              "idempotency_key": secrets.token_urlsafe(16)})
        assert got.status_code == 201, got.text
        with w.p.admin_engine.begin() as c:
            status, ended = c.execute(text(
                "SELECT status, ended_at FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                {"r": rid}).one()
        assert ended is None, status
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        assert rows[0]["agent_ready"] is None

    async def test_the_counts_use_the_window_of_the_card_tiles(self, w, app_engine):  # noqa: F811
        """The counts and ``results_of`` read ONE window text. Compare them on
        the same run."""
        from gateway.routes.projects.agent_results import results_of

        task = _task(w)
        rid = _run(w, task, "completed", ago_min=30)
        _file(w, task, "in.pdf", "now() - interval '10 minutes'")
        _file(w, task, "grace.pdf", "now() + interval '3 minutes'")
        _file(w, task, "late.pdf", "now() + interval '20 minutes'")
        _file(w, task, "before.pdf", "now() - interval '2 hours'")
        _pr(w, task, 811, "now() - interval '10 minutes'")
        _pr(w, task, 812, "now() + interval '30 minutes'")
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        with app_engine.begin() as c:
            _bind(c, w.org)
            run = c.execute(text("SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"
                                 " AND task_id IS NOT NULL"), {"r": rid}).one()
            tiles = await results_of(_Db(c), run)
        ready = rows[0]["agent_ready"]
        assert (ready["files"], ready["links"]) == (len(tiles["files"]), len(tiles["links"]))
        assert (ready["files"], ready["links"]) == (2, 1)


@_DB_GATE
class TestTheSeenMark:

    async def test_a_seen_run_is_not_ready(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")
            assert got.status_code == 200, got.text
            assert got.json() == {"run_id": rid, "seen": True}
            row = await _listed(call, w, w.alice, task)
        assert row["agent_ready"] is None

    async def test_seen_is_for_one_member_only(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            assert (await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")).status_code == 200
            mine = await _listed(call, w, w.alice, task)
            bobs = await _listed(call, w, w.bob, task)
        assert mine["agent_ready"] is None
        assert bobs["agent_ready"]["run_id"] == rid
        assert [r.member_email for r in _seen_rows(w, rid)] == [ALICE]

    async def test_a_second_post_keeps_one_row(self, w):
        """A second mark right after the first moves ``seen_at`` of the same
        row. The table keeps one row, and the answer is the same."""
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            first = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")
            at = _seen_at(w, rid, ALICE)
            second = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")
        assert (first.status_code, second.status_code) == (200, 200)
        assert first.json() == second.json()
        assert first.json() == {"run_id": rid, "seen": True}
        assert len(_seen_rows(w, rid)) == 1
        assert _seen_at(w, rid, ALICE) == at == _ended_at(w, rid)

    async def test_the_address_comes_from_the_session_never_the_body(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen?member_email={BOB}",
                             {"member_email": BOB, "email": BOB})
        assert got.status_code == 200, got.text
        assert [r.member_email for r in _seen_rows(w, rid)] == [ALICE]

    async def test_a_mixed_case_session_address_is_stored_in_lower_case(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        shouty = _person(ALICE.upper(), w.org)
        async with _session(w.p) as call:
            got = await call(shouty, "POST", f"/projects/agent-runs/{rid}/seen")
            row = await _listed(call, w, w.alice, task)
        assert got.status_code == 200, got.text
        assert [r.member_email for r in _seen_rows(w, rid)] == [ALICE]
        assert row["agent_ready"] is None

    async def test_a_caller_who_cannot_see_the_run_gets_404(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            hidden = await call(w.stranger, "POST", f"/projects/agent-runs/{rid}/seen")
            missing = await call(w.stranger, "POST",
                                 f"/projects/agent-runs/{uuid.uuid4()}/seen")
        assert hidden.status_code == 404, hidden.text
        assert (hidden.status_code, hidden.json()) == (missing.status_code, missing.json())
        assert _seen_rows(w, rid) == []

    async def test_a_missing_run_and_a_bad_id_get_404(self, w):
        async with _session(w.p) as call:
            missing = await call(w.alice, "POST", f"/projects/agent-runs/{uuid.uuid4()}/seen")
            bad = await call(w.alice, "POST", "/projects/agent-runs/not-a-uuid/seen")
        assert (missing.status_code, bad.status_code) == (404, 404)

    async def test_a_signed_agent_gets_403_and_writes_no_row(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await call(w.agent, "POST", f"/projects/agent-runs/{rid}/seen")
        assert got.status_code == 403, got.text
        assert _seen_rows(w, rid) == []


@_DB_GATE
class TestTwoOrgs:

    async def test_a_run_of_another_org_is_404(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await call(w.bea, "POST", f"/projects/agent-runs/{rid}/seen")
        assert got.status_code == 404, got.text
        assert _seen_rows(w, rid) == []

    async def test_force_rls_keeps_the_seen_rows_of_each_org(self, w, app_engine):  # noqa: F811
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            assert (await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")).status_code == 200
        with app_engine.begin() as c:
            _bind(c, w.org_b)
            seen = c.execute(text("SELECT count(*) FROM pm_agent_run_seen")).scalar_one()
            gone = c.execute(text("DELETE FROM pm_agent_run_seen"
                                  " WHERE run_id = CAST(:r AS uuid)"), {"r": rid}).rowcount
        assert (seen, gone) == (0, 0)
        assert len(_seen_rows(w, rid)) == 1

    async def test_an_insert_for_another_org_is_refused(self, w, app_engine):  # noqa: F811
        task = _task(w)
        rid = _run(w, task, "completed")
        with pytest.raises(DBAPIError) as stamped, app_engine.begin() as c:
            _bind(c, w.org_b)
            c.execute(text("INSERT INTO pm_agent_run_seen (organization_id, run_id,"
                           " member_email) VALUES (CAST(:o AS uuid), CAST(:r AS uuid), :m)"),
                      {"o": w.org, "r": rid, "m": BEA})
        # The same-org guard is a BEFORE trigger, so it refuses first. Row
        # security (WITH CHECK) stands behind it, as the catalog shows below.
        assert ("row-level security" in str(stamped.value)
                or "names no pm_agent_runs row of this organization" in str(stamped.value))
        with pytest.raises(DBAPIError), app_engine.begin() as c:
            # The DEFAULT stamps org B, and the run is of org A: the same-org
            # guard refuses it.
            _bind(c, w.org_b)
            c.execute(text("INSERT INTO pm_agent_run_seen (run_id, member_email)"
                           " VALUES (CAST(:r AS uuid), :m)"), {"r": rid, "m": BEA})
        assert _seen_rows(w, rid) == []
        from tests.unit._tenant_ladder import HARNESS_POLICY

        # The product policies only: a local login that is not a superuser
        # adds the harness policy (HARNESS_POLICY), and it is not the product's.
        with w.p.admin_engine.begin() as c:
            forced, policies, tenant = c.execute(text(
                "SELECT c.relforcerowsecurity,"
                " (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname"
                "   AND p.policyname <> :harness),"
                " (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname"
                "   AND p.policyname <> :harness"
                "   AND p.qual LIKE '%app.tenant_id%' AND p.with_check LIKE '%app.tenant_id%')"
                " FROM pg_class c WHERE c.oid = to_regclass('pm_agent_run_seen')"),
                {"harness": HARNESS_POLICY}).one()
        assert (forced, policies, tenant) == (True, 1, 1)

    async def test_an_upper_case_address_is_refused_by_the_table(self, w, app_engine):  # noqa: F811
        task = _task(w)
        rid = _run(w, task, "completed")
        with pytest.raises(DBAPIError), app_engine.begin() as c:
            _bind(c, w.org)
            c.execute(text("INSERT INTO pm_agent_run_seen (run_id, member_email)"
                           " VALUES (CAST(:r AS uuid), :m)"), {"r": rid, "m": ALICE.upper()})

    async def test_the_org_arm_holds_without_row_security(self, w):
        """Defence in depth. The admin of the test database bypasses row
        security, and it is bound to org B. The org arm alone keeps the run of
        org A out of the read."""
        from gateway.routes.projects.filters import attach_agent_ready

        task = _task(w)
        _run(w, task, "completed")
        with w.p.admin_engine.begin() as c:
            bypass = c.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles"
                " WHERE rolname = current_user")).scalar_one()
            _bind(c, w.org_b)
            rows = [{"id": task}]
            await attach_agent_ready(_Db(c), rows, w.bea)
        assert bypass, "the admin of the R8 database must bypass row security"
        assert rows[0]["agent_ready"] is None


@_DB_GATE
class TestTheWriteOrgArm:
    """The org arm of ``agent_runs._MARK_SEEN_SQL`` (review round 4, item 3).
    The route loads the run first, so these cases run the write statement
    directly, bound to org B, with a run id of org A."""

    @staticmethod
    def _write(conn: Any, run_id: str) -> Any:
        from gateway.routes.projects.agent_runs import _MARK_SEEN_SQL

        return conn.execute(text(_MARK_SEEN_SQL), {"rid": run_id, "me": BEA}).fetchone()

    async def test_the_app_role_writes_no_mark_on_a_run_of_another_org(self, w, app_engine):  # noqa: F811
        task = _task(w)
        rid = _run(w, task, "completed")
        with app_engine.begin() as c:
            _bind(c, w.org_b)
            stored = self._write(c, rid)
        assert stored is None
        assert _seen_rows(w, rid) == []

    async def test_the_org_arm_holds_the_write_without_row_security(self, w):
        """The admin of the test database bypasses row security. With the org
        arm, the SELECT finds no run, and the write is a quiet no-op. Without
        it, the same-org guard raises 23503, and this test goes red."""
        task = _task(w)
        rid = _run(w, task, "completed")
        with w.p.admin_engine.begin() as c:
            bypass = c.execute(text(
                "SELECT rolsuper OR rolbypassrls FROM pg_roles"
                " WHERE rolname = current_user")).scalar_one()
            _bind(c, w.org_b)
            stored = self._write(c, rid)
        assert bypass, "the admin of the R8 database must bypass row security"
        assert stored is None
        assert _seen_rows(w, rid) == []


@_DB_GATE
class TestTwoMarksAtOnce:

    async def test_two_posts_at_once_keep_one_row(self, w):
        """Review round 4, item 4. Two requests of the same member run at the
        same time, each in its own tenant session. Both answer 200, and the
        table keeps one row with the end of the run."""
        import asyncio

        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            got = await asyncio.gather(*(
                call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen") for _ in range(2)))
        assert [g.status_code for g in got] == [200, 200], [g.text for g in got]
        assert all(g.json() == {"run_id": rid, "seen": True} for g in got)
        assert len(_seen_rows(w, rid)) == 1
        assert _seen_at(w, rid, ALICE) == _ended_at(w, rid)


@_DB_GATE
class TestOddEndTimes:
    """Review round 4, item 5. The rule holds for an end at the start of the
    run and for an end in the future."""

    @staticmethod
    def _set_end(w: Any, run_id: str, expr: str) -> None:
        with w.p.admin_engine.begin() as c:
            c.execute(text(f"UPDATE pm_agent_runs SET ended_at = {expr}"
                           " WHERE id = CAST(:r AS uuid)"), {"r": run_id})

    async def _check(self, w: Any, first: str, later: str) -> None:
        task = _task(w)
        rid = _run(w, task, "completed")
        self._set_end(w, rid, first)
        async with _session(w.p) as call:
            await _mark(call, w.alice, rid)
            seen = (await _listed(call, w, w.alice, task))["agent_ready"]
            self._set_end(w, rid, later)
            again = (await _listed(call, w, w.alice, task))["agent_ready"]
        assert seen is None
        assert again is not None and again["run_id"] == rid

    async def test_an_end_equal_to_the_start(self, w):
        await self._check(w, "created_at", "created_at + interval '1 millisecond'")

    async def test_an_end_in_the_future(self, w):
        await self._check(w, "now() + interval '1 hour'", "now() + interval '2 hours'")


@_DB_GATE
class TestAMarkEndsWithTheRun:
    """A mark hides the run only until it ends again (review P1)."""

    async def test_a_run_that_ends_again_is_ready_again(self, w):
        task = _task(w)
        rid = _run(w, task, "completed", ago_min=30)
        _file(w, task, "first.pdf", "now() - interval '10 minutes'")
        async with _session(w.p) as call:
            before = (await _listed(call, w, w.alice, task))["agent_ready"]
            await _mark(call, w.alice, rid)
            assert (await _listed(call, w, w.alice, task))["agent_ready"] is None
            await _reopen(call, w.alice, rid)
            assert (await _listed(call, w, w.alice, task))["agent_ready"] is None
            _file(w, task, "second.pdf", "now()")
            _finish(w, rid)
            again = (await _listed(call, w, w.alice, task))["agent_ready"]
            await _mark(call, w.alice, rid)
            last = (await _listed(call, w, w.alice, task))["agent_ready"]
        assert before["files"] == 1
        assert again is not None and again["run_id"] == rid
        assert again["files"] == 2
        assert again["ended_at"] != before["ended_at"]
        assert last is None
        assert len(_seen_rows(w, rid)) == 1

    async def test_a_mark_while_the_run_is_open_hides_nothing(self, w):
        task = _task(w)
        rid = _run(w, task, "in_progress", ago_min=30)
        async with _session(w.p) as call:
            got = await call(w.alice, "POST", f"/projects/agent-runs/{rid}/seen")
            assert (await _listed(call, w, w.alice, task))["agent_ready"] is None
            _finish(w, rid)
            row = await _listed(call, w, w.alice, task)
        # Review round 3 (a): a mark on an open run writes no row, and the
        # answer says so with the same shape.
        assert got.status_code == 200, got.text
        assert got.json() == {"run_id": rid, "seen": False}
        assert _seen_rows(w, rid) == []
        assert row["agent_ready"] is not None
        assert row["agent_ready"]["run_id"] == rid

    async def test_a_mark_stores_the_end_it_read(self, w):
        """Review round 3 (b). ``seen_at`` is the ``ended_at`` of the run,
        never a later clock."""
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            await _mark(call, w.alice, rid)
        assert _seen_at(w, rid, ALICE) == _ended_at(w, rid)

    async def test_an_end_that_commits_after_the_mark_reads_ready(self, w):
        """Review round 3 (c), the race. The mark read the end T. An end T2
        that commits later must read Ready. The admin UPDATE stands in for
        the finish that commits after the read of the mark."""
        task = _task(w)
        rid = _run(w, task, "completed")
        async with _session(w.p) as call:
            await _mark(call, w.alice, rid)
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_agent_runs SET ended_at = ended_at + interval '1 second'"
                               " WHERE id = CAST(:r AS uuid)"), {"r": rid})
            row = await _listed(call, w, w.alice, task)
        assert row["agent_ready"] is not None
        assert row["agent_ready"]["run_id"] == rid

    async def test_a_mark_after_a_second_end_moves_to_that_end(self, w):
        """Review round 3 (d)."""
        task = _task(w)
        rid = _run(w, task, "completed", ago_min=30)
        async with _session(w.p) as call:
            await _mark(call, w.alice, rid)
            first = _seen_at(w, rid, ALICE)
            await _reopen(call, w.alice, rid)
            _finish(w, rid)
            await _mark(call, w.alice, rid)
        assert _seen_at(w, rid, ALICE) == _ended_at(w, rid)
        assert _seen_at(w, rid, ALICE) > first
        assert len(_seen_rows(w, rid)) == 1

    async def test_two_members_stay_apart_through_a_reopen(self, w):
        task = _task(w)
        rid = _run(w, task, "completed", ago_min=30)
        async with _session(w.p) as call:
            await _mark(call, w.alice, rid)
            await _mark(call, w.bob, rid)
            await _reopen(call, w.alice, rid)
            _finish(w, rid)
            assert (await _listed(call, w, w.alice, task))["agent_ready"] is not None
            assert (await _listed(call, w, w.bob, task))["agent_ready"] is not None
            await _mark(call, w.alice, rid)
            mine = (await _listed(call, w, w.alice, task))["agent_ready"]
            bobs = (await _listed(call, w, w.bob, task))["agent_ready"]
        assert mine is None
        assert bobs is not None and bobs["run_id"] == rid
        assert [r.member_email for r in _seen_rows(w, rid)] == sorted([ALICE, BOB])


@_DB_GATE
class TestTheReadyAndThePillAgree:

    async def test_an_older_open_run_hides_a_newer_completed_one(self, w):
        """Review P2a. Alice's older run is open, Bob's newer run completed.
        The pill picks the open run, so the row must not read Ready."""
        task = _task(w)
        _run(w, task, "in_progress", ago_min=60)
        _run(w, task, "completed", ago_min=5, member=BOB)
        async with _session(w.p) as call:
            row = await _listed(call, w, w.alice, task)
        assert row["agent_state"] is not None
        assert row["agent_ready"] is None


@_DB_GATE
class TestTheCountsHaveNoLimit:

    async def test_25_files_count_25_while_the_tiles_stop_at_20(self, w, app_engine):  # noqa: F811
        """Review P2b. Same window, no limit."""
        from gateway.routes.projects.agent_results import MAX_RESULTS, results_of

        task = _task(w)
        rid = _run(w, task, "completed", ago_min=30)
        for n in range(25):
            _file(w, task, f"f{n:02d}.pdf", f"now() - interval '{20 - n % 10} minutes'")
        rows, _ = await _ready_as_app(app_engine, w.alice, [task])
        with app_engine.begin() as c:
            _bind(c, w.org)
            run = c.execute(text("SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"
                                 " AND task_id IS NOT NULL"), {"r": rid}).one()
            tiles = await results_of(_Db(c), run)
        assert rows[0]["agent_ready"]["files"] == 25
        assert len(tiles["files"]) == MAX_RESULTS == 20


@_DB_GATE
class TestTheDeltaFeed:

    async def test_the_delta_row_carries_ready_and_clears_after_a_mark(self, w, monkeypatch):
        from gateway.routes.projects import delta

        # The feed skips the rows of the last 5 seconds (its horizon), and the
        # task is new. The horizon is not what this test is about.
        monkeypatch.setattr(delta, "HORIZON_LAG_SECONDS", 0)
        task = _task(w)
        rid = _run(w, task, "completed")
        path = f"/projects/delta/tasks?project_id={_project_of(w, task)}"
        async with _session(w.p) as call:
            on = await call(w.alice, "GET", path)
            await _mark(call, w.alice, rid)
            seen = await call(w.alice, "GET", path)
            monkeypatch.setattr(get_settings(), "agent_ready_orgs", "")
            off = await call(w.alice, "GET", path)
        for got in (on, seen, off):
            assert got.status_code == 200, got.text
        rows = [{r["id"]: r for r in got.json()["rows"]}[task] for got in (on, seen, off)]
        assert rows[0]["agent_ready"]["run_id"] == rid
        assert "agent_ready" in rows[1] and rows[1]["agent_ready"] is None
        assert "agent_ready" not in rows[2]


@_DB_GATE
class TestTheCallerAndThePlace:

    async def test_the_real_finish_route_makes_a_run_ready(self, w):
        """One run claimed and finished by the agent through the routes, with
        no admin UPDATE. The mark then stores the end of that finish."""
        task = _task(w)
        agent = _in_session(w.agent, secrets.token_urlsafe(16))
        async with _session(w.p) as call:
            claimed = await call(agent, "POST", f"/projects/tasks/{task}/claim", None)
            assert claimed.status_code == 200, claimed.text
            rid = claimed.json()["agent_run_id"]
            done = await call(agent, "POST", f"/projects/agent-runs/{rid}/finish",
                              {"summary": "Done", "idempotency_key": secrets.token_urlsafe(16)})
            assert done.status_code == 200, done.text
            ready = (await _listed(call, w, w.alice, task))["agent_ready"]
            await _mark(call, w.alice, rid)
            after = (await _listed(call, w, w.alice, task))["agent_ready"]
        assert ready is not None and ready["run_id"] == rid
        assert after is None
        assert _seen_at(w, rid, ALICE) == _ended_at(w, rid)

    async def test_an_agent_caller_of_the_list_gets_the_key(self, w):
        """The list adds ``agent_ready`` for an agent caller too, for the
        member that the agent acts as. It is display data only: no gate reads
        it, and the agent cannot write a mark (403)."""
        task = _task(w)
        rid = _run(w, task, "completed")
        agent = _in_session(w.agent, secrets.token_urlsafe(16))
        async with _session(w.p) as call:
            before = (await _listed(call, w, agent, task))["agent_ready"]
            await _mark(call, w.alice, rid)
            after = (await _listed(call, w, agent, task))["agent_ready"]
            bobs = (await _listed(call, w, w.bob, task))["agent_ready"]
        # The agent acts as Alice, so it reads Alice's mark, and Bob's view
        # stays apart.
        assert before is not None and before["run_id"] == rid
        assert after is None
        assert bobs is not None and bobs["run_id"] == rid

    async def test_a_personal_task_is_ready_for_its_owner_only(self, w):
        task = _task(w)
        rid = _run(w, task, "completed")
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_projects SET personal_owner = :o"
                           " WHERE id = (SELECT project_id FROM pm_tasks"
                           "             WHERE id = CAST(:t AS uuid))"), {"o": ALICE, "t": task})
        pid = _project_of(w, task)
        async with _session(w.p) as call:
            mine = await _listed(call, w, w.alice, task)
            bobs = await call(w.bob, "GET", f"/projects/tasks?project_id={pid}")
            posted = await call(w.bob, "POST", f"/projects/agent-runs/{rid}/seen")
        assert mine["agent_ready"]["run_id"] == rid
        assert task not in {r["id"] for r in bobs.json().get("rows", [])}, bobs.text
        assert posted.status_code == 404, posted.text
        assert _seen_rows(w, rid) == []

    async def test_an_archived_task_leaves_the_list_as_its_neighbours_do(self, w):
        """The list drops an archived task unless the caller asks for it. With
        ``include_archived`` the row comes back with its Ready."""
        task = _task(w)
        rid = _run(w, task, "completed")
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"),
                      {"t": task})
        pid = _project_of(w, task)
        async with _session(w.p) as call:
            plain = await call(w.alice, "GET", f"/projects/tasks?project_id={pid}")
            asked = await call(w.alice, "GET",
                               f"/projects/tasks?project_id={pid}&include_archived=true")
        assert task not in {r["id"] for r in plain.json()["rows"]}
        rows = {r["id"]: r for r in asked.json()["rows"]}
        assert rows[task]["agent_ready"]["run_id"] == rid


@_DB_GATE
class TestOneStatement:

    async def test_a_page_of_50_tasks_makes_one_statement(self, w, app_engine):  # noqa: F811
        tasks = [_task(w) for _ in range(50)]
        ready = set(tasks[::2])
        for t in tasks:
            _run(w, t, "completed" if t in ready else "in_progress")
        rows, db = await _ready_as_app(app_engine, w.alice, tasks)
        assert len(db.statements) == 1
        assert {r["id"] for r in rows if r["agent_ready"]} == ready


def _migration() -> str:
    hits = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
            if "CREATE TABLE IF NOT EXISTS pm_agent_run_seen" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0].read_text(encoding="utf-8")


def test_the_migration_is_expand_only() -> None:
    """R6. One new table, its index, its policy and its trigger. No change to
    an existing table. Found by CONTENT, never by number (R1)."""
    sql = _migration()
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    upper = body.upper()
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "TRUNCATE"):
        assert word not in upper, word
    assert not re.search(r"^\s*(UPDATE|DELETE)\b", body, re.M | re.I)
    altered = {line.split()[2] for line in body.splitlines()
               if line.strip().upper().startswith("ALTER TABLE")}
    assert altered == {"pm_agent_run_seen"}, altered
    assert "FORCE  ROW LEVEL SECURITY" in body
    assert "NULLIF(current_setting('app.tenant_id', true), '')" in body
    assert "pm_same_org_ref('pm_agent_runs', 'run_id')" in body
    assert "UNIQUE (organization_id, run_id, member_email)" in body
