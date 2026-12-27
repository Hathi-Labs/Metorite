"""The least ``statement_timeout`` of a statement under a deadline (task 6906).

Postgres runs the timer from Parse to Sync, and asyncpg prepares a statement
with no Sync. With a limit of about 1 ms the time ends inside the prepare, and
asyncpg closes the connection. The member then gets a server error, and not the
text about the time limit (task 6880). So each limit that comes from a rest of
time goes through ``acb_common.db.statement_ms``.

Mutation: put ``str(max(1, int(left * 1000)))`` back in one place. The test of
that place goes red, and so does the source scan.
"""

from __future__ import annotations

import ast
import contextlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.db import MIN_STATEMENT_MS, statement_ms
from gateway.datasets import store as datasets
from gateway.kb_entities import graph
from gateway.routes.crm import aggregate
from gateway.routes.email.automation import insights
from gateway.routes.email.transport import search
from gateway.routes.projects import plan_order
from gateway.routes.workflows import record_condition
from gateway.studio import objects_store
from sqlalchemy.exc import DBAPIError

_ROOT = Path(__file__).resolve().parents[2]
_NOW = 100.0
#: A rest of time that is shorter than the prepare of a statement.
_REST = 0.0005


class _Db:
    """A session that keeps the limits. Each read gives no row."""

    def __init__(self) -> None:
        self.limits: list[str] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        if "'statement_timeout', :ms" in str(stmt):
            self.limits.append(params["ms"])
        return SimpleNamespace(fetchall=list, scalar=lambda: "0")

    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        yield


@pytest.fixture
def clock(monkeypatch) -> SimpleNamespace:
    """The clock of each module. A test moves ``at``."""
    hand = SimpleNamespace(at=_NOW)
    hand.monotonic = lambda: hand.at
    for module in (aggregate, graph, plan_order, search, insights):
        monkeypatch.setattr(module, "time", hand)
    monkeypatch.setattr(record_condition, "_clock", hand.monotonic)
    return hand


def test_the_floor_and_the_time_above_it() -> None:
    assert [statement_ms(s) for s in (-1.0, 0.0, _REST, 0.05, 2.0)] == ["50", "50", "50", "50", "2000"]
    assert MIN_STATEMENT_MS == 50


async def test_a_long_crm_total_with_no_time_left_gets_the_floor(clock) -> None:
    db = _Db()
    for deadline in (_NOW - 1, _NOW + _REST, _NOW + 3):
        await aggregate._keep_deadline(db, deadline)
    assert db.limits == ["50", "50", "3000"]


async def test_the_name_scorer_gets_the_floor(clock) -> None:
    db = _Db()
    assert await graph._arm(db, _NOW + _REST) and await graph._arm(db, _NOW + 3)
    assert db.limits == ["50", "3000"]
    assert not await graph._arm(db, _NOW), "no time is left, so it sets no limit"
    assert len(db.limits) == 2


async def test_the_plan_order_read_gets_the_floor(clock) -> None:
    db = _Db()
    budget = plan_order._Budget(db, 2_000)
    await budget.execute("SELECT 1")
    clock.at = _NOW + 2 - _REST
    await budget.execute("SELECT 1")
    assert db.limits == ["2000", "50"]
    clock.at = _NOW + 2
    with pytest.raises(TimeoutError):
        await budget.execute("SELECT 1")
    assert len(db.limits) == 2


async def test_the_condition_of_a_workflow_gets_the_floor(clock, monkeypatch) -> None:
    db = _Db()

    @contextlib.asynccontextmanager
    async def session(_org: str) -> Any:
        yield db

    async def read(_db: Any, **_: Any) -> str:
        return record_condition.NO

    monkeypatch.setattr(record_condition, "_tenant_session", session)
    monkeypatch.setattr(record_condition, "_read", read)
    for end in (_NOW - 1, _NOW + _REST, _NOW + 3):
        await record_condition._of_owner("o", "m", "p", "l", "r", 1, set(), end)
    assert db.limits == ["50", "50", "3000"]


async def test_a_query_of_a_data_set_gets_the_floor(monkeypatch) -> None:
    db = _Db()

    @contextlib.asynccontextmanager
    async def session(_org: str) -> Any:
        yield db

    async def none(*_: Any) -> None:
        return None

    monkeypatch.setattr(datasets, "tenant_session", session)
    monkeypatch.setattr(datasets, "datasets_allowed", lambda _org: True)
    monkeypatch.setattr(datasets, "is_handle", lambda _handle: True)
    monkeypatch.setattr(datasets, "_readable", none)
    caller = SimpleNamespace(organization_id="o", email="m@example.com")
    for ms in (0, 1, 3_000):
        assert await datasets.query_set(caller, "h", lambda _set: None, timeout_ms=ms) is None
    assert db.limits == ["50", "50", "3000"]


