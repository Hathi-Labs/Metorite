"""WS-MCP MCAP-6c (task 7143): one notice for each outage of a machine (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-6.

The step of the sweep runs on the promoted catalog as the NON-privileged app
role, so FORCE RLS holds. The world is the one of ``test_machine_state_r8.py``:
two organizations that hold one member address.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_machine_outages_r8.py -v -rs

Without the database the R8 tests SKIP, and a skip is not a pass.

Mutations (R7). ``O`` is ``gateway/routes/projects/machine_outages.py`` and
``W`` is ``gateway/agent_run_sweep.py``.

* N1. ``O`` ``_OPEN_SQL``: write ``told = false`` in the conflict arm.
  ``test_a_machine_that_a_person_takes_back_is_the_same_outage``.
* N2. ``O`` ``_END_SQL``: drop ``ended_at IS NULL``.
  ``test_two_processes_send_one_notice``.
* N3. ``O`` ``tell``: end an outage of a ``resting`` machine.
  ``test_released_work_keeps_the_outage_open_until_it_is_back``.
* N4. ``O`` ``_ended``: drop the check of ``ACTIVE``.
  ``test_a_machine_that_a_person_set_aside_sends_nothing_more``.
* N5. ``O`` ``_ended``: drop the check of ``told``.
  ``test_a_person_who_can_open_no_task_hears_nothing``.
* N6. ``W`` ``run_org``: drop the check of the flag. ``test_the_sweep_runs_it_behind_the_flag``.
* N7. ``O`` ``_went_down``: say ``silent_since``.
  ``test_each_member_of_a_shared_server_hears_of_their_own_agents``.
* N8. ``O`` ``tell``: drop the ``except``. ``test_one_machine_that_fails_hides_no_other``.
* N9. the migration and ``generated/04``: drop FORCE. ``test_rls_is_enabled_and_forced``.
"""
from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway import agent_run_sweep as sweep
from gateway.reach.interrupt_push import PUSHED
from gateway.routes.projects import machine_outages, machine_state
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_runs_r8 import _rows
from tests.unit.test_machine_state_r8 import (  # noqa: F401
    _DB_GATE,
    HOME,
    IN_USE,
    ISHAAN,
    MIN,
    OUT,
    VJ,
    _client,
    _close,
    _outage,
    _run,
    app_engine,
    promoted,
    w,
    world,
)

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
DOWN_VJ = "metorite-home seems down since 28 Dec 05:49 UTC. 7 agents stopped."


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_tenant_scoped() -> None:
    """R5 and R6. The file is found by content (R1)."""
    found = [p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
             if "CREATE TABLE IF NOT EXISTS agent_machine_outages" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    sql = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                    if not line.lstrip().startswith("--"))
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ",
                 "ALTER COLUMN", "GRANT"):
        assert word not in sql.upper(), word
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"agent_machine_outages"}
    assert "FORCE  ROW LEVEL SECURITY" in sql and "ENABLE ROW LEVEL SECURITY" in sql


def test_the_notice_is_a_bell_only() -> None:
    """No push goes to a phone, and no mail goes out."""
    assert machine_outages.OUTAGE_KIND not in PUSHED


def test_the_words_say_what_metorite_knows() -> None:
    sure = machine_outages.down_text(HOME, machine_state.SOURCE_REPORT, OUT, 1)
    assert sure.startswith("metorite-home is down since 28 Dec 05:49 UTC. 1 agent stopped.")
    assert machine_outages.down_text(HOME, machine_state.SOURCE_RUNS, OUT, 7).startswith(DOWN_VJ)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_machine_outages_r8.py" in r8_lists.must_run()


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean(request):
    if "w" not in request.fixturenames:
        yield
        return
    engine = request.getfixturevalue("w").p.admin_engine

    def wipe() -> None:
        with engine.begin() as c:
            for table in ("agent_machine_outages", "pm_notifications"):
                c.execute(text(f"DELETE FROM {table}"))

    wipe()
    yield
    wipe()


async def _tell(w: Any, at: Any = None, *, org: str | None = None, times: int = 1) -> Any:  # noqa: F811
    """One pass of the step, or *times* passes at the same time."""
    if at is not None:
        w.at(at)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):

        async def once() -> Any:
            async with sweep.tenant_session(org or w.a) as db:
                return await machine_outages.tell(db, org=org or w.a, actor=sweep.SWEEP_ACTOR)

        return await asyncio.gather(*(once() for _ in range(times)))


