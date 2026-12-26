"""Task 6850: two first captures of one member make one personal project (R8).

Spec: ``project-docs/specs/project_management_app.md`` §12.4. The function is
``personal.ensure_personal_project``. The unique index is
``uq_pm_projects_personal_root`` (migration 191).

Each race uses two real sessions, as the non-privileged role under FORCE RLS.
The test holds the winner open until a backend waits on its lock. So the order
is fixed, and no sleep decides it.

Run on a PRIVATE database (``scripts/dev_db.sh``)::

    uv run pytest tests/unit/test_personal_project_race_r8.py -v -rs

**Mutations (R7).**

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the insert loses ``unless`` (the base) | ``test_the_loser_reads_the_project_of_the_winner`` |
| M2 | the loser does not return the winner | the same |
| M3 | the loser raises when it sees no winner row | ``test_another_violation_still_raises`` |
| M4 | ``insert_row`` names no index (``ON CONFLICT DO NOTHING``) | ``test_only_the_key_of_the_root_is_skipped`` |
| M5 | one more read for a member who has a project | ``test_a_member_with_a_project_costs_one_read`` |
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.projects import core, decisions, personal
from gateway.routes.workflows import park
from sqlalchemy.exc import IntegrityError

from tests.unit.test_decisions import _principal
from tests.unit.test_h3_rls_promotion_rehearsal import (
    _DB_GATE,
    promoted,  # noqa: F401
)
from tests.unit.test_pm_templates_r8 import _all, _count, _exec, _member, _session

pytestmark = _DB_GATE

#: Every bound on a wait. Broken code goes red and never hangs.
_WAIT = 60


@pytest.fixture
def world(promoted):  # noqa: F811
    tag = uuid.uuid4().hex[:8]
    who = f"race-{tag}@kite.test"
    _member(promoted, promoted.org_a, who)
    run = str(uuid.uuid4())
    _exec(promoted, "INSERT INTO workflow_runs (id, workflow_id, version, organization_id) "
          "VALUES (CAST(:r AS uuid), gen_random_uuid(), 1, CAST(:o AS uuid))",
          r=run, o=promoted.org_a)
    return SimpleNamespace(p=promoted, tag=tag, who=who, run=run, org=promoted.org_a,
                           user=_principal(who, promoted.org_a))


async def _capture(db: Any, w: Any) -> None:
    """The four lines of a capture, as each caller has them."""
    root = str((await personal.ensure_personal_project(db, w.who)).id)
    lane = await core.load_default_status(db, root)
    await personal.create_personal_task(
        db, w.who, root, root, str(lane.id), {"title": "loser", "source": "manual"},
        announce=False)


async def _report(db: Any, w: Any) -> None:
    await park.file_owner_report(db, owner=w.who, title="loser", description="d")


async def _gate(db: Any, w: Any) -> None:
    """The card gate of a workflow run."""
    await park.park_with_decision(
        db, organization_id=w.org, owner=w.who, workflow_id=str(uuid.uuid4()),
        workflow_name="Flow", run_id=w.run, node_id="gate", node_label="Gate", snapshot={})


async def _until_a_session_waits(w: Any) -> None:
    async with asyncio.timeout(_WAIT):
        while not await asyncio.to_thread(
            _count, w.p, "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock'"):
            await asyncio.sleep(0.02)


async def _loser(w: Any, door: Any) -> None:
    """A transaction that writes a row, and then needs the personal project."""
    async with tenant_session(w.org) as db:
        await core.insert_row(db, "pm_projects", {
            "name": f"Before {w.tag}", "created_by": w.who, "source": "manual",
            "organization_id": w.org, "owns_statuses": True})
        await door(db, w)


def _one_whole_project(w: Any) -> str:
    """One root with one grant, one board and one set of lanes. Its id."""
    [root] = _all(w.p, "SELECT id FROM pm_projects WHERE lower(personal_owner) = :e", e=w.who)
    node = str(root.id)
    grants = _all(w.p, "SELECT subject FROM pm_project_grants "
                  "WHERE project_id = CAST(:n AS uuid)", n=node)
    assert [g.subject for g in grants] == [w.who]
    views = _all(w.p, "SELECT view_type FROM pm_views WHERE project_id = CAST(:n AS uuid)", n=node)
    assert [v.view_type for v in views] == ["board"]
    lanes = _all(w.p, "SELECT name, category FROM pm_task_statuses "
                 "WHERE project_id = CAST(:n AS uuid) ORDER BY position", n=node)
    assert [tuple(lane) for lane in lanes] == list(personal.PERSONAL_SEED_STATUSES)
    return node


def _the_loser_kept_its_rows(w: Any, node: str) -> None:
    assert _count(w.p, "SELECT count(*) FROM pm_projects WHERE name = :n",
                  n=f"Before {w.tag}") == 1
    assert _count(w.p, "SELECT count(*) FROM pm_tasks WHERE project_id = CAST(:n AS uuid)",
                  n=node) == 1


@pytest.mark.parametrize("door", [_capture, _report, _gate])
async def test_the_loser_reads_the_project_of_the_winner(world, door, monkeypatch) -> None:
    w = world
    monkeypatch.setattr(decisions, "decisions_allowed", lambda _org: True)
    async with _session(w.p):
        bound = bind_tenant(w.org)
        try:
            async with tenant_session(w.org) as db:
                won = str((await personal.ensure_personal_project(db, w.who)).id)
                late = asyncio.create_task(_loser(w, door))
                await _until_a_session_waits(w)
            await asyncio.wait_for(late, _WAIT)
        finally:
            release_tenant(bound)
    assert _one_whole_project(w) == won
    _the_loser_kept_its_rows(w, won)
    if door is _gate:
        assert _count(w.p, "SELECT count(*) FROM workflow_run_pauses "
                      "WHERE run_id = CAST(:r AS uuid)", r=w.run) == 1


async def test_a_winner_that_rolls_back_leaves_the_project_to_the_loser(world) -> None:
    w = world
    async with _session(w.p):
        with pytest.raises(ZeroDivisionError):
            async with tenant_session(w.org) as db:
                gone = str((await personal.ensure_personal_project(db, w.who)).id)
                late = asyncio.create_task(_loser(w, _capture))
                await _until_a_session_waits(w)
                raise ZeroDivisionError
        await asyncio.wait_for(late, _WAIT)
    node = _one_whole_project(w)
    assert node != gone
    _the_loser_kept_its_rows(w, node)


async def test_two_first_captures_through_the_route_both_answer_201(world, monkeypatch) -> None:
    """Both requests read no project first. Then both go on at the same time."""
    w = world
    read, met, reads = personal._load_personal_project, asyncio.Barrier(2), []

    async def together(db: Any, email: str) -> Any:
        row = await read(db, email)
        reads.append(row)
        if len(reads) <= 2:
            await asyncio.wait_for(met.wait(), _WAIT)
        return row

    monkeypatch.setattr(personal, "_load_personal_project", together)
    async with _session(w.p) as call:
        made = await asyncio.gather(*(
            call(w.user, "POST", "/projects/my/tasks", {"title": t}) for t in ("one", "two")))
    assert reads[:2] == [None, None]
    assert [m.status_code for m in made] == [201, 201], [m.text for m in made]
    node = _one_whole_project(w)
    rows = _all(w.p, "SELECT title FROM pm_tasks WHERE project_id = CAST(:n AS uuid)", n=node)
    assert sorted(r.title for r in rows) == ["one", "two"]


async def test_another_violation_still_raises(world, monkeypatch) -> None:
    w = world
    async with _session(w.p):
        with monkeypatch.context() as m, pytest.raises(IntegrityError, match="null value"):
            m.setattr(personal, "PERSONAL_PROJECT_NAME", None)
            async with tenant_session(w.org) as db:
                await personal.ensure_personal_project(db, w.who)
        # A root of this address in another organization holds the key, and row
        # level security hides it. No project may come from there.
        _exec(w.p, "INSERT INTO pm_projects (name, personal_owner, created_by, source, "
              "organization_id, owns_statuses) VALUES ('x', :e, :e, 'manual', "
              "CAST(:o AS uuid), true)", e=w.who, o=w.p.org_b)
        with pytest.raises(IntegrityError, match="uq_pm_projects_personal_root"):
            async with tenant_session(w.org) as db:
                await personal.ensure_personal_project(db, w.who)


async def test_only_the_key_of_the_root_is_skipped(world) -> None:
    """A clash on another unique index, the primary key here, still raises."""
    w = world
    async with _session(w.p):
        async with tenant_session(w.org) as db:
            root = await personal.ensure_personal_project(db, w.who)
        values = {"id": str(root.id), "name": "x", "created_by": w.who, "source": "manual",
                  "organization_id": w.org, "owns_statuses": True,
                  "personal_owner": f"other-{w.who}"}
        with pytest.raises(IntegrityError, match="pm_projects_pkey"):
            async with tenant_session(w.org) as db:
                await core.insert_row(
                    db, "pm_projects", values, unless=personal.PERSONAL_ROOT_KEY)


async def test_a_member_with_a_project_costs_one_read(world) -> None:
    w = world
    async with _session(w.p), tenant_session(w.org) as db:
        first = await personal.ensure_personal_project(db, w.who)
        sent: list[str] = []

        async def execute(statement: Any, *args: Any) -> Any:
            sent.append(str(statement))
            return await db.execute(statement, *args)

        again = await personal.ensure_personal_project(SimpleNamespace(execute=execute), w.who)
    assert again.id == first.id
    assert len(sent) == 1, sent
