"""CIV-4e-2 (task 4499): two scopes of one url at once share one scope.

``tests/unit/_tenant_ladder.py::tenant_engine_scope`` points the shared engine
of ``acb_common.db`` at a DSN through DATABASE_URL. ``asyncio.gather`` of two
requests, each in its own scope, interleaved: the first scope to end disposed
the engine and took DATABASE_URL away while the other request still ran. That
request built an engine from the default DSN and failed with "Connect call
failed ('127.0.0.1', 5432)" (pr-check run 46780912865, shard 1,
test_agent_limit_alerts_r8.py::TestOneBell::test_two_concurrent_first_reports_send_one_bell).

This file needs no database. A fake engine stands for the real one.
"""
from __future__ import annotations

import asyncio
import os

import pytest
from acb_common import db as shared

from tests.unit import _tenant_ladder
from tests.unit._tenant_ladder import tenant_engine_scope

_URL = "postgresql+asyncpg://acb:acb@db.invalid:6000/acb_tenant_gw0"
_OTHER = "postgresql+asyncpg://acb:acb@db.invalid:6000/acb_other"


class _Engine:
    def __init__(self, name: str) -> None:
        self.name = name
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(shared, "_ENGINE", None)
    monkeypatch.setattr(shared, "_SESSION_FACTORY", None)
    yield
    assert _tenant_ladder._FRAMES == [], _tenant_ladder._FRAMES


async def test_the_first_scope_to_end_leaves_the_other_its_url_and_engine() -> None:
    first_done = asyncio.Event()
    seen: dict[str, object] = {}

    async def first() -> None:
        async with tenant_engine_scope(_URL):
            shared._ENGINE = _Engine("built by the first request")
            await asyncio.sleep(0)
        first_done.set()

    async def second() -> None:
        async with tenant_engine_scope(_URL):
            await first_done.wait()
            seen["url"] = os.environ.get("DATABASE_URL")
            seen["engine"] = shared._ENGINE

    await asyncio.gather(first(), second())
    assert seen["url"] == _URL, "the first scope took DATABASE_URL away"
    engine = seen["engine"]
    assert isinstance(engine, _Engine), "the first scope dropped the engine of the second"
    # The last scope out disposed it and gave the environment back.
    assert engine.disposed
    assert "DATABASE_URL" not in os.environ
    assert shared._ENGINE is None


async def test_a_nested_scope_of_another_url_keeps_the_old_rule() -> None:
    async with tenant_engine_scope(_URL):
        outer = shared._ENGINE = _Engine("outer")
        async with tenant_engine_scope(_OTHER):
            assert os.environ["DATABASE_URL"] == _OTHER
            assert outer.disposed, "a scope of another url disposes what it finds"
            shared._ENGINE = _Engine("inner")
        assert os.environ["DATABASE_URL"] == _URL
        assert shared._ENGINE is None
    assert "DATABASE_URL" not in os.environ


async def test_one_scope_alone_behaves_as_before(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://x@db.invalid/before")
    found = shared._ENGINE = _Engine("found before the scope")
    async with tenant_engine_scope(_URL):
        assert found.disposed and shared._ENGINE is None
        assert os.environ["DATABASE_URL"] == _URL
        mine = shared._ENGINE = _Engine("mine")
    assert mine.disposed
    assert os.environ["DATABASE_URL"] == "postgresql+asyncpg://x@db.invalid/before"


async def test_an_end_below_an_open_scope_of_another_url_never_moves_it() -> None:
    """The verifier's order. A1 and A2 share url A. Inside A2 a scope of url B
    opens and builds its engine. A1 ends while B is still open. B must keep url
    B and its engine: a count shared by all scopes once took B's share, and B's
    next query read database A with no error."""
    b_open = asyncio.Event()
    a1_done = asyncio.Event()
    seen: dict[str, object] = {}

    async def a1() -> None:
        async with tenant_engine_scope(_URL):
            await b_open.wait()
        a1_done.set()

    async def a2() -> None:
        async with tenant_engine_scope(_URL):
            async with tenant_engine_scope(_OTHER):
                engine_b = shared._ENGINE = _Engine("B")
                b_open.set()
                await a1_done.wait()
                seen["url_in_b"] = os.environ.get("DATABASE_URL")
                seen["engine_in_b"] = shared._ENGINE
                seen["b_disposed"] = engine_b.disposed
            seen["url_after_b"] = os.environ.get("DATABASE_URL")
            seen["engine_b_after"] = engine_b.disposed

    await asyncio.gather(a1(), a2())
    assert seen["url_in_b"] == _OTHER, "an end of scope A moved open scope B to url A"
    assert isinstance(seen["engine_in_b"], _Engine) and not seen["b_disposed"], (
        "an end of scope A disposed the engine of open scope B")
    assert seen["url_after_b"] == _URL and seen["engine_b_after"] is True
    assert "DATABASE_URL" not in os.environ


async def test_a_scope_disposes_an_engine_built_outside_any_scope(monkeypatch) -> None:
    """Setup outside any scope built the engine, and DATABASE_URL already holds
    the url. No frame is open, so the scope pushes its own and disposes what
    it finds. It never joins only because DATABASE_URL matches."""
    monkeypatch.setenv("DATABASE_URL", _URL)
    found = shared._ENGINE = _Engine("built outside any scope")
    async with tenant_engine_scope(_URL):
        assert found.disposed, "the scope kept an engine built outside any scope"
        assert shared._ENGINE is None
    assert os.environ["DATABASE_URL"] == _URL


async def test_a_nested_scope_of_the_same_url_in_one_task_disposes_as_before() -> None:
    """The rule that test_deployment_resolve_cache.py pins: a scope nested in
    the same task disposes the engine that the outer scope built. Only a
    concurrent scope of another task joins."""
    async with tenant_engine_scope(_URL):
        outer = shared._ENGINE = _Engine("outer")
        async with tenant_engine_scope(_URL):
            assert outer.disposed, "a nested scope of the same task joined"
            assert shared._ENGINE is None
            shared._ENGINE = _Engine("inner")
        assert os.environ["DATABASE_URL"] == _URL
    assert "DATABASE_URL" not in os.environ


async def test_a_task_started_inside_a_scope_nests_and_does_not_join() -> None:
    """``_in_scope`` runs its work in a task that it starts inside the scope.
    A scope in that task is nested in the outer one, so it disposes too."""
    async with tenant_engine_scope(_URL):
        outer = shared._ENGINE = _Engine("outer")

        async def child() -> bool:
            async with tenant_engine_scope(_URL):
                return outer.disposed

        assert await asyncio.create_task(child()), "a scope in a child task joined"