def _bells(w: Any) -> list[tuple[str, str]]:  # noqa: F811
    """Each notice of this step: who got it and its words."""
    return [(r.recipient, r.excerpt) for r in _rows(
        w.p, "SELECT recipient, excerpt FROM pm_notifications WHERE excerpt LIKE '%down since%'"
             " OR excerpt LIKE '%is back.%' ORDER BY created_at, recipient")]


@_DB_GATE
class TestTheTable:
    def test_rls_is_enabled_and_forced(self, w) -> None:  # noqa: F811
        [row] = _rows(w.p, "SELECT relrowsecurity AS e, relforcerowsecurity AS f FROM pg_class"
                           " WHERE oid = to_regclass('agent_machine_outages')")
        assert (row.e, row.f) == (True, True)


@_DB_GATE
class TestTheNotices:
    async def test_one_notice_for_the_outage_and_one_when_it_is_back(self, w) -> None:  # noqa: F811
        _outage(w)
        assert await _tell(w, OUT + 29 * MIN) == [(0, 0, 0)]
        assert await _tell(w, OUT + 30 * MIN) == [(1, 0, 0)]
        for minutes in (35, 40, 600):
            assert await _tell(w, OUT + minutes * MIN) == [(0, 0, 0)]
        [(who, words)] = _bells(w)
        assert who == VJ and words.startswith(DOWN_VJ)
        _run(w, "new", OUT + 700 * MIN)
        assert await _tell(w, OUT + 701 * MIN) == [(0, 1, 0)]
        assert await _tell(w, OUT + 706 * MIN) == [(0, 0, 0)]
        assert _bells(w)[1:] == [(VJ, machine_outages.back_text(HOME))]

    async def test_a_second_outage_is_a_new_notice(self, w) -> None:  # noqa: F811
        _outage(w)
        await _tell(w, OUT + 30 * MIN)
        for label in ("x", "y"):
            _run(w, label, OUT + 700 * MIN)
        await _tell(w, OUT + 701 * MIN)
        assert await _tell(w, OUT + 740 * MIN) == [(1, 0, 0)]
        assert "2 agents stopped." in _bells(w)[-1][1]

    async def test_two_processes_send_one_notice(self, w) -> None:  # noqa: F811
        _outage(w)
        sent = await _tell(w, OUT + 30 * MIN, times=4)
        assert sorted(sent) == [(0, 0, 0)] * 3 + [(1, 0, 0)]
        _run(w, "new", OUT + 700 * MIN)
        sent = await _tell(w, OUT + 701 * MIN, times=4)
        assert sorted(sent) == [(0, 0, 0)] * 3 + [(0, 1, 0)]
        assert len(_bells(w)) == 2

    async def test_released_work_keeps_the_outage_open_until_it_is_back(self, w) -> None:  # noqa: F811
        runs = [_run(w, label, OUT) for label in ("one", "two")]
        await _tell(w, OUT + 30 * MIN)
        for run in runs:
            _close(w, run, OUT + 60 * MIN, last=OUT)
        assert await _tell(w, OUT + 61 * MIN) == [(0, 0, 0)]
        _run(w, "new", OUT + 700 * MIN)
        assert await _tell(w, OUT + 701 * MIN) == [(0, 1, 0)]

    async def test_a_machine_that_a_person_set_aside_sends_nothing_more(self, w) -> None:  # noqa: F811
        _outage(w)
        await _tell(w, OUT + 30 * MIN)
        w.at(OUT + 60 * MIN)
        async with _client(w) as call:
            answer = await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": False})
        assert answer.json()["state"] == "not_in_use"
        assert await _tell(w) == [(0, 0, 0)]
        _run(w, "new", OUT + 700 * MIN)
        assert await _tell(w, OUT + 701 * MIN) == [(0, 0, 0)]
        assert len(_bells(w)) == 1

    async def test_a_machine_that_a_person_takes_back_is_the_same_outage(self, w) -> None:  # noqa: F811
        """Mutation: set ``told = false`` in the conflict arm of ``_OPEN_SQL``."""
        _outage(w)
        await _tell(w, OUT + 30 * MIN)
        for minutes, in_use in ((60, False), (65, True)):
            w.at(OUT + minutes * MIN)
            async with _client(w) as call:
                await call(w.vj, "POST", IN_USE, {"host": HOME, "in_use": in_use})
            assert await _tell(w) == [(0, 0, 0)]
        assert len(_bells(w)) == 1
        _run(w, "new", OUT + 700 * MIN)
        assert await _tell(w, OUT + 701 * MIN) == [(0, 1, 0)]

    async def test_a_machine_that_only_rests_sends_nothing(self, w) -> None:  # noqa: F811
        _run(w, "one", OUT)
        assert await _tell(w, OUT + 40 * MIN) == [(0, 0, 0)]
        assert _bells(w) == []


