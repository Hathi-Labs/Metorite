"""FORGE-3 (task 5956): the person check and the project check (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §5 "The four checks", §5.1 "No
third axis" and §14.2 FORGE-3. The fence of §15: "A job runs only at a seat
of its own member".

* **The person check.** The seat is a machine record (``box_health.member_has_seat``) whose
  ``member_email`` is the caller. Else 403 ``not_your_machine``: the seat of
  another member, a connection with no machine record, and a seat of another
  organization.
* **The project check.** The visibility of the task only. A task that the
  caller cannot open answers 404, before the person check, so a 403 never
  shows that a hidden task exists.

The world, the seats and the flag are those of ``test_forge_starts_r8.py``.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_forge_checks_r8.py -v -rxs

Without the database every R8 test SKIPS, and the run reads green. A skip is
not a pass.

**The mutations (R7).** ``C`` is ``routes/projects/forge_checks.py``.

* M1. ``C`` :func:`check_person` drops the member arm (any seat of the org
  passes). ``test_a_seat_of_another_member_gets_403``.
* M2. ``agent_run_starts.check_start`` drops :func:`check_person`. Each 403
  case goes red.
* M3. The start runs :func:`check_person` before :func:`check_project`.
  ``test_a_hidden_task_is_404_before_the_seat_is_read`` and the hermetic
  order case.
"""

from __future__ import annotations

import inspect

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway.routes.projects import agent_run_starts as starts
from gateway.routes.projects import forge_checks

from tests.unit.test_agent_runs_r8 import (  # noqa: F401 — fixtures
    _count,
    _session,
    w,
    world,
)
from tests.unit.test_forge_starts_r8 import f, order  # noqa: F401 — a fixture
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)


def _refused(got) -> None:
    assert got.status_code == 403, got.text
    assert got.json()["detail"]["error"] == forge_checks.NOT_YOUR_MACHINE == "not_your_machine"


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic
# ═══════════════════════════════════════════════════════════════════════════


class TestTheOrder:

    def test_flag_then_project_then_person_then_the_write(self) -> None:
        """FORGE-3b: the route checks the flag and the caller, then calls the
        one start path. That path holds the project check, and then
        :func:`check_start` holds the archived guard and the person check."""
        from gateway.routes.projects import agent_runs

        source = inspect.getsource(starts.post_start_order)
        marks = ("_require_forge(", "MEMBER_ONLY", "start_agent_run(")
        at = [source.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))
        run = inspect.getsource(agent_runs.start_agent_run)
        assert run.index("load_visible_task(") < run.index("forge.check_start(")
        check = inspect.getsource(starts.check_start)
        marks = ("assert_task_project_open(", "check_person(")
        at = [check.index(m) for m in marks]
        assert at == sorted(at), dict(zip(marks, at, strict=True))

    def test_the_read_checks_the_flag_then_the_project(self) -> None:
        source = inspect.getsource(starts.list_start_orders)
        assert source.index("_require_forge(") < source.index("check_project(")
        assert source.index("check_project(") < source.index("_LIST_SQL")

    def test_the_person_check_reads_the_member_of_the_machine_record(self) -> None:
        from gateway.routes import box_health

        sql = box_health._MEMBER_SEAT_SQL
        assert "FROM agent_box_health" in sql
        assert "lower(h.member_email) = :me" in sql
        assert "organization_id" not in sql, "the tenant arm is FORCE RLS, never a bind"
        # SW-77a "One channel": the read lives in the writer module.
        assert "member_has_seat(" in inspect.getsource(forge_checks.check_person)

    def test_the_project_check_is_the_task_visibility(self) -> None:
        assert "load_visible_task(" in inspect.getsource(forge_checks.check_project)

    def test_the_flag_reader_fails_closed(self, monkeypatch) -> None:
        from acb_common import get_settings

        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        assert not forge_checks.forge_allowed("acme")
        assert not forge_checks.forge_allowed(None)
        monkeypatch.setattr(get_settings(), "forge_orgs", "acme, globex")
        assert forge_checks.forge_allowed("ACME")
        assert not forge_checks.forge_allowed("initech")


# ═══════════════════════════════════════════════════════════════════════════
# R8
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
class TestThePersonCheck:

    async def test_the_own_seat_passes(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_a)
        assert got.status_code == 201, got.text

    async def test_a_seat_of_another_member_gets_403(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_c)
        _refused(got)
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_an_own_connection_with_no_machine_record_gets_403(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.bare_a)
        _refused(got)

    async def test_a_seat_of_another_org_gets_403(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, f.seat_b)
        _refused(got)
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_a_seat_that_is_no_uuid_gets_404(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_a, "not-a-seat")
        assert got.status_code == 404, got.text


@_DB_GATE
class TestTheProjectCheck:

    async def test_a_task_the_member_cannot_open_gets_404(self, f) -> None:  # noqa: F811
        """``m`` has no org read and no grant on ``task_a``. Its own seat
        does not open the task."""
        async with _session(f.p) as call:
            post = await order(call, f.m, f.task_a, f.seat_m)
            read = await call(f.m, "GET", f"/projects/tasks/{f.task_a}/starts")
        assert post.status_code == 404, post.text
        assert read.status_code == 404, read.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0

    async def test_a_hidden_task_is_404_before_the_seat_is_read(self, f) -> None:  # noqa: F811
        """A seat of another member on a hidden task is 404, not 403. So the
        answer never shows that the task exists."""
        async with _session(f.p) as call:
            got = await order(call, f.m, f.task_a, f.seat_c)
        assert got.status_code == 404, got.text

    async def test_a_task_of_an_archived_project_gets_409(self, f) -> None:  # noqa: F811
        """No new agent work on a task of an archived project
        (``core.assert_task_project_open``). Nothing is written."""
        from sqlalchemy import text

        archive = ("UPDATE pm_projects SET archived_at = {} WHERE id ="
                   " (SELECT project_id FROM pm_tasks WHERE id = CAST(:t AS uuid))")
        with f.p.admin_engine.begin() as c:
            c.execute(text(archive.format("now()")), {"t": f.task_a})
        try:
            async with _session(f.p) as call:
                got = await order(call, f.a, f.task_a, f.seat_a)
        finally:
            with f.p.admin_engine.begin() as c:
                c.execute(text(archive.format("NULL")), {"t": f.task_a})
        assert got.status_code == 409, got.text
        assert _count(f.p, "SELECT count(*) FROM pm_agent_runs") == 0
        assert _count(f.p, "SELECT count(*) FROM pm_agent_run_starts") == 0

    async def test_a_task_of_another_org_gets_404(self, f) -> None:  # noqa: F811
        async with _session(f.p) as call:
            got = await order(call, f.a, f.task_b, f.seat_a)
        assert got.status_code == 404, got.text
