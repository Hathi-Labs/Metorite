"""Task 6844: the gateway builds its routes before it opens the port.

FastAPI builds the routes of an included router when a request first looks at it.
The gateway has about 1,500, so the first request of a process held the event loop for
seconds, and the MCP edge answered "Metorite is busy".

Run: ``uv run pytest tests/unit/test_gateway_route_warm.py -q``.
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import threading
import time
from typing import Any

import fastapi.routing as fr
import httpx
import pytest
from fastapi import APIRouter, FastAPI
from gateway import main


def _app() -> FastAPI:
    """Two routers, one inside the other, as the gateway has them."""
    inner, outer, app = APIRouter(), APIRouter(), FastAPI()

    @inner.get("/deep")
    async def deep() -> dict[str, bool]:
        return {"ok": True}

    @outer.get("/top")
    async def top() -> dict[str, bool]:
        return {"ok": True}

    outer.include_router(inner, prefix="/in")
    app.include_router(outer, prefix="/out")
    return app


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The thread of each route that FastAPI builds."""
    seen: list[int] = []
    real = fr._IncludedRouter._build_effective_context

    def spy(self: Any, route: Any) -> Any:
        seen.append(threading.get_ident())
        return real(self, route)

    monkeypatch.setattr(fr._IncludedRouter, "_build_effective_context", spy)
    return seen


async def test_a_request_after_the_warm_builds_no_route(built: list[int]) -> None:
    """The build runs on the thread, and no request builds a route. Mutation: let
    ``start_route_warm`` skip the walk -> the request builds them -> red."""
    app = _app()
    await main._routes_built(main.start_route_warm(app))
    assert built and threading.get_ident() not in built
    before = len(built)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t",
    ) as client:
        for path in ("/out/top", "/out/in/deep"):
            assert (await client.get(path)).json() == {"ok": True}
        assert (await client.get("/out/none")).status_code == 404
    assert len(built) == before


async def test_a_request_with_no_warm_builds_them_on_the_loop(built: list[int]) -> None:
    """The defect, and the proof that the spy sees it. When FastAPI stops to build
    late, this goes red, and the warm-up can go."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app()), base_url="http://t",
    ) as client:
        await client.get("/out/top")
    assert threading.get_ident() in built


async def test_the_wait_leaves_the_loop_free_and_has_an_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow build does not hold the loop, and after the limit the startup goes on.
    Mutation: join on the loop, or drop the limit -> red."""
    gate, beats = threading.Event(), 0
    monkeypatch.setattr(main, "_route_paths", lambda _app: gate.wait(20))
    monkeypatch.setattr(main, "ROUTE_WARM_LIMIT_S", 0.3)
    thread = main.start_route_warm(object())
    started = time.monotonic()
    waiting = asyncio.create_task(main._routes_built(thread))
    while not waiting.done():
        beats += 1
        await asyncio.sleep(0.01)
    assert thread is not None and thread.is_alive()
    assert beats > 3 and time.monotonic() - started < 10
    gate.set()
    await asyncio.to_thread(thread.join, 10)


async def test_a_thread_that_cannot_start_never_stops_the_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(main.threading, "Thread", refuse)
    thread = main.start_route_warm(_app())
    assert thread is None
    await main._routes_built(thread)


def test_the_startup_starts_the_build_first_and_waits_for_it_last() -> None:
    """The lifespan starts the thread, and its last statement before the ``yield``
    waits for it. Mutation: drop either line, or wait after the ``yield`` -> red."""
    tree = ast.parse(inspect.getsource(main.lifespan))
    body = tree.body[0].body  # type: ignore[attr-defined]
    stop = next(i for i, node in enumerate(body)
                if isinstance(node, ast.Expr) and isinstance(node.value, ast.Yield))
    assert ast.unparse(body[stop - 1]) == "await _routes_built(route_warm)"
    assert "route_warm = start_route_warm(_app)" in [ast.unparse(n) for n in body[:stop - 1]]