@_DB_GATE
class TestWhoHearsIt:
    async def test_each_member_of_a_shared_server_hears_of_their_own_agents(self, w) -> None:  # noqa: F811
        """The count and the time of a colleague do not leave (D12)."""
        _outage(w)
        for label in ("a", "b"):
            _run(w, label, OUT - 9 * MIN, member=ISHAAN)
        assert await _tell(w, OUT + 30 * MIN) == [(2, 0, 0)]
        words = dict(_bells(w))
        assert words[VJ].startswith(DOWN_VJ)
        assert "since 28 Dec 05:40 UTC. 2 agents stopped." in words[ISHAAN]

    async def test_a_person_who_can_open_no_task_hears_nothing(self, w) -> None:  # noqa: F811
        """The runs stand on a project that the member lost."""
        for label in ("a", "b"):
            _run(w, label, OUT, member=ISHAAN, task=w.private[0], host="Mac", kind="computer")
        assert await _tell(w, OUT + 40 * MIN) == [(0, 0, 0)]
        _run(w, "c", OUT + 700 * MIN, member=ISHAAN, host="Mac", kind="computer")
        assert await _tell(w, OUT + 701 * MIN) == [(0, 0, 0)]
        assert _bells(w) == []

    async def test_a_person_who_left_opens_no_outage(self, w) -> None:  # noqa: F811
        """A purge takes the address away, and the sweep never writes it back.
        Mutation: drop the EXISTS of ``_OPEN_SQL``."""
        for label in ("a", "b"):
            _run(w, label, OUT, member=ISHAAN, host="Mac", kind="computer")

        def status(word: str) -> None:
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE app_user SET status = :s WHERE lower(email) = :e"),
                          {"s": word, "e": ISHAAN})

        status("removed")
        try:
            assert await _tell(w, OUT + 40 * MIN) == [(0, 0, 0)]
        finally:
            status("active")
        assert _rows(w.p, "SELECT 1 FROM agent_machine_outages") == []

    async def test_another_organization_hears_nothing(self, w) -> None:  # noqa: F811
        _outage(w)
        assert await _tell(w, OUT + 30 * MIN, org=w.b) == [(0, 0, 0)]
        assert await _tell(w, OUT + 30 * MIN) == [(1, 0, 0)]
        [row] = _rows(w.p, "SELECT organization_id, member_email, host_key, told, ended_at"
                           " FROM agent_machine_outages")
        assert (str(row.organization_id), row.member_email, row.host_key, row.told, row.ended_at) == (
            str(w.a), VJ, HOME, True, None)

    async def test_one_machine_that_fails_hides_no_other(self, w, monkeypatch) -> None:  # noqa: F811
        _outage(w)
        _outage(w, host="Second")
        real = machine_outages.notify

        async def broken(db: Any, **kw: Any) -> Any:
            if kw["excerpt"].startswith(HOME):
                raise RuntimeError("no bell")
            return await real(db, **kw)

        monkeypatch.setattr(machine_outages, "notify", broken)
        assert await _tell(w, OUT + 30 * MIN) == [(1, 0, 1)]
        monkeypatch.setattr(machine_outages, "notify", real)
        # The failed one wrote nothing, so the next tick sends it.
        assert await _tell(w, OUT + 35 * MIN) == [(1, 0, 0)]
        assert len(_bells(w)) == 2


@_DB_GATE
class TestTheSweep:
    async def test_the_sweep_runs_it_behind_the_flag(self, w, monkeypatch) -> None:  # noqa: F811
        from acb_common import get_settings

        _outage(w)
        w.at(OUT + 30 * MIN)

        async def tick() -> sweep.TickResult:
            result = sweep.TickResult()
            async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
                await sweep.run_org(str(w.a), result)
            return result

        monkeypatch.setattr(get_settings(), "agent_machine_state_orgs", "")
        off = await tick()
        assert (off.machines_down, off.failed) == (0, 0)
        assert _bells(w) == [] and _rows(w.p, "SELECT 1 FROM agent_machine_outages") == []
        monkeypatch.setattr(get_settings(), "agent_machine_state_orgs", str(w.a))
        on = await tick()
        assert (on.machines_down, on.failed) == (1, 0)
        w.at(OUT + 30 * MIN + timedelta(seconds=300))
        assert (await tick()).machines_down == 0
        assert len(_bells(w)) == 1
