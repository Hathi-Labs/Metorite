"""LOG-8 (task 7220, WS-39): a row of the change log goes after one year.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.11. R8: a real Postgres,
set with ``TENANT_LADDER_DATABASE_URL``. The hook runs as the NON-privileged role of
the app, so FORCE row security and the policy of the private rows bind it.

**The criteria**, each with the change that turns it red (R7):

1. A row of 366 days goes, and a row of 364 days stays, private rows too. M1: do not
   open ``app.change_log_all``.
2. Another organization keeps its rows, also when the session bypasses row security.
   M2: no organization test in ``PRUNE_SQL``.
3. After the hook, the session reads no private row, also after a failure. M3: do not
   close the setting.
4. One run takes the batches that the limits give, the oldest rows first, and the next
   run takes the rest. M4: no loop, no limit, or the newest rows first.
5. The daily job runs the hook. It writes its line on a day with no old row too, and
   it never raises.
6. The database refuses a shorter time. M5: another number in the hook.
"""
from __future__ import annotations

import ast
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import tenant_session
from gateway import change_log_prune as prune
from gateway.jobs import worker
from sqlalchemy import text

from tests.unit import test_pm_change_log_r8 as log3
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_mcp_edge_assignees import world  # noqa: F401  (a fixture)

pytestmark = log3.w._DB_GATE

live_app, live, redis_fake = log3.live_app, log3.live, log3.redis_fake


async def _hook(db: Any) -> None:
    await prune.prune_hook(db, datetime.now(UTC).date())


def _add(live, days: int, *, private: bool = False, org: str = "", count: int = 1,
         entity: str = "task") -> str:
    """*count* rows of one task id, each *days* old. The id finds them again."""
    task = str(uuid.uuid4())
    with live.admin.begin() as c:
        c.execute(text(
            "INSERT INTO pm_change_log (organization_id, at, entity, entity_id, task_id, action,"
            " channel, is_private) SELECT CAST(:o AS uuid), clock_timestamp()"
            " - make_interval(days => :d), :e, CAST(:t AS uuid), CAST(:t AS uuid), 'create',"
            " 'app', :p FROM generate_series(1, :n)"),
            {"o": org or live.org, "d": days, "t": task, "p": private, "n": count,
             "e": entity})
    return task


def _count(live, task: str) -> int:
    with live.admin.begin() as c:
        return c.execute(text("SELECT count(*) FROM pm_change_log"
                              " WHERE task_id = CAST(:t AS uuid)"), {"t": task}).scalar_one()


@pytest.fixture
def other(live) -> str:
    org = str(uuid.uuid4())
    with live.admin.begin() as c:
        c.execute(text("INSERT INTO organization (id, slug, display_name)"
                       " VALUES (:i, :s, 'Log8')"), {"i": org, "s": f"log8-{org[:8]}"})
    return org


@pytest.fixture
def lines(monkeypatch) -> list[tuple[str, dict[str, Any]]]:
    got: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def info(self, event: str, **values: Any) -> None:
            got.append((event, values))

        warning = info

    monkeypatch.setattr(prune, "_log", _Log())
    return got


async def _private_rows(db: Any) -> int:
    return (await db.execute(text(
        "SELECT count(*) FROM pm_change_log WHERE is_private"))).scalar_one()


async def test_1_a_row_goes_after_one_year_and_not_before(live, lines) -> None:
    gone = [_add(live, 366), _add(live, 366, private=True),
            _add(live, 366, entity="tag"), _add(live, 366, entity="project")]
    kept = [_add(live, 364), _add(live, 364, private=True)]
    async with tenant_engine_scope(live.app_dsn), tenant_session(live.org) as db:
        await _hook(db)
        assert await _private_rows(db) == 0, "the hook left the private rows open"
    assert [_count(live, t) for t in (*gone, *kept)] == [0, 0, 0, 0, 1, 1]
    assert lines == [("change_log.pruned", {"deleted": 4})]


@pytest.mark.parametrize("login", ["the app role", "a login that bypasses row security"])
async def test_2_another_organization_keeps_its_rows(live, other, lines, login) -> None:
    theirs = [_add(live, 400, org=other), _add(live, 400, org=other, private=True)]
    mine = _add(live, 400)
    dsn = live.app_dsn if login == "the app role" else (
        live.admin.url.render_as_string(hide_password=False))
    async with tenant_engine_scope(dsn), tenant_session(live.org) as db:
        await _hook(db)
    assert [_count(live, t) for t in (*theirs, mine)] == [1, 1, 0]
    assert lines == [("change_log.pruned", {"deleted": 1})]


async def test_3_a_failure_closes_the_private_rows_and_loses_nothing(
    live, lines, monkeypatch) -> None:
    """The guard refuses a younger row. The other hooks then use the same session."""
    old, young = _add(live, 366, private=True), _add(live, 300, private=True)
    monkeypatch.setattr(prune, "RETENTION_DAYS", 200)
    async with tenant_engine_scope(live.app_dsn), tenant_session(live.org) as db:
        await _hook(db)
        assert await _private_rows(db) == 0
        assert [_count(live, t) for t in (old, young)] == [1, 1]
        monkeypatch.setattr(prune, "RETENTION_DAYS", 365)
        await _hook(db)
    assert [_count(live, t) for t in (old, young)] == [0, 1]
    [(event, values), (then, count)] = lines
    assert event == "change_log.prune_failed" and set(values) == {"error"}
    assert (then, count) == ("change_log.pruned", {"deleted": 1})


async def test_4_one_run_keeps_its_limits(live, lines, monkeypatch) -> None:
    monkeypatch.setattr(prune, "BATCH_ROWS", 10)
    monkeypatch.setattr(prune, "MAX_BATCHES", 3)
    newer, older = _add(live, 400, count=20), _add(live, 500, count=25)
    left = []
    async with tenant_engine_scope(live.app_dsn):
        for _ in range(3):
            async with tenant_session(live.org) as db:
                await _hook(db)
            left.append((_count(live, older), _count(live, newer)))
    assert left == [(0, 15), (0, 0), (0, 0)]
    assert [v["deleted"] for _, v in lines] == [30, 15, 0]


async def test_5_the_daily_job_runs_the_hook(live, lines, monkeypatch) -> None:
    assert worker.prune_hooks.count(prune.prune_hook) == 1
    prune.register_prune()
    assert worker.prune_hooks.count(prune.prune_hook) == 1
    monkeypatch.setattr(worker, "prune_hooks", [prune.prune_hook])
    old = _add(live, 366)
    async with tenant_engine_scope(live.app_dsn):
        for _ in range(2):
            async with tenant_session(live.org) as db:
                await worker.prune_job(db, {})
    assert _count(live, old) == 0
    assert lines == [("change_log.pruned", {"deleted": n}) for n in (1, 0)]


def test_5_the_gateway_loads_the_hook_at_start() -> None:
    main = Path(prune.__file__).with_name("main.py").read_text(encoding="utf-8")
    names = [a.name for n in ast.walk(ast.parse(main))
             if isinstance(n, ast.ImportFrom) and n.module == "gateway" for a in n.names]
    assert "change_log_prune" in names


def test_6_the_year_and_the_limits_are_those_of_the_spec() -> None:
    assert (prune.RETENTION_DAYS, prune.BATCH_ROWS, prune.MAX_BATCHES) == (365, 5000, 20)
