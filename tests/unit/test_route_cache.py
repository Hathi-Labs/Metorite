"""The route cache of the test set-up changes the speed of a test app only.

It covers ``tests/_route_cache.py`` (task 5747).
"""

from __future__ import annotations

import inspect
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException, routing
from fastapi.testclient import TestClient

from tests import _route_cache


def _who() -> str:
    return "nobody"


def _refuse() -> None:
    raise HTTPException(status_code=403)


@pytest.fixture
def router() -> APIRouter:
    inner = APIRouter(prefix="/inner")

    @inner.get("/{number}")
    def read(number: int, who: Annotated[str, Depends(_who)]) -> dict[str, object]:
        return {"number": number, "who": who}

    outer = APIRouter(prefix="/outer")
    outer.include_router(inner)
    return outer


def _app(router: APIRouter, who: str | None = None, **how) -> TestClient:
    app = FastAPI()
    app.include_router(router, **how)
    if who is not None:
        app.dependency_overrides[_who] = lambda: who
    return TestClient(app)


@pytest.fixture
def builds(monkeypatch) -> list[str]:
    """The path of each route that FastAPI builds."""
    seen: list[str] = []
    real = routing._populate_api_route_state

    def count(route, path, *args, **kwargs):
        seen.append(path)
        return real(route, path, *args, **kwargs)

    monkeypatch.setattr(routing, "_populate_api_route_state", count)
    return seen


def test_the_seam_of_fastapi_is_still_there() -> None:
    """A FastAPI release that moves it makes the suite slow again, with no error."""
    assert inspect.getmodule(routing._EffectiveRouteContext.from_api_route) is _route_cache


def test_a_second_app_does_not_build_the_route_again(router, builds) -> None:
    assert _app(router).get("/outer/inner/7").status_code == 200
    assert set(builds) == {"/outer/inner/{number}"}
    builds.clear()
    for _ in range(3):
        assert _app(router).get("/outer/inner/7").json() == {"number": 7, "who": "nobody"}
    assert builds == []


def test_each_app_keeps_its_own_overrides(router) -> None:
    ann, plain, ben = _app(router, "ann"), _app(router), _app(router, "ben")
    for client, who in ((ann, "ann"), (ben, "ben"), (plain, "nobody"), (ann, "ann")):
        assert client.get("/outer/inner/7").json()["who"] == who


def test_an_override_that_comes_after_a_request_still_counts(router) -> None:
    client = _app(router)
    assert client.get("/outer/inner/7").json()["who"] == "nobody"
    client.app.dependency_overrides[_who] = lambda: "late"
    assert client.get("/outer/inner/7").json()["who"] == "late"


def test_another_way_to_include_the_router_is_another_route(router) -> None:
    assert _app(router).get("/outer/inner/7").status_code == 200
    guarded = _app(router, dependencies=[Depends(_refuse)])
    assert guarded.get("/outer/inner/7").status_code == 403
    moved = _app(router, prefix="/v2")
    assert moved.get("/v2/outer/inner/7").status_code == 200
    assert moved.get("/outer/inner/7").status_code == 404
    assert _app(router).get("/outer/inner/7").status_code == 200


def test_a_route_that_is_added_later_is_served(router) -> None:
    client = _app(router)
    assert client.get("/outer/late").status_code == 404
    router.add_api_route("/late", lambda: "here")
    assert client.get("/outer/late").json() == "here"


def test_a_bad_value_is_still_refused(router) -> None:
    _app(router).get("/outer/inner/7")
    assert _app(router).get("/outer/inner/seven").status_code == 422


def test_the_cache_of_a_route_stays_small(router) -> None:
    for number in range(9):
        assert _app(router, prefix=f"/v{number}").get(f"/v{number}/outer/inner/7").status_code == 200
    (route,) = (r for r in router.routes[0].original_router.routes)
    assert len(vars(route)[_route_cache._BUILT]) == _route_cache._KEEP
