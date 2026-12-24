"""No WebSocket route depends on ``get_current_user`` (task 4842, H-444).

FastAPI hands a WebSocket dependency ``request=None``, but it still fills the
``Header`` parameters. ``get_current_user`` reads the run headers
(``X-Run-Agent``, and ``X-Run-Task`` on gap 4) from ``request``. On a
WebSocket route it would see no run header. A bearer call with a run header
and no member would then resolve to ``system:internal``, not to nobody, and
branch 1a would lose its run narrowing.

This fence walks every route of the gateway app, each router it includes and
each app it mounts. It fails when the dependency tree of an
``APIWebSocketRoute`` holds ``get_current_user``. A WebSocket route
authenticates by its own token.

ONE exemption, and its own fence. The app-wide gate
``require_authenticated`` sits in the tree of every route, the WebSocket
routes too, and it calls ``get_current_user``. The gate takes
``request: Request`` with no default, so FastAPI cannot call it for a
WebSocket, and the connection fails before the endpoint runs. Measured on
2026-12-01: ``TypeError ... missing 1 required positional argument:
'request'``. So the gate's path cannot fail open.
:func:`test_the_gate_still_refuses_every_websocket` turns red when the gate
starts to serve a WebSocket, and then the exemption must go.
"""

from __future__ import annotations

from typing import Any

import acb_auth.deps as deps
import pytest
from fastapi import APIRouter, Depends, FastAPI, WebSocket
from fastapi.testclient import TestClient

# The endpoints below are defined inside the tests. With postponed
# annotations, FastAPI resolves ``ws: WebSocket`` in the module globals, so
# the names must be imported here, not inside a test.


def _is_gate(call: Any) -> bool:
    """True for the inner check of ``deps.require_authenticated``."""
    return (getattr(call, "__module__", "") == deps.__name__
            and getattr(call, "__qualname__", "") == "require_authenticated.<locals>._check")


def _calls(dependant: Any) -> list[Any]:
    """Each callable in the dependency tree of *dependant*, depth first. The
    subtree of the app-wide gate is left out (see the module docstring)."""
    out: list[Any] = []
    stack = list(dependant.dependencies)
    while stack:
        node = stack.pop()
        if _is_gate(node.call):
            continue
        out.append(node.call)
        stack.extend(node.dependencies)
    return out


def _routes(app: Any) -> list[Any]:
    """Every route that *app* serves, with each included router and each
    mount opened. FastAPI 0.141 keeps an included router as one
    ``_IncludedRouter``. Its effective contexts hold the served route, built
    with the dependencies of the include (``starlette_route``)."""
    from starlette.routing import Mount

    out: list[Any] = []
    stack = list(getattr(app, "routes", []))
    while stack:
        route = stack.pop()
        if hasattr(route, "effective_route_contexts"):
            for context in route.effective_route_contexts():
                served = getattr(context, "starlette_route", None)
                stack.append(served if served is not None else context.original_route)
            continue
        out.append(route)
        if isinstance(route, Mount):
            stack.extend(getattr(getattr(route, "app", None), "routes", None) or [])
    return out


def websocket_routes_with_get_current_user(app: Any) -> list[str]:
    """The path of each WebSocket route of *app* whose tree holds
    ``get_current_user``."""
    from fastapi.routing import APIWebSocketRoute

    return sorted(
        route.path for route in _routes(app)
        if isinstance(route, APIWebSocketRoute)
        and deps.get_current_user in _calls(route.dependant)
    )


def test_no_websocket_route_of_the_gateway_depends_on_get_current_user():
    """The gateway serves no WebSocket today (FO-70d deleted the one of the
    WhatsApp calls). A known HTTP route shows that the walk reads the app, and
    the next test shows that it finds a WebSocket route."""
    from gateway.main import app

    assert "/whatsapp/webhook" in {getattr(r, "path", None) for r in _routes(app)}
    assert websocket_routes_with_get_current_user(app) == []


def test_the_fence_turns_red_for_a_websocket_route_on_get_current_user():
    """R7. A throwaway app with WebSocket routes on ``get_current_user``:
    directly, through another dependency, through an included router and in
    a mounted sub-app. The fence names all four. It does not name the clean
    route, or the route behind the gate alone (the one exemption)."""
    app = FastAPI()
    sub = FastAPI()

    @app.websocket("/direct")
    async def direct(ws: WebSocket, user=Depends(deps.get_current_user)) -> None:
        await ws.close()

    async def who(user=Depends(deps.get_current_user)):
        return user

    @app.websocket("/nested")
    async def nested(ws: WebSocket, user=Depends(who)) -> None:
        await ws.close()

    @app.websocket("/gate-only", dependencies=[deps.require_authenticated()])
    async def gate_only(ws: WebSocket) -> None:
        await ws.close()

    @sub.websocket("/mounted")
    async def mounted(ws: WebSocket, user=Depends(deps.get_current_user)) -> None:
        await ws.close()

    @app.websocket("/clean")
    async def clean(ws: WebSocket) -> None:
        await ws.close()

    router = APIRouter(prefix="/included")

    @router.websocket("/socket")
    async def included(ws: WebSocket) -> None:
        await ws.close()

    app.include_router(router, dependencies=[Depends(deps.get_current_user)])
    app.mount("/sub", sub)
    assert websocket_routes_with_get_current_user(app) == [
        "/direct", "/included/socket", "/mounted", "/nested"]


def test_the_gate_still_refuses_every_websocket(monkeypatch):
    """The fence of the one exemption. Behind the app-wide gate, a WebSocket
    with a VALID bearer and a run header, and no member, never reaches its
    endpoint, even on a public path. When this turns red, remove the
    exemption in ``_calls``."""
    monkeypatch.setattr(deps, "_get_internal_token", lambda: "tok")
    reached: list[str] = []
    app = FastAPI(dependencies=[deps.require_authenticated(public=["/ws"])])

    @app.websocket("/ws")
    async def socket(ws: WebSocket) -> None:
        reached.append("endpoint")
        await ws.accept()
        await ws.close()

    client = TestClient(app)
    refused = pytest.raises(TypeError, match="missing 1 required positional argument: 'request'")
    call = {"Authorization": "Bearer tok", "X-Run-Agent": "planner"}
    with refused, client.websocket_connect("/ws", headers=call):
        pass
    assert reached == []


def test_a_feature_gated_router_cannot_serve_a_websocket() -> None:
    """``require_feature_router`` takes an HTTP ``Request``, and FastAPI gives
    none to a WebSocket route. So the handshake dies before any handler, and an
    exemption of the path does not help. A WebSocket route needs a router with
    no feature gate, and its own token check. When this test fails, a gated
    router serves a WebSocket, and then that rule can go."""
    gated = APIRouter(prefix="/x", dependencies=[
        deps.require_feature_router("whatsapp", exempt=["/x/ws"])])
    reached: list[str] = []

    @gated.websocket("/ws")
    async def socket(ws: WebSocket) -> None:
        reached.append("endpoint")
        await ws.accept()

    app = FastAPI()
    app.include_router(gated)
    with (pytest.raises(TypeError, match="request"),
          TestClient(app).websocket_connect("/x/ws")):
        pass
    assert reached == []