async def test_the_second_vector_read_of_the_mail_search_gets_the_floor(clock, monkeypatch) -> None:
    db = _Db()
    monkeypatch.setattr(search, "vector_bits_sql", lambda *_, **__: "SELECT 1")
    inner = db.execute

    async def execute(stmt: Any, params: Any = None) -> Any:
        if str(stmt) == "SELECT 1":  # the first read takes all of its time
            clock.at = _NOW + search.VECTOR_STATEMENT_MS / 1000 + 1
        return await inner(stmt, params)

    db.execute = execute  # type: ignore[method-assign]
    assert await search._bits_rows(db, "true", "true", {"limit": 5}, "x") == []
    assert db.limits == [str(search.VECTOR_STATEMENT_MS), "50"]


async def test_the_count_of_unread_mail_gets_the_floor(clock, monkeypatch) -> None:
    db = _Db()
    budget = insights.UNREAD_BUDGET_MS / 1000
    inner = db.execute

    async def execute(stmt: Any, params: Any = None) -> Any:
        got = await inner(stmt, params)
        if "AS is_on" in str(stmt):
            clock.at = _NOW + budget - _REST
            return SimpleNamespace(fetchall=lambda: [SimpleNamespace(is_on=True, account_id="a")])
        return got

    async def count(*_: Any) -> Any:
        return SimpleNamespace(waiting=0, gave_up=0)

    db.execute = execute  # type: ignore[method-assign]
    monkeypatch.setattr(insights, "count_unread", count)
    got = await insights._in_budget(
        db, "x", lambda limit: insights._count_boxes(db, "FROM x", {}, limit))
    assert got is not None
    assert db.limits == [str(insights.UNREAD_BUDGET_MS), "50", "0"], "the last one is the old limit"


async def test_a_guard_that_lost_its_connection_does_not_read_as_not_ready(monkeypatch) -> None:
    """``_warm_f8`` keeps a slow guard as "not ready", and the query goes on.
    With a dead session the query cannot go on, so the first error goes up.
    Mutation: drop the raise. Then nothing raises and the org is cached."""
    ready: dict[str, Any] = {}
    monkeypatch.setattr(objects_store, "num_f8_org", lambda: "o")
    monkeypatch.setattr(objects_store, "_F8_READY", ready)

    def fault(lost: bool) -> Any:
        @contextlib.asynccontextmanager
        async def limit(*_: Any) -> Any:
            raise DBAPIError("SELECT 1", {}, Exception("x"), connection_invalidated=lost)
            yield

        return limit

    monkeypatch.setattr(objects_store, "_time_limit", fault(lost=True))
    with pytest.raises(DBAPIError):
        await objects_store._warm_f8(_Db(), objects_store._clock() + 5)
    assert not ready
    monkeypatch.setattr(objects_store, "_time_limit", fault(lost=False))
    await objects_store._warm_f8(_Db(), objects_store._clock() + 5)
    assert ready["o"][0] is False


def _raw_limits(source: str) -> list[int]:
    """The lines where a bind ``ms`` takes a rest of time with no floor: a
    ``max(...)``, a clock or a name ``left``, outside of ``statement_ms``."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if not (isinstance(key, ast.Constant) and key.value == "ms"):
                continue
            if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "statement_ms":
                continue
            names = {n.id for n in ast.walk(value) if isinstance(n, ast.Name)}
            names |= {n.attr for n in ast.walk(value) if isinstance(n, ast.Attribute)}
            if names & {"max", "left", "left_ms", "monotonic", "_clock"}:
                found.append(value.lineno)
    return found


def test_no_source_file_gives_a_statement_a_raw_rest_of_time() -> None:
    """It reads the bind itself, and only for the names of ``_raw_limits``. A
    value that a file first puts in another name is not seen, so the tests
    above hold the places that exist. The one with no test of its own is the
    sweep of the graph. It skips a form with less than ``STUDIO_MIN_S`` left,
    so its limit is never near the floor."""
    bad, seen = [], 0
    for root in ("apps", "packages"):
        for path in sorted((_ROOT / root).rglob("*.py")):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            if "statement_timeout" in source:
                seen += "statement_ms(" in source
                bad += [f"{path.relative_to(_ROOT)}:{line}" for line in _raw_limits(source)]
    assert seen >= 9, "the scan found fewer files with statement_ms than exist today"
    assert not bad, f"use acb_common.db.statement_ms: {bad}"


def test_the_scan_finds_each_old_form() -> None:
    for old in ('str(max(1, int((end - _clock()) * 1000)))', "str(left)", "str(max(1, left))",
                "str(int((end - time.monotonic()) * 1000))"):
        assert _raw_limits(f'x = {{"ms": {old}}}') == [1], old
    for good in ("statement_ms(end - _clock())", "old", '"500"', "str(STATEMENT_MS)"):
        assert _raw_limits(f'x = {{"ms": {good}}}') == [], good
